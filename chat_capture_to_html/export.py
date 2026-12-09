"""Stable message IDs and the structured export (JSON and CSV) of a report's
messages.

A message's ID comes from the evidence it was read from: the SHA-256 of the
screenshot its text was read from (with --no-ocr, the one it is shown from) and
the message's box in that screenshot; the export names both as ``id_from``. The same screenshots and
settings give the same IDs; other settings that move the boxes (for example
``--top``) give other IDs.

Sides are exported as sides (``left``, ``right``, ``center``), not as people:
the side is where the app shows the bubble, not who typed it.
"""

from __future__ import annotations

import csv
import hashlib
import io
import json
from datetime import datetime, timezone
from pathlib import Path

from . import __version__

EXPORT_VERSION = "1.1"   # 1.1: marks.read_at_smaller_size
LOW_CONF = 60  # OCR confidence below which a message is marked, in the report and the export


def primary_source(m):
    """The source whose screenshot the text was read from, or the first one."""
    return next((s for s in m.sources if s.shot in m.text_from), m.sources[0])


def message_ids(res) -> list[str]:
    """One ID per message, in report order: ``M-`` and 12 hex digits."""
    ids, seen = [], {}
    for m in res.messages:
        src = primary_source(m)
        shot = res.capture.shots[src.shot]
        key = f"{shot.sha256 or shot.path.name}|{m.kind}|{','.join(map(str, src.box))}"
        mid = "M-" + hashlib.sha256(key.encode("utf-8")).hexdigest()[:12]
        seen[mid] = seen.get(mid, 0) + 1
        ids.append(mid if seen[mid] == 1 else f"{mid}-{seen[mid]}")   # never two the same in one report
    return ids


def records(res) -> list[dict]:
    """Every message and every line between messages, in report order."""
    shots = res.capture.shots
    out = []
    prev_seg = None
    for n, (m, mid) in enumerate(zip(res.messages, message_ids(res)), 1):
        src = primary_source(m)
        diffs = getattr(m, "caption_diff", {})
        out.append({
            "number": n,
            "id": mid,
            "kind": "message" if m.kind == "bubble" else "line between messages",
            "side": m.side,
            "name_read_from_screenshot": m.sender_name,
            "text": "\n".join(m.lines) if res.text_read else None,
            "time_read_from_bubble": m.time,
            "ocr_confidence": round(m.conf, 1) if res.text_read else None,
            "low_ocr_confidence": (m.kind == "bubble" and bool(m.lines) and m.conf < LOW_CONF) if res.text_read else None,
            "gap_before": prev_seg is not None and m.segment != prev_seg,
            "screenshots": [{"number": s.shot + 1, "file": shots[s.shot].path.name, "sha256": shots[s.shot].sha256,
                             "check": shots[s.shot].status, "box": list(s.box), "complete": s.complete,
                             "text_read_from": (s.shot in m.text_from) if res.text_read else None} for s in m.sources],
            "id_from": {"number": src.shot + 1, "file": shots[src.shot].path.name, "sha256": shots[src.shot].sha256,
                        "box": list(src.box)},
            "text_read_from": {"number": src.shot + 1, "file": shots[src.shot].path.name,
                               "sha256": shots[src.shot].sha256, "check": shots[src.shot].status}
            if m.text_from and res.text_read else None,
            "marks": {
                "seen_in_fewer_screenshots": getattr(m, "doubt", "") or None,
                "cut_off": getattr(m, "cut", "") or None,
                "differs_from_caption": any(diffs.values()),
                "read_at_smaller_size": bool(getattr(m, "read_smaller", False)),
            },
            "captions": [{"screenshot": si + 1, "text": c, "differs_by_characters": diffs.get(si)}
                         for si, c in getattr(m, "captions", [])],
        })
        prev_seg = m.segment
    return out


def to_json(res, report: Path) -> bytes:
    cap = res.capture
    doc = {
        "export_version": EXPORT_VERSION,
        "tool": {"name": "chat-capture-to-html", "version": __version__},
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "report": report.name,
        "capture": {"folder": str(cap.folder.resolve()), "app": cap.app, "chat": cap.chat},
        "text_read": bool(res.text_read),
        "side_means": "where the app shows the bubble (right, left, or center for dates and notices), "
                      "not who typed it",
        "messages": records(res),
    }
    return json.dumps(doc, ensure_ascii=False, indent=1).encode("utf-8")


CSV_COLUMNS = ["number", "id", "kind", "side", "name_read_from_screenshot", "text", "time_read_from_bubble",
               "ocr_confidence", "low_ocr_confidence", "gap_before", "screenshots", "text_read_from_file",
               "text_read_from_sha256", "text_read_from_check", "id_from_file", "id_from_sha256", "id_from_box",
               "seen_in_fewer_screenshots", "cut_off", "differs_from_caption", "captions", "read_at_smaller_size"]


def _cell(v) -> str:
    if v is None:
        return ""
    if isinstance(v, bool):
        return "yes" if v else "no"
    return str(v)


def _shot_cell(s: dict) -> str:
    """One screenshot of a message, with everything the JSON has for it."""
    return (f"#{s['number']} {s['file']} sha256={s['sha256']} check={s['check']} box={','.join(map(str, s['box']))} "
            f"complete={_cell(s['complete'])} text_read_from={_cell(s['text_read_from']) or 'n/a'}")


def to_csv(res) -> bytes:
    """One row per message. UTF-8 with a byte-order mark, so Excel on Windows
    reads the letters right. Text is written exactly as read."""
    buf = io.StringIO()
    w = csv.writer(buf, lineterminator="\r\n")
    w.writerow(CSV_COLUMNS)
    for r in records(res):
        tf = r["text_read_from"]
        w.writerow([_cell(x) for x in [
            r["number"], r["id"], r["kind"], r["side"], r["name_read_from_screenshot"], r["text"],
            r["time_read_from_bubble"], r["ocr_confidence"], r["low_ocr_confidence"], r["gap_before"],
            "; ".join(_shot_cell(s) for s in r["screenshots"]),
            tf and tf["file"], tf and tf["sha256"], tf and tf["check"], r["id_from"]["file"], r["id_from"]["sha256"],
            ",".join(map(str, r["id_from"]["box"])),
            r["marks"]["seen_in_fewer_screenshots"], r["marks"]["cut_off"], r["marks"]["differs_from_caption"],
            " | ".join(f"#{c['screenshot']} (differs by {_cell(c['differs_by_characters']) or 'not compared'}): {c['text']}"
                       for c in r["captions"]),
            r["marks"]["read_at_smaller_size"],
        ]])
    return ("﻿" + buf.getvalue()).encode("utf-8")


def write_exports(res, report: Path, json_out: bool, csv_out: bool) -> list[tuple[Path, str]]:
    """Write the asked-for exports next to ``report``; return (path, SHA-256) each."""
    written = []
    for wanted, suffix, data in ((json_out, ".messages.json", lambda: to_json(res, report)),
                                 (csv_out, ".messages.csv", lambda: to_csv(res))):
        if wanted:
            path = report.with_name(report.stem + suffix)
            raw = data()
            path.write_bytes(raw)
            written.append((path, hashlib.sha256(raw).hexdigest()))
    return written
