"""Check the capture run against the per-screenshot ``.case.json`` records.

UFADE (from 1.0.6) and ALEX write a ``<name>.case.json`` next to every
screenshot, with the time the screenshot was taken (UTC) and the capture
settings, among them the scrolling direction. This module compares those
records with each other, with the file names and with how the screenshots
line up, and lists what does not fit:

- record times and file names that put two screenshots in different orders;
- screenshots with the same record time (unless their file names give the
  same second too and number them, as UFADE does within one second);
- a pause between two consecutive screenshots much longer than the run's
  usual interval;
- a capture direction that differs between screenshots, or that the way the
  screenshots line up does not agree with;
- a file-name time (the device's local time) minus record time (UTC) that is
  not the same for every screenshot.

It only reports. It never reorders, drops or changes a screenshot, and a
finding is a reason to look at the screenshots, not proof that anything is
missing or wrong.
"""

from __future__ import annotations

from collections import Counter
from dataclasses import dataclass, field
from statistics import median

PAUSE_MIN = 30.0      # seconds: a pause is never flagged below this ...
PAUSE_FACTOR = 10.0   # ... nor below this many times the run's median interval
OFFSET_TOLERANCE = 2.0  # seconds the file-name time may drift from the record time


@dataclass
class Finding:
    kind: str           # "order", "same-time", "pause", "direction", "alignment", "offset", "no-record"
    shots: list[int]    # screenshot numbers as the report shows them (#1, #2, ...)
    text: str


@dataclass
class RunCheck:
    checked: bool
    reason: str = ""                     # why the run could not be checked
    with_record: int = 0                 # screenshots with a .case.json record time
    first: str | None = None             # earliest and latest record time (ISO, UTC)
    last: str | None = None
    median_interval: float | None = None  # seconds between consecutive record times
    pause_threshold: float | None = None
    direction: str | None = None         # the direction most .case.json files record
    offset: float | None = None          # usual file-name time minus record time, seconds
    findings: list[Finding] = field(default_factory=list)
    notes: list[str] = field(default_factory=list)  # fitting observations, not counted as findings

    def to_dict(self) -> dict:
        return {
            "checked": self.checked,
            "reason": self.reason or None,
            "screenshots_with_record_time": self.with_record,
            "first_record_utc": self.first,
            "last_record_utc": self.last,
            "median_interval_seconds": self.median_interval,
            "pause_threshold_seconds": self.pause_threshold,
            "direction": self.direction,
            "file_name_minus_record_seconds": self.offset,
            "findings": [{"kind": f.kind, "screenshots": f.shots, "text": f.text} for f in self.findings],
            "notes": list(self.notes),
        }


def duration(seconds: float) -> str:
    """12 s, 4 min 05 s, 2 h 03 min."""
    s = int(round(abs(seconds)))
    if s < 90:
        return f"{s} s"
    if s < 3600:
        return f"{s // 60} min {s % 60:02d} s"
    return f"{s // 3600} h {s % 3600 // 60:02d} min"


def signed_hours(seconds: float) -> str:
    sign = "-" if seconds < 0 else "+"
    s = int(round(abs(seconds)))
    return f"{sign}{s // 3600:02d}:{s % 3600 // 60:02d}:{s % 60:02d}"


def _hms(t) -> str:
    return f"{t:%H:%M:%S}" + (f".{t.microsecond // 1000:03d}" if t.microsecond else "")


def _nums(idx) -> str:
    return ", ".join(f"#{i + 1}" for i in idx)


