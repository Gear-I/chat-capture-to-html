"""Turn a verified capture into an ordered list of messages."""

from __future__ import annotations

import hashlib
import io
import re
from collections import Counter
from dataclasses import dataclass, field

import numpy as np
from PIL import Image

from .bubbles import Bubble, background_color, find_bubbles, luminance
from .capture import Capture
from .layout import (Placement, blank_pictures, column_change, content_band, find_chat_pane, moving_strips,
                     picture_boxes, place_shots, to_gray, trim_unsteady_edges)
from .ocr import Line

TIME_TAIL_RE = re.compile(r"^(?P<body>.*?)[\s,]*(?P<time>\d{1,2}[:.\-]\d{2}(?:\s?[AaPp]\.?\s?[Mm]\.?)?)[\s\W_vVwW]{0,4}$")
DATEISH_RE = re.compile(r"\d{1,2}[:.]\d{2}|\d{1,2}\.\s?\d{1,2}\.|\b(today|yesterday|heute|gestern|mon|tue|wed|thu|fri|sat|sun|"
                        r"montag|dienstag|mittwoch|donnerstag|freitag|samstag|sonntag|jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec|"
                        r"mär|mai|okt|dez)", re.I)


@dataclass
class Source:
    shot: int                    # index into Capture.shots
    box: tuple[int, int, int, int]  # x0, y0, x1, y1 in full-screenshot pixels
    complete: bool


@dataclass
class Message:
    kind: str                    # "bubble" or "meta"
    segment: int
    gy0: int
    gy1: int
    x0: int
    x1: int
    side: str = "center"
    color: tuple[int, int, int] | None = None
    color_group: int | None = None
    lines: list[str] = field(default_factory=list)
    conf: float = 0.0
    time: str | None = None
    sender_name: str | None = None
    sources: list[Source] = field(default_factory=list)
    text_from: list[int] = field(default_factory=list)
    is_name_label: bool = False
    views: list[Source] = field(default_factory=list)  # what to show when no text was read, top to bottom
    doubt: str = ""              # why this may not be a message (seen in fewer shots than show its spot)
    cut: str = ""                # "top", "bottom" or "top and bottom": that edge of the message is in no screenshot
    captions: list[tuple[int, str]] = field(default_factory=list)  # (shot, UFADE caption) whose text is this message's
    caption_diff: dict[int, int] = field(default_factory=dict)  # shot -> characters the OCR text differs from that caption
    read_smaller: bool = False   # nothing was read at full size; some of the text was read at a smaller size

    @property
    def text(self) -> str:
        return "\n".join(self.lines)


@dataclass
class ShotInfo:
    width: int = 0
    height: int = 0
    used: bool = False
    skip_reason: str = ""
    placement: Placement | None = None
    bubbles: int = 0
    pictures: int = 0    # pictures (photos, GIFs) left out when lining shots up


@dataclass
class ChatResult:
    capture: Capture
    shots: list[ShotInfo]
    messages: list[Message]          # in chat order, segments already arranged
    segment_order: list[int]
    content_top: int
    content_bottom: int
    header_text: str
    color_groups: list[dict]
    ocr_engine: str
    bubble_times_stripped: bool
    warnings: list[str]
    chat_left: int = 0               # columns of the chat pane (iPad: beside the conversation list)
    chat_right: int = 0
    middle_match: dict[int, Placement] = field(default_factory=dict)  # shot index -> first try on the middle rows
    column_change: list[float] = field(default_factory=list)  # per 1/40 of the width, for --diagnose
    text_read: bool = True           # False with --no-ocr: messages are views of the screenshots
    ocr_setup: list[tuple[str, str]] = field(default_factory=list)  # program, settings, files and their SHA-256


# ---------------------------------------------------------------- helpers

def _prep(crop: np.ndarray, fill: tuple[int, int, int], scale: int, pad: int = 12,
          outside: np.ndarray | None = None) -> np.ndarray:
    if outside is not None:
        crop = crop.copy()
        crop[outside] = fill
    gray = to_gray(crop.astype(np.float32))
    if luminance(fill) < 128:
        gray = 255 - gray
    gray = np.clip(gray, 0, 255).astype(np.uint8)
    if scale > 1:
        gray = np.kron(gray, np.ones((scale, scale), np.uint8))
    bgval = int(np.median(np.concatenate([gray[0], gray[-1], gray[:, 0], gray[:, -1]])))
    return np.pad(gray, pad, constant_values=bgval)


SMALLER = (1 / 2, 2 / 5, 1 / 3)   # sizes a missed row is read at again, in this order


def _shrink(crop: np.ndarray, factor: float) -> np.ndarray:
    """The crop at ``factor`` of its size (in memory only; the screenshot is not changed)."""
    h, w = crop.shape[:2]
    return np.asarray(Image.fromarray(crop.astype(np.uint8)).resize(
        (max(1, round(w * factor)), max(1, round(h * factor))), Image.Resampling.BOX))


