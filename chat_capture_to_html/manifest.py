"""The evidence manifest: a machine-readable record of what one report was made
from, written next to the report (never into a capture folder).

The manifest lists the tool and its options, the software it ran with, the OCR setup, every screenshot
with its computed and recorded SHA-256, where the recorded value came from,
the SHA-256 of each hash file (.txt, .case.json), the check result and whether
the screenshot was used or skipped (and why), hash files without a screenshot,
the coverage counts and the capture-run check. The report names the manifest and its SHA-256.

The format is versioned by ``schema_version``; fields are only ever added
within a major version. See the README, "The evidence manifest".
"""

from __future__ import annotations

import hashlib
import json
from datetime import datetime, timezone
from pathlib import Path

from . import __version__
from .capture_run import check_run, run_warning
from .software import manifest_entry

SCHEMA_VERSION = "1.3"   # 1.1: "software"; 1.2: "exports"; 1.3: "capture_run"


def manifest_path(report: Path) -> Path:
    """``report.html`` -> ``report.manifest.json``, in the same folder."""
    return report.with_name(report.stem + ".manifest.json")


def _sha256(path: Path | None) -> str | None:
    """SHA-256 of a hash file's bytes as they are on disk now, or None."""
    if path is None:
        return None
    try:
        return hashlib.sha256(path.read_bytes()).hexdigest()
    except OSError:
        return None


def build_manifest(res, options: list[str], report: Path, exports=()) -> dict:
    """The manifest for the report ``report`` made from ``res`` with the
    command-line ``options``."""
    from .report import coverage_counts  # the same counts as the report's Coverage section

    cap = res.capture
    shots = []
    for i, (s, info) in enumerate(zip(cap.shots, res.shots), 1):
        hash_files = [{"kind": kind, "file": p.name, "sha256": _sha256(p)}
                      for kind, p in ((".case.json", s.case_path), (".txt", s.txt_path)) if p is not None]
        try:
            size = s.path.stat().st_size
        except OSError:
            size = None
        shots.append({
            "number": i,
            "file": s.path.name,
            "size_bytes": size,
            "computed_sha256": s.sha256,
            "recorded_sha256": s.recorded_sha256,
            "hash_files": hash_files,
            "check": s.status,
            "note": s.note or None,
            "captured_utc": s.captured_utc.isoformat() if s.captured_utc else None,
            "device_id": s.device.id if s.device else None,
            "used": bool(info.used),
            "skip_reason": None if info.used else (info.skip_reason or "not used"),
            "accessibility_caption": bool(getattr(s, "caption", None)),
        })
    run = check_run(res)
    orphans = [{"file": p.name, "sha256": _sha256(p)} for p in cap.orphan_hash_files]
    return {
        "schema_version": SCHEMA_VERSION,
        "tool": {"name": "chat-capture-to-html", "version": __version__},
        "software": manifest_entry(res.ocr_engine),
        "generated_utc": datetime.now(timezone.utc).isoformat(timespec="seconds"),
        "options": list(options),
        "report": report.name,
        "capture": {
            "folder": str(cap.folder.resolve()),
            "app": cap.app,
            "chat": cap.chat,
            "devices": {k: {"model": d.model, "serial": d.serial, "os": " ".join(x for x in (d.os_name, d.os_version) if x)
                            or None} for k, d in cap.devices.items()},
        },
        "ocr": {
            "engine": res.ocr_engine,
            "text_read": bool(res.text_read),
            "setup": [{"item": k, "value": v} for k, v in getattr(res, "ocr_setup", [])],
        },
        "exports": [{"file": p.name, "sha256": sha} for p, sha in exports],
        "screenshots": shots,
        "hash_files_without_screenshot": orphans,
        "coverage": coverage_counts(res),
        "capture_run": run.to_dict(),
        "warnings": list(res.warnings) + ([run_warning(run)] if run_warning(run) else []),
    }


def write_manifest(res, options: list[str], report: Path, exports=()) -> tuple[Path, str]:
    """Write the manifest next to ``report``; return its path and SHA-256."""
    path = manifest_path(report)
    data = json.dumps(build_manifest(res, options, report, exports), ensure_ascii=False, indent=1).encode("utf-8")
    path.write_bytes(data)
    return path, hashlib.sha256(data).hexdigest()
