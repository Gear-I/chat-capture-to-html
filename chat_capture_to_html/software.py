"""The software a report was made with: Python, the libraries that read and
analyse the screenshots, and the exact code of chat-capture-to-html itself
(the git commit, and whether it had local changes, when run from a checkout).

Everything is read locally: package versions from the imported modules, the
commit from the checkout's own git data. Nothing goes over the network.
"""

from __future__ import annotations

import platform
import shutil
import subprocess
import sys
from functools import lru_cache
from importlib.metadata import PackageNotFoundError, version
from pathlib import Path

from . import __version__

ROOT = Path(__file__).resolve().parent.parent   # the checkout, when run from one


def _git(root: Path, *args: str) -> str | None:
    """Output of a local git command in ``root``, or None if it fails."""
    git = shutil.which("git")
    if git is None:
        return None
    try:
        out = subprocess.run([git, "-C", str(root), "--no-optional-locks", *args], capture_output=True, text=True,
                             timeout=20, creationflags=getattr(subprocess, "CREATE_NO_WINDOW", 0))
    except (OSError, subprocess.SubprocessError):
        return None
    return out.stdout if out.returncode == 0 else None


def _head_without_git(gitdir: Path) -> str | None:
    """The commit in ``.git/HEAD`` (following a branch ref), for when the git
    program is not installed."""
    try:
        head = (gitdir / "HEAD").read_text(encoding="utf-8").strip()
        if not head.startswith("ref: "):
            return head or None
        ref = head[5:]
        if (gitdir / ref).is_file():
            return (gitdir / ref).read_text(encoding="utf-8").strip() or None
        for line in (gitdir / "packed-refs").read_text(encoding="utf-8").splitlines():
            if line.endswith(" " + ref):
                return line.split()[0]
    except OSError:
        pass
    return None


@lru_cache(maxsize=None)
def source(root: Path = ROOT) -> dict:
    """Where this code came from. ``kind`` is ``git checkout`` (with ``commit``
    and ``local_changes``: True, False, or None when git could not tell) or
    ``installed package`` (an installed release, or another installed build)."""
    if not ((root / ".git").exists() and (root / "pyproject.toml").is_file() and (root / "chat_capture_to_html").is_dir()):
        return {"kind": "installed package", "version": __version__, "commit": None, "local_changes": None}
    commit = _git(root, "rev-parse", "HEAD")
    commit = commit.strip() if commit else (_head_without_git(root / ".git") if (root / ".git").is_dir() else None)
    status = _git(root, "status", "--porcelain")
    return {"kind": "git checkout", "version": __version__, "commit": commit or None,
            "local_changes": None if status is None else bool(status.strip())}


def _dist_version(name: str) -> str | None:
    try:
        return version(name)
    except PackageNotFoundError:
        return None


def packages(ocr_engine: str = "") -> dict[str, str]:
    """Versions of the libraries in use, as the running Python has them.
    RapidOCR and ONNX Runtime only when RapidOCR read the text; CustomTkinter
    only when the window that uses it is open."""
    import cv2
    import numpy
    import PIL

    found = {"NumPy": numpy.__version__, "Pillow": PIL.__version__, "OpenCV": cv2.__version__}
    if "customtkinter" in sys.modules:
        found["CustomTkinter"] = getattr(sys.modules["customtkinter"], "__version__", None) or _dist_version("customtkinter") or "unknown"
    if ocr_engine.startswith("RapidOCR"):
        found["RapidOCR"] = _dist_version("rapidocr-onnxruntime") or "unknown"
        found["ONNX Runtime"] = _dist_version("onnxruntime") or "unknown"
    return found


def python() -> str:
    return f"{platform.python_version()} ({platform.python_implementation()}) on {platform.system()} {platform.release()}".strip()


def describe_source(src: dict) -> str:
    if src["kind"] != "git checkout":
        return f"installed package {src['version']} (not a git checkout, so no commit is recorded)"
    changes = {True: "with local changes not in that commit", False: "no local changes",
               None: "local changes unknown (git not found)"}[src["local_changes"]]
    return f"git checkout, commit {src['commit'] or 'unknown'}, {changes}"


def rows(ocr_engine: str = "") -> list[tuple[str, str]]:
    """The report's Software list: (item, value)."""
    return ([("Python", python())] + list(packages(ocr_engine).items())
            + [("chat-capture-to-html", describe_source(source()))])


def manifest_entry(ocr_engine: str = "") -> dict:
    return {"python": python(), "packages": packages(ocr_engine), "source": source()}
