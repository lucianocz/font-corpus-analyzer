"""Versioned catalog loading, locking and atomic replacement."""

import json
import os
import re
from contextlib import contextmanager, suppress
from math import isfinite
from pathlib import Path
from tempfile import NamedTemporaryFile

import fontTools

from font_policy import (
    CANDIDATE_POLICY,
    COVERAGE_PROFILE,
    GROUPS,
    SAMPLES,
    SOURCE_KINDS,
    replacement_candidate,
)

SCHEMA_VERSION = 2
ANALYZER_VERSION = "1.1.0"
FORMATS = {"truetype", "opentype", "collection", "woff"}
CALIBRATION = {
    "status": "unavailable",
    "reason": "exact_libass_face_selection_not_verified",
}
DIGEST = re.compile(r"[0-9a-f]{64}")
HEADER = {
    "schema_version": SCHEMA_VERSION,
    "analyzer_version": ANALYZER_VERSION,
    "fonttools_version": fontTools.__version__,
    "candidate_policy": CANDIDATE_POLICY,
    "coverage_profile": COVERAGE_PROFILE,
    "character_groups": GROUPS,
    "sample_texts": SAMPLES,
    "renderer_calibration": CALIBRATION,
    "measurement_profile": "default-outline-and-nominal-advance-v2",
}
FACE_FIELDS = {
    "sha256",
    "face_index",
    "names",
    "outline_format",
    "variant",
    "variation",
    "glyph_count",
    "units_per_em",
    "color_or_bitmap_tables",
    "coverage",
    "declared",
    "heights",
    "fst_size_evidence",
    "groups",
    "samples",
    "spacing",
    "stroke_fill_runs_em",
    "round_horizontal_to_vertical_ink_run_ratio",
    "issues",
    "replacement_candidate",
}


class CatalogError(Exception):
    pass


def face_key(digest, index):
    return f"{digest}:{index}"


def no_duplicate_keys(pairs):
    result = {}
    for key, value in pairs:
        if key in result:
            raise ValueError("JSON object has duplicate keys")
        result[key] = value
    return result


def no_nonfinite(value):
    raise ValueError(f"Invalid JSON number {value}")


def finite_float(value):
    parsed = float(value)
    if not isfinite(parsed):
        raise ValueError("Non-finite catalog number")
    return parsed


def validate_catalog(catalog):
    if not isinstance(catalog, dict):
        raise CatalogError("Unrecognized catalog structure. Use a new --output path.")
    if "schema_version" in catalog and catalog["schema_version"] != SCHEMA_VERSION:
        raise CatalogError("Incompatible schema_version. Use a new --output path.")
    if set(catalog) != HEADER.keys() | {"files", "faces", "last_scan"}:
        raise CatalogError("Unrecognized catalog structure. Use a new --output path.")
    for key, value in HEADER.items():
        if type(catalog[key]) is not type(value) or catalog[key] != value:
            raise CatalogError(f"Incompatible {key}. Use a new --output path.")
    files, faces = catalog["files"], catalog["faces"]
    if not isinstance(files, dict) or not isinstance(faces, dict):
        raise CatalogError("Malformed catalog maps. Use a new --output path.")

    counts = {}
    for digest, entry in files.items():
        if DIGEST.fullmatch(digest) is None or not isinstance(entry, dict):
            raise CatalogError("Malformed file record. Use a new --output path.")
        count = entry.get("face_count")
        source_kinds = entry.get("source_kinds")
        kind = entry.get("format")
        size = entry.get("size_bytes")
        errors = entry.get("errors")
        if (
            set(entry)
            != {"face_count", "source_kinds", "format", "size_bytes", "errors"}
            or (
                count is not None and (type(count) is not int or not 1 <= count <= 1024)
            )
            or not isinstance(source_kinds, list)
            or not source_kinds
            or any(source not in SOURCE_KINDS for source in source_kinds)
            or source_kinds != sorted(set(source_kinds))
            or (kind is not None and (not isinstance(kind, str) or kind not in FORMATS))
            or type(size) is not int
            or size < 0
            or not isinstance(errors, list)
        ):
            raise CatalogError("Malformed file evidence. Use a new --output path.")
        if any(not valid_error(error, count) for error in errors):
            raise CatalogError("Malformed file error. Use a new --output path.")
        counts[digest] = count

    for key, face in faces.items():
        if not isinstance(face, dict) or set(face) != FACE_FIELDS:
            raise CatalogError("Malformed face record. Use a new --output path.")
        digest = face["sha256"]
        index = face["face_index"]
        count = counts.get(digest) if isinstance(digest, str) else None
        if (
            count is None
            or type(index) is not int
            or not 0 <= index < count
            or key != face_key(digest, index)
            or not valid_face_evidence(face)
        ):
            raise CatalogError("Malformed face evidence. Use a new --output path.")
        entry = files[digest]
        if face["replacement_candidate"] != replacement_candidate(
            face, entry["source_kinds"], entry["format"]
        ):
            raise CatalogError(
                "Inconsistent replacement eligibility. Use a new --output path."
            )

    validate_scan(catalog)


