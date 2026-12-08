"""The capture-run check (issue #77): the per-screenshot .case.json records
checked against each other, the file names and the way the screenshots line
up. It reports only; it never reorders or drops a screenshot."""

import json
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).parent))
import make_fixture  # noqa: E402

from chat_capture_to_html import cli  # noqa: E402
from chat_capture_to_html.capture import load_capture  # noqa: E402
from chat_capture_to_html.capture_run import check_run  # noqa: E402
from chat_capture_to_html.pipeline import build_chat  # noqa: E402


def _edit_case(path: Path, end: str | None = None, direction: str | None = None) -> None:
    """Change one synthetic .case.json: its record time or its capture direction."""
    data = json.loads(path.read_text(encoding="utf-8"))
    for o in data["@graph"]:
        if end and "uco-action:endTime" in o:
            o["uco-action:endTime"]["@value"] = end
        if direction:
            for entry in o.get("uco-configuration:usesConfiguration", {}).get("uco-configuration:configurationEntry", []):
                if entry["uco-configuration:itemName"] == "CaptureDirection":
                    entry["uco-configuration:itemValue"] = direction
    path.write_text(json.dumps(data), encoding="utf-8")


def _end(path: Path) -> str:
    data = json.loads(path.read_text(encoding="utf-8"))
    return next(o["uco-action:endTime"]["@value"] for o in data["@graph"] if "uco-action:endTime" in o)


def _check(folder: Path):
    return check_run(build_chat(load_capture(folder), None))


def _kinds(rc) -> list[str]:
    return [f.kind for f in rc.findings]


