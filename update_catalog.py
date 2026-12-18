# SPDX-License-Identifier: AGPL-3.0-only
"""Update a local, deterministic runtime lookup from explicitly supplied fonts."""

import argparse
import hashlib
import io
import json
import os
from concurrent.futures import ProcessPoolExecutor
from concurrent.futures.process import BrokenProcessPool
from contextlib import suppress
from importlib.metadata import version
from itertools import islice
from pathlib import Path
from tempfile import NamedTemporaryFile
from unicodedata import unidata_version

from zlib_ng.gzip_ng import GzipNGFile

from analyze_fonts import (
    EXTENSIONS,
    diagnostic,
    discover,
    fingerprint_inputs,
    inspect_container,
    positive,
    reparse_directory,
)
from catalog_release import build_catalog, canonical_json, project, sha256
from font_catalog import CatalogError, checkpoint, output_lock, validate_catalog
from latin_profiles import inspect_payload as inspect_multilingual_payload
from latin_ranking import POLICY
from multilingual_catalog import build as build_multilingual
from runtime_lookup import MAX_JSON

ROOT = Path(__file__).resolve().parent
RELEASE = ROOT / "evidence/qualified-faces-v1.json"
NON_TEXT = ROOT / "evidence/non-text-faces-v1.json"
# Prevent accidental replacement of the distributed research recipes' local outputs.
SEALED_OUTPUTS = {
    "892d84036efceffe4235f6e2ede0e3c4d33c39f7516f9dbc29609d31292d0f9b",
    "bbc03e5bd5f730e3903d6ebb850199a936552cedf9b3c460628a0fa805a5cbcc",
    "f1b6124daff96c7ab4278939a56b45f004a653ee8ff9e8cec440e840173b2e8f",
}
CORE = (
    "analyze_fonts.py",
    "font_catalog.py",
    "font_metrics.py",
    "font_policy.py",
    "ink_metrics.py",
    "native_cmap.py",
)
SEED_CORE = "53bf8d4f73831b033e701d42f67a46b4d9c89b964b183b4ff444f7f7649197c7"
SEED_DIGEST = "395f789279c6b1394b5712ca29925d2ae4ad90ce9726b5502e67f9c1bd794571"
CACHE_VERSION = 1
MULTILINGUAL_CACHE_VERSION = 3
# Hash of the FC-009 generator, core, catalog projection and reader. The
# frozen cache is used only by the explicit historical generation mode.
HISTORICAL_RELEASE_CODE = (
    "d3b98ea85f8f3223d59d6c38efe3892040184e81450b09097f8bb7cb86a2455d"
)