def _good(line: Line, min_conf: float) -> bool:
    return line.conf >= min_conf and any(ch.isalnum() for ch in line.text)


def _join_rows(lines: list[Line]) -> list[Line]:
    """Sparse OCR returns words in separate blocks; glue words that share a row."""
    lines = sorted(lines, key=lambda l: (l.y0 + l.y1) / 2)
    rows: list[list[Line]] = []
    for l in lines:
        mid = (l.y0 + l.y1) / 2
        for row in rows:
            r = row[0]
            if r.y0 <= mid <= r.y1:
                row.append(l)
                break
        else:
            rows.append([l])
    out = []
    for row in rows:
        row.sort(key=lambda l: l.x0)
        cur = row[0]
        for l in row[1:]:
            hgt = max(cur.y1 - cur.y0, l.y1 - l.y0)
            if l.x0 - cur.x1 < 2.5 * hgt:
                cur = Line(cur.text + " " + l.text, min(cur.conf, l.conf), cur.x0, min(cur.y0, l.y0), l.x1, max(cur.y1, l.y1))
            else:
                out.append(cur)
                cur = l
        out.append(cur)
    return sorted(out, key=lambda l: (l.y0, l.x0))


class _UF:
    def __init__(self, n):
        self.p = list(range(n))

    def find(self, a):
        while self.p[a] != a:
            self.p[a] = self.p[self.p[a]]
            a = self.p[a]
        return a

    def union(self, a, b):
        self.p[self.find(a)] = self.find(b)


# ---------------------------------------------------------------- main

