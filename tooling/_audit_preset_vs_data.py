# -*- coding: utf-8 -*-
"""
Audit: PRESET_CODES tariffs vs the dataset tariff for the same HS code.

The preset table was filled only where its value was None; entries that carried a
hard-coded 0 stayed 0 even when the dataset has a real rate for that line.
This lists every disagreement so it can be judged rather than blindly overwritten.
"""
import io
import json
import re
import sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
D = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"

text = open(P, encoding="utf-8").read()
m = re.search(r"^PRESET_CODES = (\{.*?^\})", text, re.S | re.M)
ns = {}
exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
presets = ns["PRESET"]
items = {r["hs_code"]: r for r in json.load(open(D, encoding="utf-8"))["items"]}

disagree, missing = [], []
for key, entry in presets.items():
    code = entry.get("hs_code")
    rec = items.get(code)
    if rec is None:
        missing.append((key, code))
        continue
    a, b = entry.get("import_tariff"), rec.get("import_tariff")
    if a is None or b is None:
        continue
    if abs(float(a) - float(b)) > 1e-9:
        disagree.append((key, code, a, b, entry.get("name"), rec.get("name")))

print(f"preset entries: {len(presets)}")
print(f"preset hs_code not in dataset: {len(missing)} {missing[:10]}")
print(f"tariff disagreements: {len(disagree)}")
print()
print("| keyword | hs_code | preset rate | dataset rate | preset name | dataset name |")
print("|---|---|---|---|---|---|")
for key, code, a, b, n1, n2 in disagree:
    print(f"| {key} | {code} | {a} | {b} | {n1} | {n2} |")

preset_zero_ds_nonzero = [d for d in disagree if float(d[2]) == 0 and float(d[3]) > 0]
print()
print(f"preset=0 but dataset>0 (the harmful direction): {len(preset_zero_ds_nonzero)}")
for d in preset_zero_ds_nonzero:
    print("   ", json.dumps(d[0], ensure_ascii=True), d[1], "preset", d[2], "dataset", d[3],
          "|", json.dumps(d[4], ensure_ascii=True))
print()
ds_zero_preset_nonzero = [d for d in disagree if float(d[3]) == 0 and float(d[2]) > 0]
print(f"dataset=0 but preset>0: {len(ds_zero_preset_nonzero)}")
for d in ds_zero_preset_nonzero:
    print("   ", json.dumps(d[0], ensure_ascii=True), d[1], "preset", d[2], "dataset", d[3])