def test_clean_capture_has_no_findings(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", sidecar="case", corrupt=False)
    rc = _check(folder)
    assert rc.checked and rc.findings == []
    assert rc.with_record == len(list(folder.glob("*.png")))
    assert rc.direction == "up" and rc.offset == 0.0
    # the fixture takes some shots within one second: noted, not a finding
    assert any("same record time" in n for n in rc.notes)


def test_out_of_order_record_time_is_named(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", sidecar="case", corrupt=False)
    cases = sorted(folder.glob("*.case.json"))
    first, last = cases[0], cases[-1]
    t0, t1 = _end(first), _end(last)
    _edit_case(first, end=t1)  # the first screenshot recorded at the last one's time, and the other way round
    _edit_case(last, end=t0)
    rc = _check(folder)
    order = [f for f in rc.findings if f.kind == "order"]
    assert order, rc.findings
    named = " ".join(f.text for f in order)
    assert first.name.replace(".case.json", ".png") in named and last.name.replace(".case.json", ".png") in named
    # the content does not scroll the recorded way where the record order is wrong
    assert "alignment" in _kinds(rc)
    # the check never changes what the report shows: every screenshot is still there
    assert len(load_capture(folder).shots) == len(cases)


def test_equal_record_times_across_different_seconds(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", sidecar="case", corrupt=False)
    cases = sorted(folder.glob("*.case.json"))
    _edit_case(cases[-1], end=_end(cases[0]))
    rc = _check(folder)
    same = [f for f in rc.findings if f.kind == "same-time"]
    assert len(same) == 1 and len(same[0].shots) >= 2


def test_mixed_direction_is_named(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", sidecar="case", corrupt=False)
    cases = sorted(folder.glob("*.case.json"))
    _edit_case(cases[1], direction="down")
    rc = _check(folder)
    d = [f for f in rc.findings if f.kind == "direction"]
    assert len(d) == 1 and rc.direction == "up"
    shots = load_capture(folder).shots
    odd = [i + 1 for i, s in enumerate(shots) if s.case_path == cases[1]]
    assert d[0].shots == odd and "“down”" in d[0].text


def test_txt_only_capture_says_what_the_check_needs(tmp_path):
    folder = make_fixture.make(tmp_path, "imessage", sidecar="txt", corrupt=False)
    rc = _check(folder)
    assert not rc.checked and rc.findings == []
    assert ".case.json" in rc.reason and "cannot be checked" in rc.reason


def _fake(times, names=None, offset=timedelta(0), direction="up"):
    """A built chat with only what the check reads: record times and file-name
    times (offset from them), no placements."""
    base = datetime(2026, 11, 12, 14, 30, 0, tzinfo=timezone.utc)
    shots = []
    for i, t in enumerate(times):
        utc = base + timedelta(seconds=t)
        local = (utc + offset).replace(tzinfo=None)
        shots.append(SimpleNamespace(captured_utc=utc, taken=local.replace(microsecond=0), seq=0, case_path=Path("x"),
                                     path=Path(f"shot_{i}.png"), capture={"CaptureDirection": direction}))
    infos = [SimpleNamespace(placement=None) for _ in shots]
    return SimpleNamespace(capture=SimpleNamespace(shots=shots), shots=infos)


def test_long_pause_is_flagged_with_its_length():
    rc = check_run(_fake([0, 2, 4, 6, 8, 608, 610], offset=timedelta(hours=1)))
    pauses = [f for f in rc.findings if f.kind == "pause"]
    assert len(pauses) == 1 and pauses[0].shots == [5, 6]
    assert "10 min 00 s" in pauses[0].text and "not proof" in pauses[0].text
    assert rc.median_interval == 2 and rc.offset == 3600
    assert [f.kind for f in rc.findings] == ["pause"]  # a constant time-zone offset is not a finding


def test_short_pauses_are_not_flagged():
    rc = check_run(_fake([0, 2, 4, 6, 25, 27]))  # 19 s: over 10 x the interval, but under the 30 s floor
    assert rc.findings == []


def test_changing_file_name_offset_is_named():
    res = _fake([0, 2, 4, 6])
    res.capture.shots[2].taken += timedelta(hours=1)  # this file name an hour ahead of its record
    rc = check_run(res)
    off = [f for f in rc.findings if f.kind == "offset"]
    assert len(off) == 1 and off[0].shots == [3] and "+01:00:00" in off[0].text


def test_report_and_manifest_carry_the_check(tmp_path):
    folder = make_fixture.make(tmp_path / "in", "imessage", sidecar="case", corrupt=False)
    cases = sorted(folder.glob("*.case.json"))
    _edit_case(cases[1], direction="down")
    before = sorted((p.name, p.read_bytes()) for p in folder.iterdir())
    out = tmp_path / "out" / "report.html"
    cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"])
    html = out.read_text(encoding="utf-8")
    assert "<h2>Capture run</h2>" in html and "finding(s) in the capture run" in html
    assert 'href="#shot' in html.split("<h2>Capture run</h2>")[1].split("<h2>")[0]
    m = json.loads(out.with_name("report.manifest.json").read_text(encoding="utf-8"))
    assert m["schema_version"] == "1.3"
    assert m["capture_run"]["checked"] is True
    assert [f["kind"] for f in m["capture_run"]["findings"]] == ["direction"]
    assert sorted((p.name, p.read_bytes()) for p in folder.iterdir()) == before  # the capture folder is untouched


def test_report_says_when_the_check_cannot_run(tmp_path):
    make_fixture.make(tmp_path / "in", "imessage", sidecar="txt", corrupt=False)
    out = tmp_path / "out" / "report.html"
    cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"])
    section = out.read_text(encoding="utf-8").split("<h2>Capture run</h2>")[1].split("<h2>")[0]
    assert "needs the .case.json files" in section
    m = json.loads(out.with_name("report.manifest.json").read_text(encoding="utf-8"))
    assert m["capture_run"]["checked"] is False and m["capture_run"]["findings"] == []


def _placed(ys, direction="up"):
    """A fake run whose screenshots are lined up at these positions, each
    matched with the one before it."""
    res = _fake(range(0, 2 * len(ys), 2), direction=direction)
    res.shots = [SimpleNamespace(placement=SimpleNamespace(segment=0, y=y, matched_with=i - 1 if i else None))
                 for i, y in enumerate(ys)]
    return res


def test_a_step_against_the_recorded_direction_is_named_even_when_steps_are_even():
    rc = check_run(_placed([0, -100, 0]))  # one step up, one down; recorded "up"
    al = [f for f in rc.findings if f.kind == "alignment"]
    assert len(al) == 1 and al[0].shots == [2, 3] and "#3 sits below #2" in al[0].text


def test_most_steps_against_the_record_give_one_finding_naming_them():
    rc = check_run(_placed([0, 100, 200, 300, 200]))  # three steps down, one up; recorded "up"
    al = [f for f in rc.findings if f.kind == "alignment"]
    assert len(al) == 1 and al[0].shots == [1, 2, 3, 4]
    assert "scrolling down" in al[0].text and "#4 below #3" in al[0].text and "#5" not in al[0].text


def test_steps_with_the_record_give_no_finding():
    assert check_run(_placed([300, 200, 100, 0])).findings == []


def test_equal_times_and_numbers_in_one_second_are_not_settled():
    res = _fake([0, 0, 2])
    for s in res.capture.shots:
        s.seq = 1  # two renamed or combined files: same time, same suffix
    rc = check_run(res)
    assert [f.kind for f in rc.findings] == ["same-time"] and rc.notes == []


def test_manifest_warnings_include_the_capture_run(tmp_path):
    folder = make_fixture.make(tmp_path / "in", "imessage", sidecar="case", corrupt=False)
    _edit_case(sorted(folder.glob("*.case.json"))[1], direction="down")
    out = tmp_path / "out" / "report.html"
    cli.main([str(tmp_path / "in"), "-o", str(out), "--no-ocr", "-q"])
    m = json.loads(out.with_name("report.manifest.json").read_text(encoding="utf-8"))
    assert any("finding(s) in the capture run" in w for w in m["warnings"])