def check_run(res) -> RunCheck:
    """The capture-run check for a built chat ``res`` (its shots in the
    order the report shows them)."""
    shots = res.capture.shots
    recs = [i for i, s in enumerate(shots) if s.captured_utc]
    if not recs:
        has_case = any(s.case_path for s in shots)
        return RunCheck(False, reason=(
            "No screenshot has a record time in a .case.json file"
            + (" (the .case.json files hold none that can be read)" if has_case else
               " (this capture has only .txt hash files, as UFADE wrote before version 1.0.6)")
            + ", so the capture run cannot be checked. The check needs the .case.json files that UFADE "
              "(from 1.0.6) and ALEX write next to each screenshot."))

    rc = RunCheck(True, with_record=len(recs))
    times = [shots[i].captured_utc for i in recs]
    rc.first, rc.last = min(times).isoformat(), max(times).isoformat()
    find = rc.findings.append

    missing = [i for i, s in enumerate(shots) if not s.captured_utc]
    if missing:
        find(Finding("no-record", [i + 1 for i in missing],
                     f"{len(missing)} of {len(shots)} screenshots have no .case.json record time ({_nums(missing)}); "
                     "they are left out of the checks below, and the report orders all screenshots by file name."))

    # order: record times against file names, pair by pair in the report's order
    for a, b in zip(recs, recs[1:]):
        sa, sb = shots[a], shots[b]
        by_record = sa.captured_utc > sb.captured_utc
        by_name = sa.taken is not None and sb.taken is not None and (sa.taken, sa.seq) > (sb.taken, sb.seq)
        if by_record or by_name:
            find(Finding("order", [a + 1, b + 1],
                         f"#{a + 1} and #{b + 1}: the record times and the file names put these two screenshots in "
                         f"different orders (records {_hms(sa.captured_utc)} and {_hms(sb.captured_utc)} UTC; "
                         f"files {sa.path.name} and {sb.path.name})."))

    # equal record times
    groups: dict = {}
    for i in recs:
        groups.setdefault(shots[i].captured_utc, []).append(i)
    for t, idx in groups.items():
        if len(idx) < 2:
            continue
        same_second = (t.microsecond == 0 and all(shots[i].taken is not None for i in idx)
                       and len({shots[i].taken for i in idx}) == 1
                       and len({shots[i].seq for i in idx}) == len(idx))
        if same_second:
            rc.notes.append(f"{_nums(idx)} have the same record time ({t:%H:%M:%S} UTC), recorded to the second; "
                            "their file names give the same second and number them (_1, _2, ...), which sets "
                            "their order.")
        else:
            find(Finding("same-time", [i + 1 for i in idx],
                         f"{_nums(idx)} have the same record time ({t.isoformat()}) although their file names "
                         "differ in time or the record is finer than a second: their order cannot be taken "
                         "from the records."))

    # pauses
    gaps = [((shots[b].captured_utc - shots[a].captured_utc).total_seconds(), a, b) for a, b in zip(recs, recs[1:])]
    forward = [d for d, _, _ in gaps if d >= 0]
    if forward:
        rc.median_interval = round(median(forward), 3)
        rc.pause_threshold = round(max(PAUSE_MIN, PAUSE_FACTOR * rc.median_interval), 3)
        for d, a, b in gaps:
            if d > rc.pause_threshold:
                find(Finding("pause", [a + 1, b + 1],
                             f"#{a + 1} → #{b + 1}: {duration(d)} between their record times; the run's usual "
                             f"interval is {duration(rc.median_interval)}. A reason to look at these two "
                             "screenshots, not proof that anything is missing between them."))

    # direction
    recorded = {i: (s.capture.get("CaptureDirection") or "").strip() for i, s in enumerate(shots) if s.capture}
    values = Counter(v.lower() for v in recorded.values() if v)
    if values:
        rc.direction = values.most_common(1)[0][0]
    if len(values) > 1 or (values and any(not v for v in recorded.values())):
        parts = []
        for v in sorted({v.lower() for v in recorded.values()}, key=lambda v: (v != rc.direction, v)):
            idx = [i for i, x in recorded.items() if x.lower() == v]
            parts.append(f"“{v}” on {_nums(idx)}" if v else f"none on {_nums(idx)}")
        odd = [i + 1 for i, x in recorded.items() if x.lower() != rc.direction]
        find(Finding("direction", odd,
                     "The .case.json files do not all record the same capture direction: " + "; ".join(parts) + "."))

    # alignment: how each matched screenshot sits against the one it was lined up with
    steps = []  # (shot, matched shot, delta y)
    for i, info in enumerate(res.shots):
        pl = info.placement
        if pl is None or pl.matched_with is None:
            continue
        other = res.shots[pl.matched_with].placement
        if other is None or other.segment != pl.segment or pl.y == other.y:
            continue
        steps.append((i, pl.matched_with, pl.y - other.y))
    if steps:
        ups = sum(1 for _, _, d in steps if d < 0)
        downs = len(steps) - ups
        # the recorded direction where there is one; else the way most steps go
        ref = (rc.direction if rc.direction in ("up", "down")
               else "up" if ups > downs else "down" if downs > ups else None)
        against = [(i, j, d) for i, j, d in steps if (d < 0) != (ref == "up")] if ref else []
        if rc.direction in ("up", "down") and 2 * len(against) > len(steps):
            seen = "down" if ref == "up" else "up"
            nums = sorted({n for i, j, _ in against for n in (j + 1, i + 1)})
            find(Finding("alignment", nums,
                         f"The screenshots line up as a capture scrolling {seen} (towards "
                         f"{'older' if seen == 'up' else 'newer'} messages) in {len(against)} of {len(steps)} "
                         f"steps, but the .case.json files record \u201c{rc.direction}\u201d: "
                         + "; ".join(f"#{i + 1} {'above' if d < 0 else 'below'} #{j + 1}" for i, j, d in against)
                         + "."))
        else:
            for i, j, d in against:
                find(Finding("alignment", [j + 1, i + 1],
                             f"#{i + 1} sits {'above' if d < 0 else 'below'} #{j + 1} in the chat, against the "
                             + (f"recorded direction (\u201c{ref}\u201d)" if ref == rc.direction else
                                f"way most screenshots line up ({ref})")
                             + ": the screenshots' order and their content disagree here."))

    # file-name time (local) minus record time (UTC)
    offs = [(i, (shots[i].taken - shots[i].captured_utc.replace(tzinfo=None)).total_seconds())
            for i in recs if shots[i].taken is not None]
    if offs:
        usual = Counter(round(o) for _, o in offs).most_common(1)[0][0]
        rc.offset = float(usual)
        odd = [(i, o) for i, o in offs if abs(o - usual) > OFFSET_TOLERANCE]
        for i, o in odd:
            find(Finding("offset", [i + 1],
                         f"#{i + 1}: its file-name time minus its record time is {signed_hours(o)}; for the other "
                         f"screenshots it is {signed_hours(usual)}. The device clock, the time zone or the file "
                         "name changed during the run."))
    return rc


def run_warning(rc: RunCheck) -> str | None:
    """The line for the report's and the console's warnings, or None."""
    if not rc.findings:
        return None
    return (f"{len(rc.findings)} finding(s) in the capture run (record times, direction, file-name times); "
            "see Capture run.")
