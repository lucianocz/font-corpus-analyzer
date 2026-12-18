# SPDX-License-Identifier: AGPL-3.0-only
"""Installed catalog generation and exact renderer replay."""

import sys


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    if not args or args[0] in {"-h", "--help"}:
        print(
            "usage: font-corpus-analyzer {build,replay,probe} [options]\n"
            "  build   Generate a local decision cache and target profiles\n"
            "  replay  Verify the historical small-Czech renderer receipts\n"
            "  probe   Measure a static face with the pinned ASS renderer"
        )
        return 0
    command = args.pop(0)
    if command == "build":
        try:
            from update_catalog import main as build
        except ModuleNotFoundError as error:
            if error.name != "zlib_ng":
                raise
            print(
                "Install font-corpus-analyzer[cli] for deterministic catalog generation",
                file=sys.stderr,
            )
            return 2
        return build(args, runtime=True)
    if command == "replay":
        from verify_renderer import main as replay

        return replay(args)
    if command == "probe":
        from .renderer import main as probe

        return probe(args)
    print(f"Unknown command: {command}", file=sys.stderr)
    return 2
