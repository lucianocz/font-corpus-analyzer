"""Build a standalone font evidence catalog from explicitly selected inputs."""

import argparse
import hashlib
import logging
import os
import sys
import warnings
import zlib
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from dataclasses import dataclass, field
from io import BytesIO
from itertools import islice
from pathlib import Path
from struct import iter_unpack, unpack_from

from fontTools.ttLib import TTFont, TTLibError

from font_catalog import (
    ANALYZER_VERSION,
    CatalogError,
    checkpoint,
    face_key,
    output_lock,
    read_catalog,
    scan_candidates,
)
from font_metrics import FONT_ERRORS, inspect_face
from font_policy import SOURCE_KINDS, replacement_candidate

EXTENSIONS = {".ttf", ".otf", ".ttc", ".otc", ".woff"}
SIGNATURES = {
    b"\x00\x01\x00\x00": "truetype",
    b"true": "truetype",
    b"OTTO": "opentype",
    b"ttcf": "collection",
    b"wOFF": "woff",
}
MAX_BYTES = 64 * 1024 * 1024
MAX_FACES = 1024


@dataclass
class SourceFile:
    digest: str
    size: int
    paths: list[Path] = field(default_factory=list)
    kinds: set[str] = field(default_factory=set)


@dataclass
class Inspection:
    format: str | None = None
    face_count: int | None = None
    faces: dict = field(default_factory=dict)
    errors: list[dict] = field(default_factory=list)
    details: list[tuple[int | None, str]] = field(default_factory=list)

    def report(self, stage, index, error):
        self.errors.append(
            {"stage": stage, "face_index": index, "error_type": type(error).__name__}
        )
        self.details.append((index, f"{type(error).__name__}: {error}"))


class SourceChangedError(ValueError):
    pass


class FontSizeError(ValueError):
    pass


class WarningEvidence(logging.Handler):
    def __init__(self):
        super().__init__(logging.WARNING)
        self.seen = False

    def emit(self, record):
        self.seen = True


def positive(value):
    number = int(value)
    if not 1 <= number <= 61:
        raise argparse.ArgumentTypeError("must be between 1 and 61")
    return number


def arguments(argv):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--version", action="version", version=ANALYZER_VERSION)
    parser.add_argument(
        "--input",
        action="append",
        required=True,
        nargs=2,
        metavar=("SOURCE", "PATH"),
        help="repeat for each directory or font file; SOURCE is anime, windows or other",
    )
    parser.add_argument(
        "--output", required=True, type=Path, help="new or resumable .json catalog"
    )
    parser.add_argument(
        "--workers",
        type=positive,
        default=min(4, os.cpu_count() or 1),
        help="analysis processes (default: %(default)s)",
    )
    args = parser.parse_args(argv)
    for source, _ in args.input:
        if source not in SOURCE_KINDS:
            parser.error("--input SOURCE must be anime, windows or other")
    if args.output.suffix.lower() != ".json":
        parser.error("--output must end in .json")
    return args


def diagnostic(message):
    print(message, file=sys.stderr)


def reparse_directory(path):
    return path.is_symlink() or path.is_junction()


def discover(inputs):
    problems = []
    discovered = {}

    def add(path, source):
        if path.suffix.lower() in EXTENSIONS and not path.is_symlink():
            discovered.setdefault(str(path), set()).add(source)

    for source, supplied in inputs:
        root = Path(supplied).absolute()
        if root.is_dir():
            for directory, subdirs, names in os.walk(root, onerror=problems.append):
                parent = Path(directory)
                subdirs[:] = sorted(
                    name for name in subdirs if not reparse_directory(parent / name)
                )
                for name in names:
                    add(parent / name, source)
        elif (
            root.is_file()
            and root.suffix.lower() in EXTENSIONS
            and not root.is_symlink()
        ):
            add(root, source)
        else:
            problems.append(f"Missing, linked or unsupported input: {root}")
    for problem in problems:
        diagnostic(f"Discovery error: {problem}")
    return discovered, len(problems)


def fingerprint(path):
    if not path.is_file():
        raise OSError("Input is not a regular file")
    digest = hashlib.sha256()
    size = 0
    with path.open("rb") as stream:
        while block := stream.read(1024 * 1024):
            size += len(block)
            if size > MAX_BYTES:
                raise FontSizeError("Input exceeds the 64 MiB container limit")
            digest.update(block)
    return digest.hexdigest(), size


