"""Build a ready-to-run Tollgate for the current OS and zip it.

    .venv/bin/python packaging/build.py        (Linux)
    .venv\\Scripts\\python packaging\\build.py  (Windows)

PyInstaller cannot cross-compile: build the Windows version on Windows, or let
GitHub Actions do it (.github/workflows/build.yml).
"""

from __future__ import annotations

import platform
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import PyInstaller.__main__  # noqa: E402

from tollgate import __version__  # noqa: E402


def main() -> None:
    dist, work = ROOT / "dist", ROOT / "build"
    PyInstaller.__main__.run([
        str(ROOT / "packaging" / "launcher.py"),
        "--name", "Tollgate",
        "--windowed",
        "--noconfirm",
        "--clean",
        "--paths", str(ROOT),
        "--collect-data", "pptx",
        "--collect-data", "docx",
        "--exclude-module", "server",
        "--exclude-module", "tests",
        "--exclude-module", "fastapi",
        "--exclude-module", "uvicorn",
        "--distpath", str(dist),
        "--workpath", str(work),
        "--specpath", str(work),
    ])
    system = {"Windows": "windows", "Linux": "linux", "Darwin": "macos"}.get(platform.system(), "other")
    archive = shutil.make_archive(str(dist / f"Tollgate-{__version__}-{system}"), "zip", dist, "Tollgate")
    print(f"\nReady: {archive}")


if __name__ == "__main__":
    main()
