"""Reading again at a smaller size (issue #82): some OCR models, such as
Tesseract's Arabic data, read nothing from a row of text at screenshot size.
Such a row is read again on its own, at full size and then at smaller sizes,
and the message says so. A stand-in engine that reads only small images shows
the logic."""

import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html.capture import load_capture  # noqa: E402
from chat_capture_to_html.export import records, to_csv  # noqa: E402
from chat_capture_to_html.ocr import Line  # noqa: E402
from chat_capture_to_html.pipeline import build_chat  # noqa: E402
from chat_capture_to_html.report import SMALLER_NOTE, coverage_counts, render  # noqa: E402


class _SmallOnly:
    """Reads "text" from an image no taller than ``limit`` pixels, nothing from a larger one."""
    name, warnings = "stand-in", []

    def __init__(self, limit):
        self.limit = limit

    def describe(self):
        return "stand-in OCR"

    def setup(self):
        return []

    def read(self, gray, block=True):
        h, w = gray.shape[:2]
        return [Line("text", 90.0, 12, 12, max(13, w - 12), max(13, h - 12))] if h <= self.limit else []


def test_rows_read_only_at_a_smaller_size_are_kept_and_marked(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", corrupt=False)
    expected = json.loads((tmp_path / "expected_imessage.json").read_text(encoding="utf-8"))
    res = build_chat(load_capture(folder), _SmallOnly(70))   # a row is 50-90 px high at full size, under 70 at half
    bubbles = [m for m in res.messages if m.kind == "bubble"]
    assert [m.side for m in res.messages] == [e["side"] for e in expected]   # nothing lost, nothing added
    assert all(m.lines and m.lines[0] != "[no text recognised — open the screenshot]" for m in bubbles)
    assert all(m.read_smaller for m in bubbles)
    page = render(res, tmp_path / "r.html", "Me", "Them")
    assert page.count(SMALLER_NOTE) == sum(1 for m in res.messages if m.read_smaller)
    assert coverage_counts(res)["read_at_smaller_size"] == [n for n, m in enumerate(res.messages, 1) if m.read_smaller]
    assert all(r["marks"]["read_at_smaller_size"] for r in records(res) if r["kind"] == "message")
    header = to_csv(res).decode("utf-8-sig").splitlines()[0].split(",")
    assert header[-1] == "read_at_smaller_size"


def test_text_read_at_full_size_is_not_marked(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", corrupt=False)
    res = build_chat(load_capture(folder), _SmallOnly(10_000))  # reads everything at once
    assert res.messages and not any(m.read_smaller for m in res.messages)
    assert SMALLER_NOTE not in render(res, tmp_path / "r.html", "Me", "Them")


def test_nothing_read_at_any_size_stays_unread(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", corrupt=False)
    res = build_chat(load_capture(folder), _SmallOnly(0))
    bubbles = [m for m in res.messages if m.kind == "bubble"]
    assert bubbles and all(m.lines == ["[no text recognised — open the screenshot]"] for m in bubbles)
    assert not any(m.read_smaller for m in res.messages)


def test_only_rows_read_at_a_smaller_size_are_marked():
    """One row read at full size and another only at half size: only the second is marked."""
    import numpy as np
    from chat_capture_to_html.pipeline import _read_missed

    img = np.full((300, 400, 3), 255, np.uint8)
    img[40:60, 20:300] = 0      # short row: 96 px tall once prepared, read at full size
    img[150:210, 20:300] = 0    # tall row: 176 px at full size, 100 px at half size
    found, halved = _read_missed(_SmallOnly(120), img, (255, 255, 255), 2, [], 50, 100)
    assert len(found) == 2
    assert halved == [found[1]]


def test_smaller_sizes_are_tried_in_turn():
    """A row read neither at full nor at half size is tried at the next smaller size."""
    import numpy as np
    from chat_capture_to_html.pipeline import _read_missed

    img = np.full((300, 400, 3), 255, np.uint8)
    img[100:180, 20:300] = 0    # 216 px at full size, 120 px at half, 88 px at 2/5 once prepared
    found, smaller = _read_missed(_SmallOnly(100), img, (255, 255, 255), 2, [], 50, 100)
    assert len(found) == 1 and smaller == found