def fingerprint_inputs(discovered):
    files = {}
    failures = 0
    for path_text in sorted(discovered, key=lambda value: (value.casefold(), value)):
        path = Path(path_text)
        try:
            digest, size = fingerprint(path)
        except (OSError, FontSizeError) as error:
            diagnostic(f"Read error: {path}: {error}")
            failures += 1
            continue
        entry = files.setdefault(digest, SourceFile(digest, size))
        entry.paths.append(path)
        entry.kinds.update(discovered[path_text])
    return files, failures


def verified_bytes(source):
    for path in source.paths:
        try:
            with path.open("rb") as stream:
                data = stream.read(source.size + 1)
        except OSError:
            continue
        if (
            len(data) == source.size
            and hashlib.sha256(data).hexdigest() == source.digest
        ):
            return data
    raise SourceChangedError("No readable input alias still matches the fingerprint")


def validate_woff(data):
    _, flavor, size, table_count, reserved, sfnt_size = unpack_from(">4s4sIHHI", data)
    directory_end = 44 + 20 * table_count
    if sfnt_size > MAX_BYTES:
        raise FontSizeError("WOFF claims more than 64 MiB of decompressed SFNT data")
    if (
        flavor not in {b"\x00\x01\x00\x00", b"OTTO", b"true"}
        or size != len(data)
        or reserved
        or not table_count
        or directory_end > size
    ):
        raise TTLibError("Invalid WOFF header")
    total = 12 + 16 * table_count
    payloads = []
    tags = set()
    for tag, offset, compressed_size, original_size, _ in iter_unpack(
        ">4sIIII", data[44:directory_end]
    ):
        if (
            tag in tags
            or not directory_end <= offset <= size - compressed_size
            or not 0 <= compressed_size <= original_size
        ):
            raise TTLibError("Invalid WOFF table directory")
        tags.add(tag)
        total += (original_size + 3) & ~3
        if total > MAX_BYTES:
            raise FontSizeError("WOFF table directory exceeds the 64 MiB SFNT limit")
        if compressed_size < original_size:
            payloads.append((offset, compressed_size, original_size))
    if total != sfnt_size:
        raise TTLibError("Invalid WOFF decompressed size")
    # FontTools inflates tables on demand. Check the actual stream against its
    # declared length first so a damaged table cannot allocate beyond the limit.
    view = memoryview(data)
    for offset, compressed_size, original_size in payloads:
        try:
            inflater = zlib.decompressobj()
            decoded = inflater.decompress(
                view[offset : offset + compressed_size], original_size + 1
            )
        except zlib.error as error:
            raise TTLibError("Unreadable compressed WOFF table") from error
        if len(decoded) != original_size or not inflater.eof or inflater.unused_data:
            raise TTLibError(
                "Compressed WOFF table length differs from its declaration"
            )


def identify(data, result):
    kind = SIGNATURES.get(data[:4])
    result.format = kind
    if kind is None:
        raise TTLibError("Unsupported or damaged font signature")
    if kind != "collection":
        if kind == "woff":
            validate_woff(data)
        return 1, None
    version, count = unpack_from(">II", data, 4)
    if (
        version not in {0x00010000, 0x00020000}
        or not 1 <= count <= MAX_FACES
        or 12 + 4 * count > len(data)
    ):
        raise TTLibError("Invalid collection header")
    offsets = unpack_from(f">{count}I", data, 12)
    return count, offsets


def inspect_container(job):
    source, known_indices = job
    result = Inspection()
    try:
        data = verified_bytes(source)
        result.face_count, offsets = identify(data, result)
    except SourceChangedError as error:
        result.report("source_changed", None, error)
        return result
    except FONT_ERRORS as error:
        result.report("container", None, error)
        return result

    # Capture parser warnings as a path-free evidence marker. Routed diagnostics
    # for parse failures include the local input and face index on stderr only.
    warning_log = logging.getLogger("fontTools")
    handler = WarningEvidence()
    old_propagate = warning_log.propagate
    warning_log.addHandler(handler)
    warning_log.propagate = False
    try:
        for index in range(result.face_count):
            if index in known_indices:
                continue
            handler.seen = False
            try:
                if (
                    offsets is not None
                    and not 12 + 4 * result.face_count
                    <= offsets[index]
                    <= len(data) - 12
                ):
                    raise TTLibError("Collection face directory is outside the input")
                with warnings.catch_warnings(record=True) as captured:
                    warnings.simplefilter("always")
                    with (
                        BytesIO(data) as stream,
                        TTFont(stream, fontNumber=index, lazy=True) as font,
                    ):
                        result.faces[index] = inspect_face(font, source.digest, index)
                if handler.seen or captured:
                    result.faces[index]["issues"] = sorted(
                        [*result.faces[index]["issues"], "fonttools:warning"]
                    )
            except FONT_ERRORS as error:
                result.report("face", index, error)
    finally:
        warning_log.removeHandler(handler)
        warning_log.propagate = old_propagate
    return result