def build_chat(cap: Capture, engine, top: int | None = None, bottom: int | None = None,
               include_unverified: bool = True, min_conf: float = 45.0, progress=lambda s: None,
               left: int | None = None, right: int | None = None) -> ChatResult:
    warnings: list[str] = [f"OCR: {w}" for w in getattr(engine, "warnings", [])]  # what the engine cannot read
    infos = [ShotInfo() for _ in cap.shots]
    images: dict[int, np.ndarray] = {}
    for i, s in enumerate(cap.shots):
        if not s.verified and not include_unverified:
            infos[i].skip_reason = f"hash {s.status}; excluded (--verified-only)"
            continue
        # Read the file once and decode exactly those bytes, after checking they are
        # the bytes that were hashed: a file changed since then is not analysed.
        try:
            data = s.path.read_bytes()
        except OSError as e:
            infos[i].skip_reason = f"cannot read the file: {e}"
            warnings.append(f"{s.path.name}: skipped, cannot be read ({e})")
            continue
        if hashlib.sha256(data).hexdigest() != s.sha256:
            infos[i].skip_reason = "the file changed after it was hashed; not analysed"
            warnings.append(f"{s.path.name}: skipped, the file changed after it was hashed")
            continue
        try:
            with Image.open(io.BytesIO(data)) as im:
                arr = np.asarray(im.convert("RGB"))
        except Exception as e:  # noqa: BLE001 - any decode failure skips the shot, and says so
            infos[i].skip_reason = f"cannot decode PNG: {e}"
            warnings.append(f"{s.path.name}: skipped, cannot be decoded as a PNG image")
            continue
        infos[i].height, infos[i].width = arr.shape[:2]
        images[i] = arr

    if not images:
        return ChatResult(cap, infos, [], [], 0, 0, "", [], engine.describe() if engine is not None else "none (--no-ocr)",
                          False, warnings + ["no usable screenshots"], text_read=engine is not None,
                          ocr_setup=engine.setup() if engine is not None and hasattr(engine, "setup") else [])

    size = Counter(a.shape[:2] for a in images.values()).most_common(1)[0][0]
    for i in list(images):
        if images[i].shape[:2] != size:
            infos[i].skip_reason = f"size {images[i].shape[1]}x{images[i].shape[0]} differs from the other shots"
            warnings.append(f"{cap.shots[i].path.name}: skipped, different screen size")
            del images[i]
    idx = sorted(images)
    H, W = size
    grays = [to_gray(images[i].astype(np.float32)) for i in idx]
    # On an iPad the conversation list sits beside the chat and never scrolls:
    # work on the chat pane only, and shift boxes back to screenshot pixels.
    profile = column_change(grays) if len(grays) > 1 else np.zeros(W)
    if left is None and right is None:
        xo, x_end = find_chat_pane(grays)
    else:
        auto = find_chat_pane(grays)
        xo = auto[0] if left is None else max(0, min(left, W - 1))
        x_end = auto[1] if right is None else max(xo + 1, W - right)
    if (xo, x_end) != (0, W):
        images = {i: images[i][:, xo:x_end] for i in images}
        grays = [g[:, xo:x_end] for g in grays]
        W = x_end - xo
    keep = moving_strips(grays)  # leave strips that barely change (a sliver of the list) out of matching
    raw_grays = list(grays)  # with pictures, for shots that only a still photo can line up
    # Pictures are left out when lining shots up: a GIF shows a different frame
    # in every screenshot. Only these working copies are marked; where either
    # of two shots has a picture, that spot is not compared.
    pictures: dict[int, list[tuple[int, int, int, int]]] = {}
    for k, i in enumerate(idx):
        bg = background_color(images[i])
        boxes = _trim_pictures(images[i], picture_boxes(images[i], bg), bg)
        pictures[i] = boxes
        infos[i].pictures = len(boxes)
        grays[k] = blank_pictures(grays[k], boxes)
    middle: list[Placement] = []
    if top is None or bottom is None:
        t_auto, b_auto, middle = content_band(grays, keep)
        t_auto, b_auto = trim_unsteady_edges(grays, t_auto, b_auto, keep)
    else:
        t_auto, b_auto = top, bottom
    top = t_auto if top is None else top
    bottom = b_auto if bottom is None else (H - bottom if bottom >= 0 else H)
    bands = [images[i][top:bottom] for i in idx]
    bh = bottom - top

    progress(f"lining up {len(idx)} screenshots")
    places = place_shots([g[top:bottom] for g in grays], keep=keep, raw_bands=[g[top:bottom] for g in raw_grays])
    for k, i in enumerate(idx):
        infos[i].used = True
        pl = places[k]
        infos[i].placement = Placement(pl.segment, pl.y, idx[pl.matched_with] if pl.matched_with is not None else None,
                                       pl.score, pl.note, pl.moved, pl.with_pictures)

    # ------------------------------------------------ bubbles on the shared axis
    inst = []  # (k, bubble, segment, gy0, gy1)
    bgs = []
    for k, band in enumerate(bands):
        bg = background_color(band)
        bgs.append(bg)
        # A flat patch inside a photo or GIF is not a message bubble.
        bubbles = [b for b in find_bubbles(band, bg) if not _inside_picture(b, pictures[idx[k]], top, band, bg)]
        infos[idx[k]].bubbles = len(bubbles)
        pl = places[k]
        for b in bubbles:
            inst.append((k, b, pl.segment, pl.y + b.y0, pl.y + b.y1))

    uf = _UF(len(inst))
    for a in range(len(inst)):
        ka, ba, sa, a0, a1 = inst[a]
        for b in range(a + 1, len(inst)):
            kb, bb, sb, b0, b1 = inst[b]
            if ka == kb or sa != sb or ba.side != bb.side:
                continue
            inter = min(a1, b1) - max(a0, b0)
            xin = min(ba.x1, bb.x1) - max(ba.x0, bb.x0)
            if xin <= 0.5 * min(ba.x1 - ba.x0, bb.x1 - bb.x0):
                continue
            # Two pieces of one message taller than the screen: each runs past the
            # chat area's edge into the stretch the other one shows.
            continues = inter > 60 and ((ba.cut_bottom and bb.cut_top and a0 < b0 and a1 < b1)
                                        or (bb.cut_bottom and ba.cut_top and b0 < a0 and b1 < a1))
            if inter > 0.5 * min(a1 - a0, b1 - b0) or continues:
                uf.union(a, b)
    clusters: dict[int, list[int]] = {}
    for a in range(len(inst)):
        clusters.setdefault(uf.find(a), []).append(a)

    scale = 2 if W < 900 else 1
    messages: list[Message] = []
    progress(f"reading {len(clusters)} message bubbles" if engine is not None else f"found {len(clusters)} message bubbles")
    for members in clusters.values():
        members.sort(key=lambda a: inst[a][0])
        seg = inst[members[0]][2]
        gy0 = min(inst[a][3] for a in members)
        gy1 = max(inst[a][4] for a in members)
        sources = []
        for a in members:
            k, b, _, _, _ = inst[a]
            sources.append(Source(idx[k], (b.x0 + xo, b.y0 + top, b.x1 + xo, b.y1 + top), b.complete))
        complete = [a for a in members if inst[a][1].complete]
        if complete:
            # prefer hash-verified shots, then the copy furthest from either band edge
            chosen = [max(complete, key=lambda a: (cap.shots[idx[inst[a][0]]].verified,
                                                   min(inst[a][1].y0, bh - inst[a][1].y1)))]
        else:
            chosen = members
        got: list[tuple[float, Line, float, float]] = []  # (gy mid, line, gy0, gy1)
        halved_ids: set[int] = set()  # lines read at a smaller size
        for a in (chosen if engine is not None else []):
            k, b, _, g0, _ = inst[a]
            crop = bands[k][b.y0:b.y1, b.x0:b.x1]
            lines = _join_rows(engine.read(_prep(crop, b.color, scale, outside=b.outside), block=True))
            plain = crop.copy()
            if b.outside is not None:
                plain[b.outside] = b.color  # rounded corners and neighbours are not ink
            missed, halved = _read_missed(engine, plain, b.color, scale, lines, min_conf * 0.6, 0.08 * W, pad=12)
            halved_ids |= {id(l) for l in halved}
            for l in lines + missed:
                if not _good(l, min_conf * 0.6):
                    continue
                ly0 = (l.y0 - 12) / scale
                ly1 = (l.y1 - 12) / scale
                if (b.cut_top and ly0 < 3) or (b.cut_bottom and ly1 > (b.y1 - b.y0) - 3):
                    continue  # glyphs sliced by the band edge
                got.append(((g0 + ly0 + g0 + ly1) / 2, l, g0 + ly0, g0 + ly1))
        got.sort(key=lambda t: t[0])
        kept: list[tuple[float, Line, float, float]] = []
        for g in got:
            if kept and abs(g[0] - kept[-1][0]) < 0.5 * (g[3] - g[2]):
                if g[1].conf > kept[-1][1].conf:
                    kept[-1] = g
                continue
            kept.append(g)
        b0 = inst[members[0]][1]
        colors = np.array([inst[a][1].color for a in members])
        msg = Message("bubble", seg, gy0, gy1, b0.x0, b0.x1, side=b0.side,
                      color=tuple(int(v) for v in np.median(colors, axis=0)),
                      lines=[g[1].text for g in kept],
                      conf=float(np.mean([g[1].conf for g in kept])) if kept else 0.0,
                      sources=sources, text_from=sorted({idx[inst[a][0]] for a in chosen}),
                      read_smaller=any(id(g[1]) in halved_ids for g in kept))
        # Is each end of the message in some screenshot? One of the pieces that
        # reach furthest up (down) must show where the bubble ends. A message
        # taller than the screen, which UFADE's scrolling can jump past, may
        # lose one or both ends; that is shown, not hidden.
        top_seen = any(_shows_end(inst[a][1], "top", images[idx[inst[a][0]]], top, bgs[inst[a][0]])
                       for a in members if inst[a][3] <= gy0 + 4)
        bottom_seen = any(_shows_end(inst[a][1], "bottom", images[idx[inst[a][0]]], top, bgs[inst[a][0]])
                          for a in members if inst[a][4] >= gy1 - 4)
        # Only a message taller than the chat area (cut at both ends in some
        # shot) is marked. A shorter one is whole in some shot unless it sits
        # at the start or end of a run, where the gap marker or the start of
        # the capture already says that the chat goes on beyond.
        taller = any(inst[a][1].cut_top and inst[a][1].cut_bottom for a in members)
        msg.cut = "" if not taller else " and ".join(
            x for x, seen in (("top", top_seen), ("bottom", bottom_seen)) if not seen)
        for a in sorted(chosen, key=lambda a: inst[a][3]):
            k, b, _, _, _ = inst[a]
            msg.views.append(Source(idx[k], (b.x0 + xo, b.y0 + top, b.x1 + xo, b.y1 + top), b.complete))
        messages.append(msg)

    _flag_partly_seen(messages, places, idx, bh)

    # ------------------------------------------------ text outside bubbles
    progress("reading text between bubbles" if engine is not None else "finding lines between bubbles")
    metas: list[Message] = []
    # Chat content lies between the outermost bubble edges. Looking for date and
    # name lines only there keeps out anything at the pane's sides that is not
    # chat: a strip of the iPad conversation list, a scroll indicator.
    cx0 = min((b.x0 for _, b, _, _, _ in inst), default=0)
    cx1 = max((b.x1 for _, b, _, _, _ in inst), default=W)
    for k, band in enumerate(bands):
        bg = bgs[k]
        masked = band.copy()
        for (kk, b, _, _, _) in inst:
            if kk == k:
                masked[max(0, b.y0 - 4):b.y1 + 4, max(0, b.x0 - 4):b.x1 + 4] = bg
        inner = masked[:, cx0:cx1]
        if engine is None:
            lines = [Line("", 0.0, x0 * scale, y0 * scale, x1 * scale, y1 * scale)
                     for x0, y0, x1, y1 in _ink_lines(inner, bg)]
            smaller = []
        else:
            lines = _join_rows(engine.read(_prep(inner, bg, scale, pad=0), block=False))
            missed, halved = _read_missed(engine, inner, bg, scale, lines, min_conf, 0.08 * W)
            lines += missed
            smaller = halved
        smaller = {(l.y0, l.y1) for l in smaller}  # rows read at a smaller size
        lines = [Line(l.text, l.conf, l.x0 + cx0 * scale, l.y0, l.x1 + cx0 * scale, l.y1) for l in lines]
        pl = places[k]
        for l in lines:
            if engine is not None and not _good(l, min_conf):
                continue
            y0, y1 = l.y0 / scale, l.y1 / scale
            x0, x1 = int(l.x0 / scale), int(l.x1 / scale)
            if y0 < 3 or y1 > bh - 3:
                continue
            g0, g1 = int(pl.y + y0), int(pl.y + y1)
            src = Source(idx[k], (x0 + xo, int(y0) + top, x1 + xo, int(y1) + top), True)
            dup = None
            for m in metas:
                if m.segment == pl.segment and abs((m.gy0 + m.gy1) / 2 - (g0 + g1) / 2) < 0.6 * (g1 - g0) \
                        and min(m.x1, x1) - max(m.x0, x0) > 0:
                    dup = m
                    break
            if dup:
                dup.sources.append(src)
                if engine is None:
                    # show the copy from a verified shot where there is one
                    if cap.shots[idx[k]].verified and not cap.shots[dup.text_from[0]].verified:
                        dup.text_from, dup.views = [idx[k]], [src]
                elif l.conf > dup.conf:
                    dup.lines, dup.conf, dup.text_from = [l.text], l.conf, [idx[k]]
                    dup.read_smaller = (l.y0, l.y1) in smaller
                continue
            metas.append(Message("meta", pl.segment, g0, g1, x0, x1, side="center",
                                 lines=[l.text] if engine is not None else [], conf=l.conf,
                                 sources=[src], text_from=[idx[k]], views=[src] if engine is None else [],
                                 read_smaller=(l.y0, l.y1) in smaller))

    # ------------------------------------------------ order, segments, extras
    deltas = [p.y - places[p.matched_with].y for p in places if p.matched_with is not None]
    scrolled_up = sum(1 for d in deltas if d < 0) > sum(1 for d in deltas if d > 0)
    segs = sorted({p.segment for p in places}, reverse=scrolled_up)
    if len(segs) > 1:
        warnings.append(f"{len(segs) - 1} place(s) where consecutive screenshots did not overlap; "
                        "messages may be missing or repeated there")

    allm = messages + metas
    allm.sort(key=lambda m: (segs.index(m.segment), m.gy0, m.x0))

    for m in allm:
        if m.kind == "bubble" and m.side == "center":
            m.kind = "meta"
    if engine is not None:  # names and in-bubble times need the text
        _attach_names(allm, W)
        stripped = _strip_bubble_times(allm)
    else:
        stripped = False
    groups = _color_groups(allm)
    header = _read_header(images[idx[0]][:top], engine) if engine is not None and top > H * 0.04 else ""
    for m in messages:
        if not m.lines and engine is not None:
            m.lines = ["[no text recognised — open the screenshot]"]
    if engine is not None:  # matching a caption to a message needs the message's text
        _attach_captions(messages, cap)
    return ChatResult(cap, infos, [m for m in allm if not m.is_name_label], segs, top, bottom, header, groups,
                      engine.describe() if engine is not None else "none (--no-ocr)", stripped, warnings, xo, xo + W,
                      {idx[k]: Placement(p.segment, p.y, idx[p.matched_with] if p.matched_with is not None else None,
                                         p.score, p.note) for k, p in enumerate(middle)},
                      [float(c.mean()) for c in np.array_split(profile, 40)], engine is not None,
                      engine.setup() if engine is not None and hasattr(engine, "setup") else [])