def arguments(argv, *, runtime=False):
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--sources",
        action="append",
        type=Path,
        required=True,
        help="source directory or file; repeat to add inputs",
    )
    parser.add_argument(
        "--replacements",
        action="append",
        type=Path,
        required=True,
        help="replacement directory or file; repeat to add inputs",
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--workers", type=positive, default=min(4, os.cpu_count() or 1))
    parser.add_argument("--cache-dir", required=True, type=Path)
    formats = parser.add_mutually_exclusive_group()
    formats.add_argument(
        "--runtime-cache",
        action="store_true",
        default=runtime,
        help="write a decision cache with full runtime target profiles",
    )
    formats.add_argument(
        "--compact-v3",
        dest="runtime_cache",
        action="store_false",
        help="write the FC-010R compact catalog without runtime target profiles",
    )
    parser.add_argument(
        "--historical-v1", action="store_true", help="reproduce the FC-009 lookup"
    )
    parser.add_argument(
        "--seed-analysis",
        type=Path,
        help="optionally reuse the exact sealed research JSON",
    )
    args = parser.parse_args(argv)
    if args.seed_analysis is not None and not args.historical_v1:
        parser.error(
            "--seed-analysis requires --historical-v1; the research JSON has sampled coverage"
        )
    if not args.output.name.endswith(".json.gz"):
        parser.error("--output must end in .json.gz")
    return args


def regular_path(path):
    if reparse_directory(path) or (
        path.exists() and (not path.is_file() or path.stat().st_nlink > 1)
    ):
        raise CatalogError(f"Expected a regular file, without links: {path}")


def input_paths(paths):
    for path in paths:
        supported_file = path.is_file() and path.suffix.lower() in EXTENSIONS
        if reparse_directory(path) or not (path.is_dir() or supported_file):
            raise CatalogError(
                f"Supply an existing non-linked font directory or supported file: {path}"
            )
        yield path.resolve(strict=True)


def roots_and_destinations(args):
    sources = tuple(input_paths(args.sources))
    replacements = tuple(input_paths(args.replacements))
    # An explicitly listed file can serve both roles, but whole trees must be distinct.
    for source in filter(Path.is_dir, sources):
        for replacement in filter(Path.is_dir, replacements):
            if source.is_relative_to(replacement) or replacement.is_relative_to(source):
                raise CatalogError(
                    f"Source and replacement inputs overlap: {source} and {replacement}"
                )
    if not args.output.parent.is_dir():
        raise CatalogError(
            f"Output parent must be an existing directory: {args.output.parent}"
        )
    out = args.output.parent.resolve(strict=True) / args.output.name
    if reparse_directory(args.cache_dir) or (
        args.cache_dir.exists() and not args.cache_dir.is_dir()
    ):
        raise CatalogError(f"Supply a non-linked cache directory: {args.cache_dir}")
    cache = args.cache_dir.resolve()
    if any(
        p.is_relative_to(root)
        for p in (out, cache)
        for root in (*sources, *replacements)
    ):
        raise CatalogError("Output and cache must be outside both input directories")
    if cache.is_relative_to(out) or cache.is_relative_to(
        out.with_name(out.name + ".lock")
    ):
        raise CatalogError("Output or its lock cannot be used as a cache directory")
    regular_path(out)
    cache.mkdir(parents=True, exist_ok=True)
    inputs = [("other", path) for path in sources] + [
        ("windows", path) for path in replacements
    ]
    return inputs, out, cache


def code_fingerprint(files):
    hashes = [
        hashlib.sha256(
            (ROOT / file).read_text(encoding="utf-8").encode("utf-8")
        ).digest()
        for file in files
    ]
    return sha256(b"".join(hashes))


def cache_identity():
    return sha256(
        canonical_json(
            {
                "version": CACHE_VERSION,
                "code": HISTORICAL_RELEASE_CODE,
                "fonttools": version("fonttools"),
            }
        )
    )


def multilingual_cache_identity():
    return sha256(
        canonical_json(
            {
                "version": MULTILINGUAL_CACHE_VERSION,
                "code": code_fingerprint(
                    (
                        *CORE,
                        "latin_profiles.py",
                        "runtime_lookup.py",
                        "unicode_coverage.py",
                        "unicode_repertoire.py",
                    )
                ),
                "fonttools": version("fonttools"),
                "unicode_data": unidata_version,
            }
        )
    )


def load_cache(path, identity):
    regular_path(path)
    if not path.exists():
        return {}
    try:
        data = json.loads(path.read_bytes())
        if data["identity"] == identity and isinstance(data["payloads"], dict):
            return data["payloads"]
    except (KeyError, OSError, TypeError, ValueError) as error:
        raise CatalogError(
            f"Unreadable cache {path}. Use a fresh --cache-dir: {error}"
        ) from error
    raise CatalogError(f"Incompatible cache {path}. Use a fresh --cache-dir")


def read_seed(path, missing):
    regular_path(path)
    raw = path.read_bytes()
    if sha256(raw) != SEED_DIGEST or code_fingerprint(CORE) != SEED_CORE:
        raise CatalogError(
            "The research seed or analyzer differs from the sealed version. Omit --seed-analysis for fresh inspection"
        )
    data = json.loads(raw)
    validate_catalog(data)
    valid = {
        digest
        for digest in missing & data["files"].keys()
        if not data["files"][digest]["errors"]
    }
    return {
        digest: {
            "size": data["files"][digest]["size_bytes"],
            "faces": {str(face["face_index"]): project(face) for face in faces},
        }
        for digest, faces in index_seed(data["faces"].values(), valid).items()
    }


def index_seed(faces, allowed):
    result = {}
    for face in faces:
        if face["sha256"] in allowed:
            result.setdefault(face["sha256"], []).append(face)
    return result


def inspect_payload(source):
    result = inspect_container((source, set()))
    if result.errors:
        return None, result.details
    return {
        "size": source.size,
        "faces": {str(index): project(face) for index, face in result.faces.items()},
    }, ()


def inspect_missing(files, rows, pending, workers, save, inspector):
    analyzed = errors = 0
    pool = ProcessPoolExecutor(max_workers=workers) if pending and workers > 1 else None
    work = iter(sorted(pending))
    try:
        while batch := list(islice(work, 64)):
            entries = [files[digest] for digest in batch]
            results = pool.map(inspector, entries) if pool else map(inspector, entries)
            for entry, (record, details) in zip(entries, results, strict=True):
                if record is None:
                    errors += 1
                    for index, detail in details:
                        location = f" [face {index}]" if index is not None else ""
                        diagnostic(
                            f"Analysis error: {entry.paths[0]}{location}: {detail}"
                        )
                else:
                    rows[entry.digest] = record
                    analyzed += 1
            save()
    finally:
        if pool:
            pool.shutdown(cancel_futures=True)
    return analyzed, errors


def snapshot(discovered):
    state = {}
    for path in discovered:
        s = Path(path).stat()
        state[path] = (s.st_size, s.st_mtime_ns, s.st_ctime_ns, s.st_ino)
    return state


def current_faces(files, rows):
    sources, targets, target_digests = {}, {}, set()
    for digest, entry in files.items():
        row = rows[digest]
        if row["size"] != entry.size:
            raise CatalogError(
                f"Cache size mismatch for {digest}. Use a fresh --cache-dir"
            )
        faces = {f"{digest}:{index}": value for index, value in row["faces"].items()}
        if "other" in entry.kinds:
            sources.update(faces)
        if "windows" in entry.kinds:
            targets.update(faces)
            target_digests.add(digest)
    return sources, targets, target_digests


def catalog_for_inputs(args, files, rows, directory, analysis_identity):
    sources, targets, target_digests = current_faces(files, rows)
    raw = RELEASE.read_bytes()
    release = json.loads(raw)
    if args.historical_v1:
        return build_catalog(sources, targets, target_digests, release), None
    non_text = json.loads(NON_TEXT.read_bytes())
    if non_text["version"] != 1:
        raise CatalogError("Unknown non-text evidence version")
    rank_identity = sha256(
        canonical_json(
            {
                "analysis": analysis_identity,
                "targets": sorted(target_digests),
                "policy": POLICY,
                "non_text_targets": sorted(non_text["faces"].keys() & targets.keys()),
                "code": code_fingerprint(
                    (
                        "latin_ranking.py",
                        "multilingual_catalog.py",
                        "multilingual_lookup.py",
                    )
                ),
            }
        )
    )
    rank_cache = directory / f"ranking-{rank_identity[:20]}.json"
    with output_lock(rank_cache):
        ranks = load_cache(rank_cache, rank_identity)
        catalog, fresh, hits = build_multilingual(
            sources,
            targets,
            target_digests,
            release,
            sha256(raw),
            non_text["faces"],
            ranks,
        )
        if fresh:
            checkpoint(rank_cache, {"identity": rank_identity, "payloads": ranks})
    if args.runtime_cache:
        from font_corpus_analyzer.profiles import decision_cache

        catalog = decision_cache(catalog, targets)
    return catalog, (fresh, hits)


def gzip_bytes(catalog):
    raw = canonical_json(catalog)
    if len(raw) > MAX_JSON:
        raise CatalogError("Runtime lookup exceeds the decoded size limit")
    buffer = io.BytesIO()
    with GzipNGFile(filename="", mode="wb", fileobj=buffer, mtime=0) as sink:
        sink.write(raw)
    return buffer.getvalue()


def write_output(path, data):
    regular_path(path)
    if path.exists():
        old = path.read_bytes()
        if old == data:
            return False
        if sha256(old) in SEALED_OUTPUTS:
            raise CatalogError(
                "Use a separate output for the preserved historical lookups"
            )
    temporary = None
    try:
        with NamedTemporaryFile(
            dir=path.parent, prefix=path.name + ".", suffix=".tmp", delete=False
        ) as sink:
            temporary = Path(sink.name)
            sink.write(data)
            sink.flush()
            os.fsync(sink.fileno())
        os.replace(temporary, path)
        return True
    finally:
        if temporary is not None:
            with suppress(FileNotFoundError):
                temporary.unlink()


def update(args):
    inputs, output, directory = roots_and_destinations(args)
    identity = cache_identity() if args.historical_v1 else multilingual_cache_identity()
    prefix = "analysis" if args.historical_v1 else "unicode"
    cache = directory / f"{prefix}-{identity[:20]}.json"
    with output_lock(output), output_lock(cache):
        rows = load_cache(cache, identity)
        discovered, problems = discover(inputs)
        before = snapshot(discovered)
        files, failed_reads = fingerprint_inputs(discovered)
        if problems or failed_reads:
            raise CatalogError(
                "Fix input discovery/read errors before regenerating the lookup"
            )

        def save():
            checkpoint(cache, {"identity": identity, "payloads": rows})

        pending = files.keys() - rows.keys()
        hits = len(files) - len(pending)
        seeded = 0
        if pending and args.seed_analysis is not None:
            records = read_seed(args.seed_analysis, pending)
            rows.update(records)
            seeded = len(records)
            if seeded:
                save()
        analyzed, errors = inspect_missing(
            files,
            rows,
            pending - rows.keys(),
            args.workers,
            save,
            inspect_payload if args.historical_v1 else inspect_multilingual_payload,
        )
        if errors:
            raise CatalogError(
                "Fix or remove the listed invalid inputs. The prior lookup is intact"
            )
        catalog, ranking = catalog_for_inputs(args, files, rows, directory, identity)
        blob = gzip_bytes(catalog)
        after, problems = discover(inputs)
        if problems or discovered != after or before != snapshot(after):
            raise CatalogError(
                "The selected inputs changed during this run. Retry with stable inputs"
            )
        changed = write_output(output, blob)
    print(
        f"{len(discovered)} files, {len(files)} distinct payloads: {analyzed} analyzed, {hits} cache hits, {seeded} seeded."
    )
    counts = catalog.get("compact", catalog)["counts"]
    if ranking is None:
        print(
            f"{counts['preserve']} preserve, {counts['replace']} replace, {counts['unresolved']} unresolved; "
            f"{counts['target_faces_audited']}/{counts['target_faces_scanned']} audited target faces supplied."
        )
    else:
        fresh, hits = ranking
        print(
            f"{fresh} sources ranked, {hits} rank cache hits, {counts['replacement_pairs']} fixed replacement pairs."
        )
        for language, report in sorted(counts["languages"].items()):
            print(
                f"{language}: {report['preserve']} preserve, {report['replace']} replace proposals, {report['unresolved']} unresolved."
            )
    print(f"{'Wrote' if changed else 'Kept'} {output} ({len(blob):,} bytes).")
    return 0


def main(argv=None, *, runtime=False):
    args = arguments(argv, runtime=runtime)
    try:
        return update(args)
    except (
        CatalogError,
        OSError,
        BrokenProcessPool,
        KeyError,
        TypeError,
        ValueError,
    ) as error:
        diagnostic(f"Catalog error: {error}")
        return 2
    except KeyboardInterrupt:
        diagnostic("Interrupted. Completed analysis checkpoints can be resumed.")
        return 130


if __name__ == "__main__":
    raise SystemExit(main())
