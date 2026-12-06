"""Check that a source package (.tar.gz) holds every file the tests need.

Usage: python scripts/check_sdist.py dist/chat_capture_to_html-X.Y.Z.tar.gz

Compares the archive with the files git tracks under chat_capture_to_html/,
tests/, scripts/, assets/ and docs/, plus the top-level files a source package must
carry. Prints what is missing and exits 1 if anything is.
"""

from __future__ import annotations

import subprocess
import sys
import tarfile
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
FOLDERS = ["chat_capture_to_html", "tests", "scripts", "assets", "docs"]
TOP = ["README.md", "LICENSE", "THIRD_PARTY_NOTICES.md", "pyproject.toml"]


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    with tarfile.open(argv[0]) as tar:
        inside = {name.split("/", 1)[1] for name in tar.getnames() if "/" in name}
    tracked = subprocess.run(["git", "-C", str(ROOT), "ls-files", *FOLDERS], capture_output=True, text=True,
                             check=True).stdout.split()
    missing = sorted(set(tracked + TOP) - inside)
    for name in missing:
        print(f"missing from the source package: {name}")
    if not missing:
        print(f"source package holds all {len(set(tracked + TOP))} files the tests need")
    return 1 if missing else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
