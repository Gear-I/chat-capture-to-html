"""Runs the whole pipeline on synthetic captures from make_fixture.py."""

import difflib
import json
import re
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html.capture import HASH_MISMATCH, load_capture  # noqa: E402
from chat_capture_to_html.cli import main  # noqa: E402
from chat_capture_to_html.ocr import OcrError, TesseractOcr  # noqa: E402
from chat_capture_to_html.pipeline import build_chat  # noqa: E402

try:
    ENGINE = TesseractOcr()
except OcrError:
    ENGINE = None
needs_ocr = pytest.mark.skipif(ENGINE is None, reason="Tesseract not installed")


def norm(s):
    return re.sub(r"[^\w]+", " ", s.replace("|", "I")).strip().lower()


@needs_ocr
@pytest.mark.parametrize("style", ["imessage", "ios", "ios-dark", "ipad", "ipad-dark", "whatsapp"])
def test_chat_matches_ground_truth(tmp_path, style):
    folder = make_fixture.make(tmp_path, style)
    expected = json.loads((tmp_path / f"expected_{style}.json").read_text(encoding="utf-8"))
    cap = load_capture(folder)
    assert sum(s.status == HASH_MISMATCH for s in cap.shots) == 1
    assert len(cap.shots) >= 3

    res = build_chat(cap, ENGINE)
    assert not res.warnings
    assert len(res.segment_order) == 1
    got = res.messages
    assert [m.side for m in got] == [e["side"] for e in expected]
    for m, e in zip(got, expected):
        ratio = difflib.SequenceMatcher(None, norm(" ".join(m.lines)), norm(e["text"])).ratio()
        assert ratio > 0.85, (m.lines, e["text"])
        assert m.sources and all(s.shot < len(cap.shots) for s in m.sources)
    if style.startswith("ipad"):  # only the chat pane is read; boxes still point into the full screenshot
        assert (res.chat_left, res.chat_right) == (make_fixture.LIST_W + 1, make_fixture.IPAD_W)
        assert all(s.box[0] >= make_fixture.LIST_W for m in got for s in m.sources)
    if style == "whatsapp":
        times = [m.time for m in got if m.kind == "bubble"]
        assert sum(t == e["time"] for t, e in zip(times, [e for e in expected if e["side"] != "center"])) >= len(times) - 1


@needs_ocr
def test_cli_writes_linked_report(tmp_path):
    make_fixture.make(tmp_path / "in", "imessage")
    out = tmp_path / "report.html"
    rc = main([str(tmp_path / "in"), "-o", str(out), "-q"])
    assert rc == 2  # a hash mismatch is reported through the exit code
    html = out.read_text(encoding="utf-8")
    assert "HASH MISMATCH" in html
    cap = load_capture(next((tmp_path / "in").rglob("*.png")).parent)
    for s in cap.shots:
        assert s.sha256 in html
    assert "../in/screenshots/Messages/Test%20Kontakt/" not in html  # report sits next to "in"
    assert "in/screenshots/Messages/Test%20Kontakt/" in html


@needs_ocr
def test_diagnose_prints_version_and_numbers_only(tmp_path, capsys):
    from chat_capture_to_html import __version__
    make_fixture.make(tmp_path / "in", "ipad")
    main([str(tmp_path / "in"), "-o", str(tmp_path / "out"), "--diagnose"])
    out = capsys.readouterr()
    assert f"chat-capture-to-html {__version__}" in out.err
    assert "lining up on the middle of the screen" in out.out
    assert "Prüfung" not in out.out + out.err and "Büro" not in out.out + out.err  # no message text


@needs_ocr
def test_manual_chat_pane_overrides_detection(tmp_path, capsys):
    folder = make_fixture.make(tmp_path, "ipad")
    res = build_chat(load_capture(folder), ENGINE, left=make_fixture.LIST_W + 20, right=10)
    assert (res.chat_left, res.chat_right) == (make_fixture.LIST_W + 20, make_fixture.IPAD_W - 10)
    assert all(s.box[0] >= make_fixture.LIST_W + 20 for m in res.messages for s in m.sources)
    main([str(tmp_path), "-o", str(tmp_path / "out"), "--diagnose", "--left", str(make_fixture.LIST_W)])
    out = capsys.readouterr().out
    assert f"columns {make_fixture.LIST_W}-{make_fixture.IPAD_W}" in out
    assert "change between shots across the width" in out


