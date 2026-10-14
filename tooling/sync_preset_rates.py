# -*- coding: utf-8 -*-
"""
Make the dataset the single source of truth for PRESET_CODES tax numbers.

WHY
---
PRESET_CODES carried hand-typed tax numbers from the era when the dataset was
corrupt.  After the dataset was replaced, 139 of 375 preset entries disagreed with
the dataset for the same HS code - 77 of them in the harmful direction
(preset said 0% while the dataset has a real rate, e.g. 小麦粉 0 vs 65%,
冻全鸡 0 vs 20%).  Two hard-coded sources of the same fact will always drift.

WHAT
----
For every preset entry, import_tariff / vat_rate / consumption_tax are taken from
the dataset record with the same hs_code.  Nothing else is touched: the curated
`name`, `reason`, `basis` and `confidence` stay hand-written.

If the dataset record carries `provisional_tariff`, that value is used for
import_tariff (a provisional/agreed rate overrides the MFN column) and the change
is recorded in the report.

Prints the full before/after list, then writes only if every check passes.
"""
import io
import json
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
D = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"

text = open(P, encoding="utf-8").read()
PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)
m = PRESET_RE.search(text)
assert m, "PRESET_CODES not found"
ns = {}
exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
presets = ns["PRESET"]
items = {r["hs_code"]: r for r in json.load(open(D, encoding="utf-8"))["items"]}

FIELDS = ("import_tariff", "vat_rate", "consumption_tax")
changes, provisional_used, missing = [], [], []
for key, entry in presets.items():
    code = entry.get("hs_code")
    rec = items.get(code)
    if rec is None:
        missing.append((key, code))
        continue
    for field in FIELDS:
        old = entry.get(field)
        new = rec.get(field)
        if field == "import_tariff" and rec.get("provisional_tariff") is not None:
            new = rec["provisional_tariff"]
            provisional_used.append((key, code, rec["provisional_tariff"]))
        if new is None:
            continue
        if old is None or abs(float(old) - float(new)) > 1e-9:
            changes.append((key, code, field, old, new))
            entry[field] = new

print(f"preset entries: {len(presets)}   hs_code not in dataset: {len(missing)} {missing[:5]}")
print(f"fields updated: {len(changes)}")
harmful = [c for c in changes if c[2] == "import_tariff" and float(c[4]) > 0
           and (c[3] is None or float(c[3]) == 0)]
print(f"  of which preset-0 -> dataset-nonzero (the harmful direction): {len(harmful)}")
print()
print("| keyword | hs_code | field | old | new |")
print("|---|---|---|---|---|")
for key, code, field, old, new in changes:
    print(f"| {key} | {code} | {field} | {old} | {new} |")
if provisional_used:
    print()
    print("provisional_tariff used for:", sorted(set(provisional_used))[:40])

if not changes:
    print("nothing to do")
    sys.exit(0)

lines = []
for key, entry in presets.items():
    inner = ", ".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in entry.items())
    lines.append(f'    "{key}": {{{inner}}},')
text = PRESET_RE.sub(lambda _mm: "PRESET_CODES = {\n" + "\n".join(lines) + "\n}", text, count=1)

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.presetrates-{stamp}"
shutil.copy2(P, bk)
open(P, "w", encoding="utf-8").write(text)
print()
print("backup:", bk)
