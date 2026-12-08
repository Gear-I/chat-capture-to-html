from __future__ import annotations

import argparse
import re
import sys
from pathlib import Path

from . import __version__
from .capture import HASH_OK, find_capture_folders, load_capture
from .capture_run import check_run
from .export import write_exports
from .manifest import write_manifest
from .ocr import OcrError, make_engine
from .pipeline import build_chat
from .report import render, render_index


def _safe(name: str) -> str:
    return re.sub(r'[<>:"/\\|?*\x00-\x1f]+', "_", name).strip(" .") or "chat"


def _pics(info) -> str:
    return f"; {info.pictures} picture(s) left out of lining up" if info.pictures else ""


def _diagnose(res) -> None:
    sizes = {(i.width, i.height) for i in res.shots if i.used}
    print(f"  screen size: {', '.join(f'{w}x{h}' for w, h in sorted(sizes))}")
    print(f"  content band: rows {res.content_top}-{res.content_bottom}, columns {res.chat_left}-{res.chat_right}")
    if res.column_change:
        w = max(i.width for i in res.shots if i.used)
        step = w / len(res.column_change)
        print("  change between shots across the width (middle rows; 0 = never changes):")
        for k in range(0, len(res.column_change), 10):
            print("    " + "  ".join(f"{int(round((k + j) * step)):>4}:{v:5.1f}"
                                     for j, v in enumerate(res.column_change[k:k + 10])))
    if res.middle_match:
        print("  lining up on the middle of the screen (used to find the chat area):")
        for i, mp in sorted(res.middle_match.items()):
            if mp.matched_with is not None:
                d = mp.y - res.middle_match[mp.matched_with].y
                print(f"    #{i + 1}: matched #{mp.matched_with + 1}, scrolled {d:+d} px, diff {mp.score:.3f}")
            elif mp.note:
                print(f"    #{i + 1}: no match; previous shot: {mp.note}")
        print("  lining up on the chat area:")
    for n, (shot, info) in enumerate(zip(res.capture.shots, res.shots), 1):
        pl = info.placement
        if pl is None:
            print(f"  #{n}: not used ({info.skip_reason})")
        elif pl.matched_with is None:
            print(f"  #{n}: segment {pl.segment + 1} start" + (f"; previous shot: {pl.note}" if pl.note else "")
                  + f"; {info.bubbles} bubbles{_pics(info)}")
        else:
            print(f"  #{n}: matched #{pl.matched_with + 1}, scrolled {pl.y - res.shots[pl.matched_with].placement.y:+d} px, "
                  f"diff {pl.score:.3f}" + (f", parts moved up to {pl.moved} px on their own" if pl.moved else "")
                  + (", pictures compared too" if pl.with_pictures else "")
                  + f"; {info.bubbles} bubbles{_pics(info)}")


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(
        prog="chat-capture-to-html",
        description="Turn a UFADE Chat capture folder into an HTML chat. Every PNG is checked against its "
                    ".txt or .case.json SHA-256, OCR runs offline, and each message links to its screenshot and hash.")
    p.add_argument("folder", type=Path, help="a chat folder (screenshots/<app>/<chat>) or any folder above it")
    p.add_argument("-o", "--output", type=Path,
                   help="HTML file to write (one chat) or folder for the reports (several chats). Default: current folder")
    p.add_argument("--me", default="Device owner", help="label for right-hand bubbles (default: %(default)s)")
    p.add_argument("--them", help="label for left-hand bubbles (default: the chat folder name)")
    p.add_argument("--ocr", choices=["auto", "tesseract", "rapidocr"], default="auto",
                   help="OCR engine; auto prefers Tesseract, then RapidOCR")
    p.add_argument("--no-ocr", action="store_true",
                   help="read no text: show each message as it appears in its screenshot (no Tesseract needed)")
    p.add_argument("--lang", help="Tesseract languages, e.g. deu+eng (default: deu+eng where installed)")
    p.add_argument("--tesseract", help="path to tesseract executable")
    p.add_argument("--top", type=int, help="pixels of fixed header to ignore (default: detected)")
    p.add_argument("--bottom", type=int, help="pixels of fixed footer to ignore (default: detected)")
    p.add_argument("--left", type=int, help="pixels on the left that are not the chat, e.g. the iPad conversation list "
                                            "(default: detected)")
    p.add_argument("--right", type=int, help="pixels on the right that are not the chat (default: detected)")
    p.add_argument("--verified-only", action="store_true", help="leave out screenshots whose hash does not verify")
    p.add_argument("--diagnose", action="store_true",
                   help="print screen size, header/footer rows and how each screenshot was lined up "
                        "(numbers only, no message text), for sharing when something looks wrong")
    p.add_argument("--export-json", action="store_true",
                   help="also write every message to <report>.messages.json (IDs, text as read, screenshots, marks)")
    p.add_argument("--export-csv", action="store_true",
                   help="also write every message to <report>.messages.csv, one row per message")
    p.add_argument("-q", "--quiet", action="store_true")
    p.add_argument("--version", action="version", version=f"%(prog)s {__version__}")
    a = p.parse_args(argv)
    options = list(sys.argv[1:] if argv is None else argv)  # recorded in the evidence manifest

    say = (lambda s: None) if a.quiet else (lambda s: print(s, file=sys.stderr))
    if not a.folder.is_dir():
        p.error(f"not a folder: {a.folder}")
    folders = find_capture_folders(a.folder)
    if not folders:
        p.error(f"no PNG screenshots under {a.folder}")
    say(f"chat-capture-to-html {__version__}")
    if a.no_ocr:
        engine = None
        say("OCR: off (--no-ocr)")
    else:
        try:
            engine = make_engine(a.ocr, a.tesseract, a.lang)
        except OcrError as e:
            print(f"error: {e}", file=sys.stderr)
            print("Use --no-ocr to make the report without reading any text.", file=sys.stderr)
            return 3
        say(f"OCR: {engine.describe()}")
        for w in getattr(engine, "warnings", []):
            print(f"  ! OCR: {w}", file=sys.stderr)  # shown even with -q: it limits what the text can be

    single = len(folders) == 1
    if a.output is None:
        out_dir, out_file = Path.cwd(), None
    elif single and a.output.suffix.lower() in (".html", ".htm"):
        out_dir, out_file = a.output.parent, a.output
    else:
        out_dir, out_file = a.output, None
    out_r = out_dir.resolve()
    for f in folders:  # never write into a capture folder (CLAUDE.md 2.1): refuse before anything is written
        f_r = f.resolve()
        if out_r == f_r or f_r in out_r.parents:
            p.error(f"the report would be written into the capture folder {f}; choose a reports folder outside "
                    "it with -o (the evidence folder must stay as UFADE or ALEX wrote it)")
    out_dir.mkdir(parents=True, exist_ok=True)

    worst = 0
    written = []
    summaries = []
    for folder in folders:
        cap = load_capture(folder)
        bad = [s for s in cap.shots if s.status != HASH_OK]
        say(f"\n{folder}: {len(cap.shots)} screenshots, {len(cap.shots) - len(bad)} hash-verified")
        for s in bad:
            say(f"  ! {s.path.name}: {s.status} — {s.note}")
        dev_warns = cap.device_warnings()
        for w in dev_warns:
            say(f"  ! {w}")
        n_captions = sum(1 for s in cap.shots if s.caption)
        if n_captions:
            say(f"  {n_captions} screenshot(s) carry UFADE's accessibility caption of the focused element; "
                "shown in the screenshot table")
        for s in cap.shots:
            if s.caption_note:
                say(f"  ! {s.path.name}: {s.caption_note}")
        if bad or cap.orphan_hash_files or dev_warns:
            worst = 2
        target = out_file or out_dir / f"{_safe(cap.app)}_{_safe(cap.chat)}.html"
        n = 2
        while target in written:  # two capture folders with the same app and chat name
            target = out_dir / f"{_safe(cap.app)}_{_safe(cap.chat)}_{n}.html"
            n += 1
        res = build_chat(cap, engine, a.top, a.bottom, include_unverified=not a.verified_only, progress=lambda s: say("  " + s),
                         left=a.left, right=a.right)
        # the exports, then the manifest (naming the exports), then the report (naming both, with SHA-256)
        exports = write_exports(res, target, a.export_json, a.export_csv)
        mpath, msha = write_manifest(res, options, target, exports)
        target.write_text(render(res, target, a.me, a.them or cap.chat, manifest=(mpath.name, msha),
                                 exports=[(p.name, sha) for p, sha in exports]), encoding="utf-8")
        if any(not i.used for i in res.shots):  # a screenshot left out (not decodable, other size, changed): CLAUDE.md 2.3
            worst = 2
        say(f"  {sum(1 for m in res.messages if m.kind == 'bubble')} messages -> {target}")
        n_cut = sum(1 for m in res.messages if m.kind == "bubble" and m.cut)
        if n_cut:
            say(f"  ! {n_cut} message(s) reach past the edge of every screenshot that shows them; marked in the report")
        n_differ = sum(1 for m in res.messages if any(m.caption_diff.values()))
        if n_differ:
            say(f"  ! {n_differ} message(s) whose OCR text differs from their UFADE caption; marked in the report")
        n_doubt = sum(1 for m in res.messages if m.doubt)
        if n_doubt:
            say(f"  ! {n_doubt} message(s) found in fewer screenshots than show their place; marked in the report")
        run = check_run(res)
        if not run.checked:
            say("  capture run not checked: no .case.json record times (see the report)")
        for f in run.findings:
            say(f"  ! capture run: {f.text}")
        for w in res.warnings:
            if not w.startswith("OCR: "):  # printed once at the start; the report lists them too
                say(f"  ! {w}")
        if a.diagnose:
            _diagnose(res)
        elif len(res.segment_order) > 1:
            say("    run again with --diagnose to see why (prints numbers only, no message text)")
        written.append(target)
        summaries.append((cap, res, target))
    if len(summaries) > 1:
        index = out_dir / "index.html"
        index.write_text(render_index(summaries, index), encoding="utf-8")
        say(f"\noverview of {len(summaries)} chats, by device -> {index}")
    return worst