@needs_ocr
@pytest.mark.parametrize("style", ["imessage", "whatsapp"])
def test_caption_is_shown_with_the_message_it_names(tmp_path, style):
    folder = make_fixture.make(tmp_path, style, corrupt=False, captions=True, sidecar="both")
    cap = load_capture(folder)
    res = build_chat(cap, ENGINE)
    matched = {i: m for m in res.messages for i, _ in m.captions}
    for i, shot in enumerate(cap.shots):
        if not shot.caption or "Message" not in shot.caption:
            assert i not in matched                           # no caption, or a button's: stays with its shot
            continue
        assert i in matched, f"caption of shot #{i + 1} not matched"
        m = matched[i]
        assert any(s.shot == i for s in m.sources)            # a message in that very screenshot
        assert set(norm(" ".join(m.lines)).split()) <= set(norm(shot.caption).split()) | {"i"}
        assert (m.side == "right") == shot.caption.startswith("Your ")
    assert sum(len(m.captions) for m in res.messages) == len(matched)  # each caption once
    assert len(matched) >= 2                                  # the test has something to check


def test_caption_difference_counts_characters_not_the_captions_other_parts():
    from chat_capture_to_html.pipeline import caption_difference as diff
    cap = "Message, Ich bringe die Unterlagen für die Prüfung mit., 9:41 AM"
    assert diff("Ich bringe die Unterlagen für die Prüfung mit.", cap) == 0        # sender and time not compared
    assert diff("Ich bringe die Unterlagen fur die Prufung mit.", cap) == 2        # two lost umlauts
    assert diff("Ich bringe die\nUnterlagen  für die Prüfung mit.", cap) == 0      # line breaks and spacing
    assert diff("Okay on my way", "Message, Okay 👍 on my way, 9:43 AM") == 0      # emoji left out
    assert diff("I'm sure it's \"fine\"", "Your Text Message, I’m sure it’s “fine”, 4:32 PM") == 0  # iOS quotes
    assert diff("|'m sure it's fine", "Your Text Message, I’m sure it’s fine, 4:32 PM") == 1  # I read as | still counts


@needs_ocr
def test_ocr_text_is_compared_with_its_caption(tmp_path):
    from chat_capture_to_html.pipeline import _attach_captions
    from chat_capture_to_html.report import render
    folder = make_fixture.make(tmp_path, "imessage", corrupt=False, captions=True, sidecar="both")
    cap = load_capture(folder)
    res = build_chat(cap, ENGINE)
    matched = [m for m in res.messages if m.captions]
    assert len(matched) >= 2 and all(set(m.caption_diff) == {i for i, _ in m.captions} for m in matched)
    assert all(d <= 2 for m in matched for d in m.caption_diff.values())           # clean synthetic text
    lines_before = {id(m): list(m.lines) for m in matched}
    # the same messages, read slightly worse: the closing full stop read as a comma
    # (the words, and so the match with the caption, stay the same)
    for m in matched:
        m.lines = m.lines[:-1] + [m.lines[-1].rstrip(".") + ","]
        m.captions, m.caption_diff = [], {}
    _attach_captions(res.messages, cap)
    assert all(d >= 1 for m in matched for d in m.caption_diff.values())
    assert all(m.lines != lines_before[id(m)] for m in matched)                    # the OCR text is kept as read
    page = render(res, tmp_path / "r.html", "Me", "Them")
    assert page.count("The OCR text differs from this caption in") == sum(len(m.captions) for m in matched)
    assert f"{len(matched)} message(s) whose OCR text differs from their UFADE accessibility caption" in page
    assert "agreement does not by itself show that the text is right" in page
    cov = page.split("<h2>Coverage</h2>")[1].split("</div>")[0]
    assert f"{len(matched)} differing from their UFADE caption" in cov and "with low OCR confidence" in cov