def _words(text: str) -> list[str]:
    return re.findall(r"\w+", text.lower().replace("|", "i"))


def _attach_captions(messages: list[Message], cap: Capture, need: float = 0.7, share: float = 0.3) -> None:
    """Give each UFADE accessibility caption to the message it describes.

    The caption names the element UFADE focused before a screenshot; when that
    is a message, its text is in the caption, after who it is from and before
    extras such as the time. Without the element's position, the message is
    found by text: among the bubbles in that screenshot, the one whose OCR
    words are (nearly) all in the caption, and which makes up a fair share of
    it. A caption that fits no message (a button, say), or two equally well,
    stays with its screenshot only."""
    for i, shot in enumerate(cap.shots):
        if not shot.caption:
            continue
        words = _words(shot.caption)
        pool = set(words)
        scored = []
        for m in messages:
            if m.kind != "bubble" or not m.lines or all(s.shot != i for s in m.sources):
                continue
            mine = _words(" ".join(m.lines))
            if not mine:
                continue
            hit = sum(1 for w in mine if w in pool)
            scored.append((hit / len(mine), hit / len(words), m))
        good = sorted((s for s in scored if s[0] >= need and s[1] >= share), key=lambda s: (s[0], s[1]), reverse=True)
        if not good or (len(good) > 1 and good[0][0] - good[1][0] < 0.1 and good[0][1] - good[1][1] < 0.1):
            continue
        msg = good[0][2]
        msg.captions.append((i, shot.caption))
        msg.caption_diff[i] = caption_difference(" ".join(msg.lines), shot.caption)