def scan_candidates(catalog, sources):
    return sorted(
        key
        for key, face in catalog["faces"].items()
        if face["replacement_candidate"]
        and "windows" in sources.get(face["sha256"], ())
        and not catalog["files"][face["sha256"]]["errors"]
    )


def validate_scan(catalog):
    scan = catalog["last_scan"]
    if scan is None:
        return
    if not isinstance(scan, dict) or set(scan) != {
        "source_kinds_by_sha256",
        "candidate_face_keys",
    }:
        raise CatalogError("Malformed last_scan. Use a new --output path.")
    sources = scan["source_kinds_by_sha256"]
    if not isinstance(sources, dict):
        raise CatalogError("Malformed last_scan sources. Use a new --output path.")
    for digest, kinds in sources.items():
        entry = catalog["files"].get(digest)
        if (
            entry is None
            or not isinstance(kinds, list)
            or not kinds
            or any(kind not in entry["source_kinds"] for kind in kinds)
            or kinds != sorted(set(kinds))
        ):
            raise CatalogError("Malformed last_scan source. Use a new --output path.")
    keys = scan["candidate_face_keys"]
    if (
        not isinstance(keys, list)
        or any(not isinstance(key, str) or key not in catalog["faces"] for key in keys)
        or keys != sorted(set(keys))
        or not set(keys).issubset(scan_candidates(catalog, sources))
    ):
        raise CatalogError(
            "Inconsistent last_scan candidate keys. Use a new --output path."
        )


def valid_error(error, count):
    if not isinstance(error, dict) or set(error) != {
        "stage",
        "face_index",
        "error_type",
    }:
        return False
    index = error["face_index"]
    stage = error["stage"]
    return (
        isinstance(error["error_type"], str)
        and bool(re.fullmatch(r"[A-Za-z][A-Za-z0-9_]{0,80}", error["error_type"]))
        and (
            (stage in ("container", "source_changed") and index is None)
            or (
                stage == "face"
                and count is not None
                and type(index) is int
                and 0 <= index < count
            )
        )
    )


def valid_face_evidence(face):
    names = face["names"]
    variant = face["variant"]
    variation = face["variation"]
    coverage = face["coverage"]
    return (
        isinstance(names, dict)
        and all(
            isinstance(names.get(key), list)
            and all(isinstance(value, str) for value in names[key])
            for key in ("family", "postscript")
        )
        and isinstance(variant, dict)
        and {"weight", "italic"} <= variant.keys()
        and isinstance(variation, dict)
        and type(variation.get("is_variable")) is bool
        and face["outline_format"] in ("glyf", "cff", "cff2", "unknown")
        and isinstance(coverage, dict)
        and "compatible" in coverage
        and (coverage["compatible"] is None or type(coverage["compatible"]) is bool)
        and type(face["replacement_candidate"]) is bool
    )


def read_catalog(path):
    if path.is_symlink():
        raise CatalogError("Output must be a regular JSON file, not a symbolic link.")
    if not path.exists():
        return dict(HEADER, files={}, faces={}, last_scan=None), False
    if not path.is_file():
        raise CatalogError("Output must be a regular JSON file.")
    try:
        with path.open(encoding="utf-8") as source:
            catalog = json.load(
                source,
                object_pairs_hook=no_duplicate_keys,
                parse_constant=no_nonfinite,
                parse_float=finite_float,
            )
    except (UnicodeError, ValueError, RecursionError) as error:
        raise CatalogError(
            "Existing output is unreadable JSON. Use a new --output path."
        ) from error
    validate_catalog(catalog)
    return catalog, True


@contextmanager
def output_lock(path):
    # Keep the empty lock file. Removing it could split lock ownership between
    # a process that has it open and a new process opening a different inode.
    lock_path = path.with_name(path.name + ".lock")
    if lock_path.is_symlink():
        raise CatalogError("Output lock path must not be a symbolic link.")
    with lock_path.open("a+b") as lock:
        if os.fstat(lock.fileno()).st_size:
            raise CatalogError("Output lock file must be empty.")
        if os.name == "nt":
            import msvcrt

            lock.seek(0)
            try:
                msvcrt.locking(lock.fileno(), msvcrt.LK_NBLCK, 1)
            except OSError as error:
                raise CatalogError(
                    "Could not lock output. Another writer may be using it."
                ) from error
        else:
            import fcntl

            try:
                fcntl.flock(lock, fcntl.LOCK_EX | fcntl.LOCK_NB)
            except OSError as error:
                raise CatalogError(
                    "Could not lock output. Another writer may be using it."
                ) from error
        # Closing the descriptor releases the lock, including on process exit.
        yield


def checkpoint(path, catalog):
    temporary = None
    try:
        with NamedTemporaryFile(
            mode="w",
            encoding="utf-8",
            newline="\n",
            dir=path.parent,
            prefix=path.name + ".",
            suffix=".tmp",
            delete=False,
        ) as sink:
            temporary = Path(sink.name)
            json.dump(
                catalog,
                sink,
                ensure_ascii=False,
                sort_keys=True,
                indent=2,
                allow_nan=False,
            )
            sink.write("\n")
            sink.flush()
            os.fsync(sink.fileno())
        os.replace(temporary, path)
    finally:
        if temporary is not None:
            with suppress(FileNotFoundError):
                temporary.unlink()
