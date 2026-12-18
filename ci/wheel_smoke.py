# SPDX-License-Identifier: AGPL-3.0-only
"""Exercise the installed command with relative paths from a separate cwd."""

import subprocess
import sys
from contextlib import chdir
from pathlib import Path

from font_corpus_analyzer import Catalog, decide
from test_multilingual_lookup import make_latin


def main(cli):
    work = Path("working directory")
    work.mkdir()
    with chdir(work):
        source = Path("sources here/source face.ttf")
        target = Path("targets here/target face.ttf")
        output = Path("output here/decisions.json.gz")
        for folder in (source.parent, target.parent, output.parent):
            folder.mkdir()
        make_latin(source, "Source", omitted="Ł")
        target_face = make_latin(target, "Target")
        cli_args = [
            cli,
            "build",
            "--sources",
            str(source.parent),
            "--replacements",
            str(target),
            "--output",
            str(output),
            "--cache-dir",
            "cache here",
            "--workers",
            "1",
        ]
        snapshots = {
            path: (path.read_bytes(), path.stat().st_mtime_ns)
            for path in (source, target)
        }
        subprocess.run(cli_args, check=True)
        first = output.read_bytes(), output.stat().st_mtime_ns
        warm = subprocess.check_output(cli_args, text=True)
        assert "0 analyzed, 2 cache hits" in warm, warm
        assert first == (output.read_bytes(), output.stat().st_mtime_ns)
        assert all(
            (path.read_bytes(), path.stat().st_mtime_ns) == before
            for path, before in snapshots.items()
        )

        catalog = Catalog.load(output)
        options = {"size": 36.75}
        for locale, status in (("cs", "preserve"), ("pl", "replace")):
            hit = decide(source, locale, catalog=catalog, **options)
            fresh = decide(
                source.read_bytes(),
                locale,
                target_profiles=catalog.target_profiles,
                **options,
            )
            assert hit == fresh and hit.status == status, (hit, fresh)
        predicted = decide(source, "pl", catalog=catalog, **options)
        assert predicted.target_face == target_face
        assert predicted.evidence.confidence == "predicted"
        assert predicted.applied_size == 36


if __name__ == "__main__":
    main(sys.argv[1])