# Emoji and the joiners and variation selectors between them: OCR does not read
# them (README, Limits), so they are left out when OCR text and caption are compared.
_EMOJI = re.compile("[\U0001F000-\U0001FAFF\u2600-\u27BF\uFE0F\u200D]")
# iOS writes typographic quotes and apostrophes (’ “ ”) where OCR reads straight
# ones (' "): the same mark, so it is not counted as a difference.
_QUOTES = str.maketrans({"\u2018": "'", "\u2019": "'", "\u201a": "'", "\u201b": "'", "\u2032": "'",
                         "\u201c": '"', "\u201d": '"', "\u201e": '"', "\u201f": '"', "\u2033": '"'})


def caption_difference(text: str, caption: str) -> int:
    """By how many characters the OCR ``text`` of a message differs from the
    stretch of its UFADE ``caption`` that matches it best (the caption also
    holds who it is from, the time and so on, which are not compared). It is
    an edit distance: characters added, missing or different. Runs of spaces
    and line breaks count as one space, curly and straight quotes and
    apostrophes count as the same, and emoji are left out. Nothing is
    changed: the OCR text stays as it was read."""
    a = " ".join(_EMOJI.sub("", text).translate(_QUOTES).split())
    b = " ".join(_EMOJI.sub("", caption).translate(_QUOTES).split())
    if not a:
        return 0
    prev = [0] * (len(b) + 1)          # the match may start anywhere in the caption
    for i, ca in enumerate(a, 1):
        cur = [i] + [0] * len(b)
        for j, cb in enumerate(b, 1):
            cur[j] = min(prev[j] + 1, cur[j - 1] + 1, prev[j - 1] + (ca != cb))
        prev = cur
    return min(prev)                   # and end anywhere


