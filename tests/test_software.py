"""The report and manifest name the software they were made with (issue #64)."""

import json
import shutil
import subprocess
import sys
from pathlib import Path

import cv2
import numpy
import PIL
import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html import __version__, cli, software  # noqa: E402

REPO = Path(__file__).resolve().parent.parent


def test_report_and_manifest_name_the_installed_versions(tmp_path):
    make_fixture.make(tmp_path / "in", "imessage", corrupt=False)
    out = tmp_path / "out" / "r.html"
    assert cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"]) == 0
    m = json.loads(out.with_name("r.manifest.json").read_text(encoding="utf-8"))["software"]
    expected = {"NumPy": numpy.__version__, "Pillow": PIL.__version__, "OpenCV": cv2.__version__}
    assert {k: m["packages"][k] for k in expected} == expected
    assert "RapidOCR" not in m["packages"]                          # not used with --no-ocr
    import platform
    assert m["python"].startswith(platform.python_version() + " ")
    page = out.read_text(encoding="utf-8")
    for name, v in expected.items():
        assert f"<li>{name}: <code>{v}</code></li>" in page
    assert f"Python: <code>{platform.python_version()} " in page
    assert m["source"]["version"] == __version__


@pytest.mark.skipif(shutil.which("git") is None or not (REPO / ".git").exists(), reason="needs a git checkout")
def test_a_checkout_records_its_commit_and_local_changes():
    src = software.source(REPO)
    head = subprocess.run(["git", "-C", str(REPO), "rev-parse", "HEAD"], capture_output=True, text=True).stdout.strip()
    dirty = bool(subprocess.run(["git", "-C", str(REPO), "status", "--porcelain"], capture_output=True, text=True).stdout.strip())
    assert src == {"kind": "git checkout", "version": __version__, "commit": head, "local_changes": dirty}
    assert head in software.describe_source(src)


def test_without_git_program_the_commit_is_read_from_the_checkout(tmp_path, monkeypatch):
    root = tmp_path / "checkout"
    (root / "chat_capture_to_html").mkdir(parents=True)
    (root / "pyproject.toml").write_text("")
    (root / ".git" / "refs" / "heads").mkdir(parents=True)
    (root / ".git" / "HEAD").write_text("ref: refs/heads/main\n")
    (root / ".git" / "packed-refs").write_text("# pack-refs\n" + "ab" * 20 + " refs/heads/main\n")
    monkeypatch.setattr(software.shutil, "which", lambda name: None)
    src = software.source.__wrapped__(root)
    assert src["commit"] == "ab" * 20 and src["local_changes"] is None
    assert "local changes unknown" in software.describe_source(src)


def test_an_installed_package_says_so(tmp_path):
    src = software.source.__wrapped__(tmp_path)                       # no .git: not a checkout
    assert src == {"kind": "installed package", "version": __version__, "commit": None, "local_changes": None}
    assert software.describe_source(src).startswith(f"installed package {__version__}")
