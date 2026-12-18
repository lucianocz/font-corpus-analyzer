# SPDX-License-Identifier: AGPL-3.0-only
"""Build audited distributions and test the wheel outside the source tree."""

import argparse
import os
import shutil
import subprocess
import sys
import tarfile
import tomllib
import venv
import zipfile
from pathlib import Path
from tempfile import TemporaryDirectory


def run(*args, cwd):
    subprocess.run(args, cwd=cwd, check=True)


def check_inventory(label, actual, expected):
    if actual != expected:
        raise ValueError(
            f"{label}: unexpected {sorted(actual - expected)}, missing {sorted(expected - actual)}"
        )


def check_archives(project, wheel, sdist):
    public = set(
        (project / "publication-files.txt").read_text(encoding="utf-8").splitlines()
    )
    expected_source = {path for path in public if not path.startswith(".github/")}
    with tarfile.open(sdist) as archive:
        members = archive.getmembers()
        if any(not (item.isfile() or item.isdir()) for item in members):
            raise ValueError("Source distribution contains a non-file archive member")
        files = [item.name.partition("/")[2] for item in members if item.isfile()]
        check_inventory(
            "Source distribution", set(files), expected_source | {"PKG-INFO"}
        )
        if len(files) != len(set(files)):
            raise ValueError("Source distribution contains duplicate files")

    config = tomllib.loads((project / "pyproject.toml").read_text(encoding="utf-8"))
    version = config["project"]["version"]
    wheel_config = config["tool"]["hatch"]["build"]["targets"]["wheel"]
    package_files = {
        path for path in public if path.startswith("font_corpus_analyzer/")
    }
    metadata = f"font_corpus_analyzer-{version}.dist-info"
    payload = {name: name for name in package_files} | wheel_config["force-include"]
    expected_wheel = set(payload.values()) | {
        f"{metadata}/{name}"
        for name in (
            "METADATA",
            "RECORD",
            "WHEEL",
            "entry_points.txt",
            "licenses/LICENSE",
            "licenses/CLDR-LICENSE.txt",
        )
    }
    with zipfile.ZipFile(wheel) as archive:
        files = [item.filename for item in archive.infolist() if not item.is_dir()]
        check_inventory("Wheel", set(files), expected_wheel)
        if len(files) != len(set(files)):
            raise ValueError("Wheel contains duplicate files")
        for source, member in payload.items():
            if archive.read(member) != (project / source).read_bytes():
                raise ValueError(f"Wheel payload differs from the source: {member}")


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--project", required=True, type=Path)
    parser.add_argument("--temp-dir", type=Path)
    args = parser.parse_args()
    project = args.project.resolve(strict=True)
    with TemporaryDirectory(prefix="font analyzer QA ", dir=args.temp_dir) as temporary:
        root = Path(temporary)
        dist = root / "dist"
        run(sys.executable, "-m", "build", "--outdir", dist, project, cwd=root)
        (wheel,) = dist.glob("*.whl")
        (sdist,) = dist.glob("*.tar.gz")
        check_archives(project, wheel, sdist)

        environment = root / "wheel env"
        venv.EnvBuilder(with_pip=True).create(environment)
        bin_dir = environment / ("Scripts" if os.name == "nt" else "bin")
        python = bin_dir / ("python.exe" if os.name == "nt" else "python")
        cli = bin_dir / (
            "font-corpus-analyzer.exe" if os.name == "nt" else "font-corpus-analyzer"
        )
        run(python, "-m", "pip", "install", f"{wheel}[cli]", cwd=root)
        run(python, "-m", "pip", "check", cwd=root)

        for name in (
            (project / "publication-files.txt").read_text(encoding="utf-8").splitlines()
        ):
            if name.startswith("test_"):
                shutil.copyfile(project / name, root / name)
        shutil.copyfile(project / "ci/wheel_smoke.py", root / "wheel_smoke.py")
        run(python, "-E", "wheel_smoke.py", cli, cwd=root)
        run(python, "-E", "-m", "unittest", "discover", "-v", cwd=root)


if __name__ == "__main__":
    main()