def _shows_end(b: Bubble, side: str, img: np.ndarray, top: int, bg, reach: int = 80) -> bool:
    """True when the bubble's ``side`` ("top" or "bottom") end is in the
    screenshot ``img`` (chat pane, screen coordinates; the bubble in chat-area
    coordinates, which start at row ``top``).

    A bubble that does not touch that edge of the chat area ends inside it.
    One that does may end exactly there, or just beyond, outside the chat area
    but still in the screenshot: it is followed outwards, up to ``reach``
    rows. If chat background follows, the end is in the screenshot. If the
    bubble runs into something else first (a blurred title, a floating
    control, the input bar, the edge of the screen), its end is not."""
    if not (b.cut_top if side == "top" else b.cut_bottom):
        return True
    h = img.shape[0]
    x0, x1 = b.x0, b.x1
    colour = np.array(b.color, np.int16)
    back = np.array(bg, np.int16)
    rows = (range(top + b.y0 - 1, max(-1, top + b.y0 - 1 - reach), -1) if side == "top"
            else range(top + b.y1, min(h, top + b.y1 + reach)))
    for r in rows:
        seg = img[r, x0:x1].astype(np.int16)
        if (np.abs(seg - back).sum(axis=1) <= 30).mean() >= 0.9:
            return True                           # background: the bubble ended
        if (np.abs(seg - colour).sum(axis=1) <= 40).mean() < 0.3:
            return False                          # something else covers it
    return False


def _flag_partly_seen(messages, places, idx, bh: int, margin: int = 8) -> None:
    """Mark bubbles found in fewer screenshots than show their whole spot.

    A real message is in every screenshot whose chat area shows its place in
    the chat. A part of an animated picture (GIF, sticker), a typing
    indicator or a passing overlay is only in some of them. Such bubbles stay
    in the report, marked, so the reader can check them against the shots."""
    by_seg_shot = {}  # (segment, shot index) -> top of that shot's chat area on the shared axis
    for k, i in enumerate(idx):
        pl = places[k]
        by_seg_shot[(pl.segment, i)] = pl.y
    for m in messages:
        if m.kind != "bubble":
            continue
        found = {s.shot for s in m.sources}
        showing = {i for (seg, i), y in by_seg_shot.items()
                   if seg == m.segment and y <= m.gy0 - margin and y + bh >= m.gy1 + margin}
        missing = showing - found
        if missing:
            m.doubt = (f"seen in {len(found)} of {len(found | showing)} screenshots that show this spot "
                       f"(not in {', '.join('#' + str(i + 1) for i in sorted(missing))}); "
                       "may not be a message, for example part of an animated picture")


