"""Stable message IDs and the JSON/CSV export (issue #62)."""

import csv
import hashlib
import html
import io
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html import cli  # noqa: E402


def _run(capture: Path, out: Path, *extra: str) -> dict:
    assert cli.main([str(capture), "-o", str(out), "--export-json", "--export-csv", "-q", *extra]) in (0, 2)
    return json.loads(out.with_name(out.stem + ".messages.json").read_text(encoding="utf-8"))


def test_ids_repeat_across_runs_and_the_export_matches_the_report(tmp_path):
    capture = make_fixture.make(tmp_path / "in", "imessage", corrupt=False, sidecar="both", captions=True)
    first = _run(capture, tmp_path / "a" / "chat.html")
    second = _run(capture, tmp_path / "b" / "chat.html")
    ids = [r["id"] for r in first["messages"]]
    assert ids == [r["id"] for r in second["messages"]]                  # same evidence, same settings: same IDs
    assert len(set(ids)) == len(ids) and all(i.startswith("M-") for i in ids)

    page = (tmp_path / "a" / "chat.html").read_text(encoding="utf-8")
    assert page.count(' data-id="M-') == len(ids)                         # every item in the report, with its ID
    for r in first["messages"]:
        assert f'id="m{r["number"]}" data-id="{r["id"]}"' in page
        if r["kind"] == "message":
            assert r["side"] in ("left", "right")
            assert "<br>".join(html.escape(line) for line in r["text"].split("\n")) in page   # text exactly as shown
            assert r["text_read_from"]["sha256"] in page
            assert any(s["text_read_from"] for s in r["screenshots"])
    assert sum(len(r["captions"]) for r in first["messages"]) >= 2
    assert "not who typed it" in first["side_means"]

    rows = list(csv.DictReader(io.StringIO((tmp_path / "a" / "chat.messages.csv").read_bytes().decode("utf-8-sig"))))
    assert [r["id"] for r in rows] == ids
    assert [r["text"] for r in rows] == [r["text"] for r in first["messages"]]
    assert [r["side"] for r in rows] == [r["side"] for r in first["messages"]]
    assert (tmp_path / "a" / "chat.messages.csv").read_bytes().startswith(b"\xef\xbb\xbf")   # for Excel on Windows
    for row, r in zip(rows, first["messages"]):                           # nothing the JSON has is lost
        cell = row["screenshots"].split("; ")
        assert len(cell) == len(r["screenshots"])
        for c, s in zip(cell, r["screenshots"]):
            assert f"sha256={s['sha256']}" in c and f"check={s['check']}" in c
            assert f"box={','.join(map(str, s['box']))}" in c
            assert f"complete={'yes' if s['complete'] else 'no'}" in c
            assert f"text_read_from={'yes' if s['text_read_from'] else 'no'}" in c
        assert row["id_from_sha256"] == r["id_from"]["sha256"]
        assert row["id_from_box"] == ",".join(map(str, r["id_from"]["box"]))
        for c in r["captions"]:
            assert f"#{c['screenshot']} (differs by {c['differs_by_characters'] if c['differs_by_characters'] is not None else 'not compared'}): {c['text']}" in row["captions"]

    manifest = json.loads((tmp_path / "a" / "chat.manifest.json").read_text(encoding="utf-8"))
    for e in manifest["exports"]:                                          # the manifest and the report name both
        data = (tmp_path / "a" / e["file"]).read_bytes()
        assert e["sha256"] == hashlib.sha256(data).hexdigest() and e["sha256"] in page
    assert sorted(e["file"] for e in manifest["exports"]) == ["chat.messages.csv", "chat.messages.json"]


def test_ids_follow_the_screenshot_bytes_and_no_ocr_exports_no_text(tmp_path):
    from PIL import Image

    one = make_fixture.make(tmp_path / "one", "imessage", corrupt=False, sidecar="case")
    two = tmp_path / "two" / one.relative_to(tmp_path / "one")
    two.mkdir(parents=True)
    for f in one.iterdir():
        (two / f.name).write_bytes(f.read_bytes())
    changed = sorted(two.glob("*.png"))[1]                                 # same pixels, other bytes
    Image.open(one / changed.name).save(changed, compress_level=1)
    assert changed.read_bytes() != (one / changed.name).read_bytes()
    sha = hashlib.sha256(changed.read_bytes()).hexdigest()
    case = changed.with_name(changed.stem + ".case.json")
    old = hashlib.sha256((one / changed.name).read_bytes()).hexdigest()
    case.write_text(case.read_text(encoding="utf-8").replace(old, sha), encoding="utf-8")   # still verifies

    a = _run(one, tmp_path / "a.html", "--no-ocr")
    b = _run(two, tmp_path / "b.html", "--no-ocr")
    assert a["text_read"] is False
    assert all(r["text"] is None and r["ocr_confidence"] is None for r in a["messages"])
    assert len(a["messages"]) == len(b["messages"])
    for ra, rb in zip(a["messages"], b["messages"]):
        anchored_on_changed = ra["id_from"]["file"] == changed.name
        assert (ra["id"] != rb["id"]) == anchored_on_changed
    assert any(r["id_from"]["file"] == changed.name for r in a["messages"])


def test_no_export_unless_asked(tmp_path):
    capture = make_fixture.make(tmp_path / "in", "imessage", corrupt=False)
    cli.main([str(capture), "-o", str(tmp_path / "r.html"), "--no-ocr", "-q"])
    assert not list(tmp_path.glob("*.messages.*"))
    assert json.loads((tmp_path / "r.manifest.json").read_text(encoding="utf-8"))["exports"] == []
