# -*- coding: utf-8 -*-
"""
One-time (and safely re-runnable) migration for the HS tariff dataset.

WHAT IT DOES
------------
1. Replaces ``backend/data/hs_codes_full.json`` with the verified dataset from the
   Guandun project, mapping the fields onto the schema this backend expects.
   A timestamped copy of any file it overwrites is kept next to the original
   (``*.orig-<stamp>``) - nothing is deleted.
2. Patches the ``PRESET_CODES`` literal inside ``backend/main.py``: every entry
   whose ``import_tariff`` / ``vat_rate`` / ``consumption_tax`` is ``None`` is
   filled in from the new dataset by HS code. Entries whose code is absent from
   the dataset keep their ``None`` and are reported, never guessed.

FIELD MAPPING (old backend schema -> source schema)
---------------------------------------------------
Both files are 8,972-entry JSON arrays with the same keys.  The source adds
``provisional_tariff`` (496 records) and ``keywords`` (6 records).  The backend
never reads either, but ``provisional_tariff`` is genuine 2026 tariff
information, so it is carried over rather than dropped.  ``keywords`` is kept
where present and left absent elsewhere, matching the old file's shape.

NOTES
-----
* ASCII only - the local PowerShell console transcodes non-ASCII argv.
* Never writes Chinese literals: all text comes from the JSON payloads.
* Run with ``--dry-run`` to see the plan without touching anything.

USAGE
-----
    python tooling/migrate_hs_data.py --dry-run
    python tooling/migrate_hs_data.py
"""
from __future__ import annotations

import argparse
import hashlib
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

HERE = os.path.dirname(os.path.abspath(__file__))
PROJECT = os.path.dirname(HERE)

DEFAULT_SOURCE = r"C:\Users\kjds\Desktop\guandun-data\hs_codes_full.json"
FALLBACK_SOURCE = os.path.join(
    os.path.expanduser("~"),
    "Desktop",
    "\u5173\u76feAgent_ModelScope_\u4e0a\u4f20\u7248_20261010",
    "data",
    "hs_codes_full.json",
)
TARGETS = [
    os.path.join(PROJECT, "backend", "data", "hs_codes_full.json"),
]
MAIN_PY = os.path.join(PROJECT, "backend", "main.py")

# Fields the backend actually reads (see main.py: fuzzy_search / get_hs).
BACKEND_FIELDS = [
    "hs_code",
    "name",
    "import_tariff",
    "vat_rate",
    "consumption_tax",
    "supervision",
    "category",
    "description",
    "basis",
]
# Genuine extra tariff information worth carrying; unused by code today.
EXTRA_FIELDS = ["provisional_tariff", "keywords"]

META = {
    "dataset": "2026 Import and Export Tariff of the PRC (hs_codes_full)",
    "version": "2026.1",
    "effective_date": "2026-01-01",
    "updated_at": "",  # filled at run time
    "record_count": 0,
    "non_zero_import_tariff": 0,
    "source_publication": "Customs Tariff Commission / Ministry of Finance, PRC",
    "source_note": (
        "Compiled from the publicly published 2026 Import and Export Tariff. "
        "Not an official Customs product."
    ),
    "generated_by": "tooling/migrate_hs_data.py",
    "source_file_md5": "",
}


def md5(path: str) -> str:
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def resolve_source(explicit: str | None) -> str:
    for cand in [explicit, DEFAULT_SOURCE, FALLBACK_SOURCE]:
        if cand and os.path.exists(cand):
            return cand
    raise SystemExit("source dataset not found; pass --source")


def stamp() -> str:
    return datetime.now().strftime("%Y%m%d-%H%M%S")


def backup(path: str, tag: str) -> str:
    """Copy path -> path.orig-<tag> and return the copy's path."""
    dst = f"{path}.orig-{tag}"
    shutil.copy2(path, dst)
    return dst


def map_records(records: list) -> tuple[list, dict]:
    out, stats = [], {"kept_extra": 0, "missing_backend_field": 0}
    for rec in records:
        new = {}
        for f in BACKEND_FIELDS:
            if f not in rec:
                stats["missing_backend_field"] += 1
            new[f] = rec.get(f)
        for f in EXTRA_FIELDS:
            if f in rec:
                new[f] = rec[f]
                stats["kept_extra"] += 1
        out.append(new)
    return out, stats


# Only the tariff numbers are pulled from the dataset into PRESET_CODES; the
# hand-written product names, reasons and basis texts are deliberately left
# untouched (they are better than the raw tariff wording and were reviewed).
PRESET_PATCH_FIELDS = ("import_tariff", "vat_rate", "consumption_tax")

PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)


def load_presets(src_text: str) -> dict:
    m = PRESET_RE.search(src_text)
    if not m:
        raise SystemExit("PRESET_CODES literal not found in main.py")
    ns: dict = {}
    exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
    return ns["PRESET"]


def patch_presets(src_text: str, presets: dict, by_code: dict) -> tuple[str, dict]:
    """Rewrite each None tariff field of each PRESET_CODES entry from by_code."""
    report = {"filled": [], "kept_none": [], "no_code": []}
    for key, entry in presets.items():
        code = entry.get("hs_code")
        rec = by_code.get(code)
        for field in ("import_tariff", "vat_rate", "consumption_tax"):
            if entry.get(field) is not None:
                continue
            if rec is None:
                if key not in report["no_code"]:
                    report["no_code"].append(key)
                report["kept_none"].append({"key": key, "hs_code": code, "field": field})
                continue
            value = rec.get(field)
            if value is None:
                report["kept_none"].append({"key": key, "hs_code": code, "field": field})
                continue
            report["filled"].append(
                {"key": key, "hs_code": code, "field": field,
                 "old": None, "new": value}
            )
            entry[field] = value

    # Rebuild the literal with the exact original indentation (4 spaces, one per line).
    lines = []
    for key, entry in presets.items():
        inner = ", ".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in entry.items())
        lines.append(f'    "{key}": {{{inner}}},')
    new_block = "PRESET_CODES = {\n" + "\n".join(lines) + "\n}"
    new_text = PRESET_RE.sub(lambda _m: new_block, src_text, count=1)
    return new_text, report


def preset_keys(src_text: str) -> list:
    """Ordered key list of the PRESET_CODES literal, for a structural diff."""
    return list(load_presets(src_text).keys())


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--source", default=None)
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--skip-presets", action="store_true")
    args = ap.parse_args()

    src = resolve_source(args.source)
    tag = stamp()
    print("=" * 72)
    print("source :", src)
    print("md5    :", md5(src))
    print("stamp  :", tag)
    print("dry-run:", args.dry_run)
    print("=" * 72)

    with open(src, encoding="utf-8") as f:
        records = json.load(f)
    mapped, stats = map_records(records)
    nonzero = sum(1 for r in mapped if r.get("import_tariff"))
    META["record_count"] = len(mapped)
    META["non_zero_import_tariff"] = nonzero
    META["updated_at"] = datetime.now().strftime("%Y-%m-%d")
    META["source_file_md5"] = md5(src)
    print(f"records={len(mapped)} non_zero_import_tariff={nonzero} stats={stats}")

    payload = {"meta": META, "items": mapped}

    for target in TARGETS:
        if not os.path.exists(target):
            print("[skip] missing target", target)
            continue
        print(f"[data] {target}")
        print(f"       before: {os.path.getsize(target)} bytes md5={md5(target)}")
        if args.dry_run:
            print("       (dry-run: not written)")
            continue
        bk = backup(target, tag)
        print("       backup:", bk)
        with open(target, "w", encoding="utf-8") as f:
            json.dump(payload, f, ensure_ascii=False, indent=1)
        print(f"       after : {os.path.getsize(target)} bytes md5={md5(target)}")

    if args.skip_presets:
        return

    print("-" * 72)
    with open(MAIN_PY, encoding="utf-8") as f:
        src_text = f.read()
    presets = load_presets(src_text)
    by_code = {r["hs_code"]: r for r in mapped}
    none_before = sum(1 for v in presets.values() if v.get("import_tariff") is None)
    new_text, report = patch_presets(src_text, presets, by_code)
    none_after = sum(
        1 for v in load_presets(new_text).values() if v.get("import_tariff") is None
    )
    print(f"[preset] entries={len(presets)} import_tariff None: {none_before} -> {none_after}")
    print(f"[preset] filled={len(report['filled'])} kept_none={len(report['kept_none'])}"
          f" codes_not_in_dataset={len(report['no_code'])}")
    for item in report["kept_none"][:20]:
        print("         STILL NONE:", item)
    extra = sorted(set(report["no_code"]) - {k for k in report["no_code"]})[:50]
    for key in extra:
        print("         code absent from dataset:", repr(key)[:40],
              presets[key].get("hs_code"))
    if args.dry_run:
        print("[preset] (dry-run: main.py not written)")
        return
    bk = backup(MAIN_PY, tag)
    print("[preset] backup:", bk)
    with open(MAIN_PY, "w", encoding="utf-8") as f:
        f.write(new_text)
    print("[preset] main.py rewritten;", len(new_text), "chars")


if __name__ == "__main__":
    main()