def _trim_pictures(img: np.ndarray, boxes, bg) -> list[tuple[int, int, int, int]]:
    """Picture boxes without the real bubbles caught at their top or bottom.

    A picture area can take in a bubble sent just before or after it, because
    the gap between them is small. Such a bubble is chat and must still be
    compared when lining shots up, so the box is cut back to exclude it."""
    if not boxes:
        return boxes
    bubbles = find_bubbles(img, bg)
    out = []
    for x0, y0, x1, y1 in boxes:
        for b in bubbles:
            ov_w = min(b.x1, x1) - max(b.x0, x0)
            ov_h = min(b.y1, y1) - max(b.y0, y0)
            if ov_w <= 0 or ov_h <= 0 or ov_w * ov_h < 0.5 * (b.x1 - b.x0) * (b.y1 - b.y0):
                continue
            if _surrounded_by_background(b, img, bg):
                if (b.y0 + b.y1) / 2 > (y0 + y1) / 2:
                    y1 = min(y1, b.y0 - 2)
                else:
                    y0 = max(y0, b.y1 + 2)
        if y1 - y0 <= 20:
            continue
        # the bubble may have been wider than the picture: shrink to what is left
        cols = np.where((np.abs(img[y0:y1, x0:x1].astype(np.int16) - np.array(bg, np.int16)).sum(axis=2) > 30).any(axis=0))[0]
        if len(cols):
            x0, x1 = x0 + int(cols[0]), x0 + int(cols[-1]) + 1
        out.append((x0, y0, x1, y1))
    return out


def _surrounded_by_background(b: Bubble, img: np.ndarray, bg, ring: int = 6) -> bool:
    """True when at least three of the four sides of the bubble's box are
    mostly chat background, in a strip ``ring`` pixels wide.

    A real bubble sent right before or after a picture touches it on one side
    (top or bottom); the other three are background. A flat patch inside a
    photo or GIF is surrounded by the picture on all sides, or on two or three
    at its edge. Sides are judged one by one, so a long side covered by the
    picture does not outweigh the other three."""
    h, w, _ = img.shape
    near = lambda a: (np.abs(a.astype(np.int16) - np.array(bg, np.int16)).sum(axis=2) <= 30)  # noqa: E731
    strips = (img[max(0, b.y0 - ring):b.y0, b.x0:b.x1], img[b.y1:min(h, b.y1 + ring), b.x0:b.x1],
              img[b.y0:b.y1, max(0, b.x0 - ring):b.x0], img[b.y0:b.y1, b.x1:min(w, b.x1 + ring)])
    # a side at the edge of the screenshot has no strip: nothing there to be a picture
    clear = sum(1 for s in strips if s.size == 0 or float(near(s).mean()) >= 0.5)
    return clear >= 3


def _inside_picture(b: Bubble, boxes, top: int, band: np.ndarray, bg) -> bool:
    """True when bubble ``b`` (band coordinates) is a flat patch of a picture:
    most of it lies inside one of the picture boxes (screen coordinates, chat
    pane) and what surrounds it is picture, not chat background."""
    area = max(1, (b.x1 - b.x0) * (b.y1 - b.y0))
    if not any(max(0, min(b.x1, x1) - max(b.x0, x0)) * max(0, min(b.y1 + top, y1) - max(b.y0 + top, y0)) > 0.5 * area
               for x0, y0, x1, y1 in boxes):
        return False
    return not _surrounded_by_background(b, band, bg)


def _read_missed(engine, inner: np.ndarray, bg, scale: int, lines: list[Line], min_conf: float,
                 max_h: float, margin: int = 8, pad: int = 0) -> tuple[list[Line], list[Line]]:
    """Rows of text that reading a whole bubble, or the whole strip between
    bubbles, left out. Each row of ink that no read line covers is read once
    more on its own: at full size, then at the ``SMALLER`` sizes until one
    gives text. Some models (Tesseract's Arabic) read nothing from a row in a
    larger block, or from text this large, and which smaller size works
    differs between versions. Only a reading that passes ``min_conf`` is kept. Ink taller than
    ``max_h`` is no line of text (a picture, a sticker) and is left alone.
    Returns the lines, in the coordinates of reading ``inner`` at ``scale``
    with ``pad``, and the ones among them that were read at a smaller size."""
    rows: dict[tuple[int, int], list[int]] = {}
    for x0, y0, x1, y1 in _ink_lines(inner, bg):  # the pieces of one row form one crop
        r = rows.setdefault((y0, y1), [x0, x1])
        r[0], r[1] = min(r[0], x0), max(r[1], x1)
    found: list[Line] = []
    halved: list[Line] = []
    for (y0, y1), (x0, x1) in sorted(rows.items()):
        if y1 - y0 > max_h:
            continue
        if any(_good(l, min_conf) and (l.y0 - pad) / scale < y1 and (l.y1 - pad) / scale > y0 for l in lines):
            continue
        crop = inner[max(0, y0 - margin):y1 + margin, max(0, x0 - margin):x1 + margin]
        for factor in (1, *SMALLER):
            got = [l for l in _join_rows(engine.read(_prep(crop if factor == 1 else _shrink(crop, factor), bg, scale),
                                                     block=True)) if _good(l, min_conf)]
            if got:
                line = Line(" ".join(l.text for l in got), float(np.mean([l.conf for l in got])),
                            x0 * scale + pad, y0 * scale + pad, x1 * scale + pad, y1 * scale + pad)
                found.append(line)
                if factor != 1:
                    halved.append(line)
                break
    return found, halved