def indices_for(catalog):
    indices = {}
    for face in catalog["faces"].values():
        indices.setdefault(face["sha256"], set()).add(face["face_index"])
    return indices


def add_provenance(catalog, digest, entry, indices, kinds):
    sources = sorted(set(entry["source_kinds"]) | kinds)
    changed = sources != entry["source_kinds"]
    if changed:
        entry["source_kinds"] = sources
        for index in indices:
            face = catalog["faces"][face_key(digest, index)]
            face["replacement_candidate"] = replacement_candidate(
                face, sources, entry["format"]
            )
    return changed


def analysis_jobs(catalog, files, known):
    for digest, source in sorted(files.items()):
        indices = known.get(digest, set())
        entry = catalog["files"].get(digest)
        if (
            entry is not None
            and entry["face_count"] == len(indices)
            and not entry["errors"]
        ):
            continue
        yield source, indices


def store_inspection(catalog, source, result, known):
    digest = source.digest
    for index, detail in result.details:
        location = f" [face {index}]" if index is not None else ""
        diagnostic(f"Analysis error: {source.paths[0]}{location}: {detail}")

    old = catalog["files"].get(digest)
    entry = {
        "format": result.format
        if result.format is not None
        else old["format"]
        if old
        else None,
        "size_bytes": source.size,
        "face_count": result.face_count
        if result.face_count is not None
        else old["face_count"]
        if old
        else None,
        "source_kinds": sorted(set(old["source_kinds"] if old else ()) | source.kinds),
        "errors": result.errors,
    }
    catalog["files"][digest] = entry
    for index, face in result.faces.items():
        catalog["faces"][face_key(digest, index)] = face
    for index in known | result.faces.keys():
        face = catalog["faces"][face_key(digest, index)]
        face["replacement_candidate"] = replacement_candidate(
            face, entry["source_kinds"], entry["format"]
        )
    return len(result.errors)


def analyze(output, inputs, workers):
    catalog, exists = read_catalog(output)
    discovered, problems = discover(inputs)
    files, read_failures = fingerprint_inputs(discovered)
    known = indices_for(catalog)
    provenance_changed = False
    for digest, source in files.items():
        if (entry := catalog["files"].get(digest)) is not None:
            provenance_changed |= add_provenance(
                catalog, digest, entry, known.get(digest, set()), source.kinds
            )

    jobs = analysis_jobs(catalog, files, known)
    batch_size = min(16, 2 * workers)
    first_batch = list(islice(jobs, batch_size))
    failures = problems + read_failures
    if first_batch:
        processes = ProcessPoolExecutor(max_workers=workers) if workers > 1 else None
        try:
            batch = first_batch
            while batch:
                results = (
                    processes.map(inspect_container, batch)
                    if processes
                    else map(inspect_container, batch)
                )
                for (source, indices), result in zip(batch, results, strict=True):
                    failures += store_inspection(catalog, source, result, indices)
                batch = list(islice(jobs, batch_size))
                if batch:
                    checkpoint(output, catalog)
        finally:
            if processes:
                processes.shutdown(cancel_futures=True)
    sources = {digest: sorted(source.kinds) for digest, source in files.items()}
    last_scan = {
        "source_kinds_by_sha256": sources,
        "candidate_face_keys": scan_candidates(catalog, sources),
    }
    if (
        first_batch
        or not exists
        or provenance_changed
        or last_scan != catalog["last_scan"]
    ):
        catalog["last_scan"] = last_scan
        checkpoint(output, catalog)

    print(
        f"{len(discovered)} input file(s), {len(files)} distinct readable payload(s), "
        f"{len(catalog['faces'])} total face record(s), "
        f"{len(last_scan['candidate_face_keys'])} current candidate(s), "
        f"{failures} current error(s)."
    )
    return 1 if failures else 0


def main(argv=None):
    args = arguments(argv)
    try:
        # Resolve only the parent. read_catalog must see any symlink at the output.
        output = args.output.parent.resolve(strict=True) / args.output.name
        with output_lock(output):
            return analyze(output, args.input, args.workers)
    except (CatalogError, OSError, BrokenProcessPool) as error:
        diagnostic(f"Catalog error: {error}")
        return 2
    except KeyboardInterrupt:
        diagnostic("Interrupted. The last completed checkpoint can be resumed.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
