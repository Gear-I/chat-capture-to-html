"""Check that a version is ready to release.

Usage: python scripts/release_check.py 0.7.7

The version must be the one in pyproject.toml and in
chat_capture_to_html/__init__.py, and docs/releases/<version>.md must exist
and not be empty. Prints what is wrong and exits 1 if anything is.
"""

from __future__ import annotations

import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent


def problems(version: str, root: Path = ROOT) -> list[str]:
    found = []
    if not re.fullmatch(r"\d+\.\d+\.\d+", version):
        found.append(f"not a version like 1.2.3: {version!r}")
    pyproject = re.search(r'^version\s*=\s*"([^"]+)"', (root / "pyproject.toml").read_text(encoding="utf-8"), re.M)
    init = re.search(r'^__version__\s*=\s*"([^"]+)"',
                     (root / "chat_capture_to_html" / "__init__.py").read_text(encoding="utf-8"), re.M)
    for name, m in (("pyproject.toml", pyproject), ("chat_capture_to_html/__init__.py", init)):
        if not m:
            found.append(f"no version found in {name}")
        elif m.group(1) != version:
            found.append(f"{name} has version {m.group(1)}, not {version}")
    notes = root / "docs" / "releases" / f"{version}.md"
    if not notes.is_file():
        found.append(f"no release notes: {notes.relative_to(root).as_posix()}")
    elif not notes.read_text(encoding="utf-8").strip():
        found.append(f"release notes are empty: {notes.relative_to(root).as_posix()}")
    return found


def main(argv: list[str]) -> int:
    if len(argv) != 1:
        print(__doc__.strip(), file=sys.stderr)
        return 2
    found = problems(argv[0].removeprefix("v"))
    for p in found:
        print(f"error: {p}", file=sys.stderr)
    if not found:
        print(f"version {argv[0]} is ready to release")
    return 1 if found else 0


if __name__ == "__main__":
    sys.exit(main(sys.argv[1:]))
