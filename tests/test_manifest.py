"""The evidence manifest (issue #61): what a report was made from, as JSON next
to the report, never in the capture folder."""

import hashlib
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html import __version__, cli  # noqa: E402
from chat_capture_to_html.manifest import SCHEMA_VERSION  # noqa: E402


def test_manifest_lists_every_screenshot_and_hash_file(tmp_path):
    folder = make_fixture.make(tmp_path / "in", "imessage", sidecar="both")   # one deliberately wrong hash
    shots = sorted(folder.glob("*.png"))
    shots[2].write_bytes(b"not a png")                                       # and one undecodable screenshot
    out = tmp_path / "out" / "report.html"
    before = sorted((p.name, p.read_bytes()) for p in folder.iterdir())
    assert cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"]) == 2

    path = out.with_name("report.manifest.json")
    data = path.read_bytes()
    m = json.loads(data)
    assert m["schema_version"] == SCHEMA_VERSION and m["tool"]["version"] == __version__
    assert m["options"] == [str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"]
    assert m["report"] == "report.html" and m["ocr"]["text_read"] is False
    assert sorted(s["file"] for s in m["screenshots"]) == [p.name for p in shots]
    by_name = {s["file"]: s for s in m["screenshots"]}
    for png in shots:
        s = by_name[png.name]
        assert s["computed_sha256"] == hashlib.sha256(png.read_bytes()).hexdigest()
        assert s["size_bytes"] == png.stat().st_size
        assert {h["kind"] for h in s["hash_files"]} == {".case.json", ".txt"}
        for h in s["hash_files"]:
            assert h["sha256"] == hashlib.sha256((folder / h["file"]).read_bytes()).hexdigest()
    checks = [s["check"] for s in m["screenshots"]]
    assert checks.count("mismatch") == 2                                      # the wrong hash and the overwritten PNG
    skipped = [s for s in m["screenshots"] if not s["used"]]
    assert [s["file"] for s in skipped] == [shots[2].name] and "decode" in skipped[0]["skip_reason"]
    assert m["coverage"]["screenshots_skipped"] and m["coverage"]["low_ocr_confidence"] is None

    page = out.read_text(encoding="utf-8")                                   # the report names the manifest
    assert 'href="report.manifest.json"' in page and hashlib.sha256(data).hexdigest() in page
    assert sorted((p.name, p.read_bytes()) for p in folder.iterdir()) == before   # capture untouched
    assert not list(folder.glob("*.manifest.json"))


def test_manifest_lists_orphaned_hash_files_and_one_per_report(tmp_path):
    make_fixture.make(tmp_path / "in", "imessage", corrupt=False, chat="Anna")
    folder = make_fixture.make(tmp_path / "in", "ios", corrupt=False, chat="Ben")
    (folder / "Ben_01_01_2026_00_00_00.txt").write_text("0" * 64)          # a hash file with no PNG
    out = tmp_path / "out"
    cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"])
    assert sorted(p.name for p in out.glob("*.manifest.json")) == \
        ["Messages_Anna.manifest.json", "Messages_Ben.manifest.json"]
    ben = json.loads((out / "Messages_Ben.manifest.json").read_text(encoding="utf-8"))
    assert [o["file"] for o in ben["hash_files_without_screenshot"]] == ["Ben_01_01_2026_00_00_00.txt"]
    assert ben["hash_files_without_screenshot"][0]["sha256"] == hashlib.sha256(b"0" * 64).hexdigest()