def _ink_lines(band: np.ndarray, bg: tuple[int, int, int]) -> list[tuple[int, int, int, int]]:
    """Lines of text or symbols outside the bubbles (dates, names, notices),
    found without OCR: runs of rows with ink, each split where it has wide gaps.
    Specks smaller than a line of small text (wallpaper dots) are left out."""
    h, w, _ = band.shape
    ink = np.abs(band.astype(np.int16) - np.array(bg, dtype=np.int16)).sum(axis=2) > 60
    min_h, gap_y, gap_x = max(8, int(w * 0.012)), max(2, int(w * 0.008)), max(12, int(w * 0.06))
    rows = ink.sum(axis=1) > 0
    out = []
    y = 0
    while y < h:
        if not rows[y]:
            y += 1
            continue
        y0, quiet = y, 0
        while y < h and quiet <= gap_y:
            quiet = 0 if rows[y] else quiet + 1
            y += 1
        y1 = y - quiet
        if y1 - y0 < min_h:
            continue
        cols = np.flatnonzero(ink[y0:y1].any(axis=0))
        start = prev = cols[0]
        for c in list(cols[1:]) + [None]:
            if c is None or c - prev > gap_x:
                if prev + 1 - start >= max(min_h, int(w * 0.02)) and ink[y0:y1, start:prev + 1].sum() > min_h * 4:
                    out.append((int(start), int(y0), int(prev + 1), int(y1)))
                if c is not None:
                    start = c
            if c is not None:
                prev = c
    return out


def _attach_names(allm: list[Message], width: int) -> None:
    """Small text just above a left-hand bubble is the sender's name (group chats)."""
    current = None
    for i, m in enumerate(allm):
        if m.kind == "bubble":
            if m.side == "left":
                m.sender_name = current
            else:
                current = None
            continue
        nxt = allm[i + 1] if i + 1 < len(allm) else None
        h = m.gy1 - m.gy0
        if (nxt is not None and nxt.kind == "bubble" and nxt.side == "left" and nxt.segment == m.segment
                and 0 <= nxt.gy0 - m.gy1 < 1.5 * h and abs(m.x0 - nxt.x0) < 0.1 * width
                and not DATEISH_RE.search(m.text)):
            m.is_name_label = True
            current = m.text.strip()
        else:
            current = None


def _strip_bubble_times(allm: list[Message]) -> bool:
    """Apps like WhatsApp print the time inside each bubble. Split it off, but only
    when most bubbles end in a time, so a message that merely ends in "18:30" in
    an app without in-bubble times is left alone."""
    bubbles = [m for m in allm if m.kind == "bubble" and m.lines]
    hits = [TIME_TAIL_RE.match(m.lines[-1]) for m in bubbles]
    if not bubbles or sum(1 for h in hits if h) < 0.5 * len(bubbles):
        return False
    for m, h in zip(bubbles, hits):
        if h:
            m.time = h["time"]
            body = h["body"].strip()
            if body:
                m.lines[-1] = body
            else:
                m.lines.pop()
    return True


def _color_groups(allm: list[Message]) -> list[dict]:
    groups: list[dict] = []
    for m in allm:
        if m.color is None:
            continue
        for gi, g in enumerate(groups):
            if sum(abs(a - b) for a, b in zip(g["color"], m.color)) < 45:
                m.color_group = gi
                g["sides"][m.side] += 1
                break
        else:
            m.color_group = len(groups)
            groups.append({"color": m.color, "sides": Counter({m.side: 1})})
    return groups


def _read_header(region: np.ndarray, engine) -> str:
    if region.size == 0:
        return ""
    h, w, _ = region.shape
    bg = background_color(region)
    try:
        lines = engine.read(_prep(region, bg, 1), block=False)
    except Exception:  # noqa: BLE001 - the header is a nice-to-have
        return ""
    lines = [l for l in _join_rows(lines) if _good(l, 50) and l.y0 > h * 0.25]
    if not lines:
        return ""
    best = min(lines, key=lambda l: abs((l.x0 + l.x1) / 2 - w / 2) - (l.y1 - l.y0))
    return best.text
