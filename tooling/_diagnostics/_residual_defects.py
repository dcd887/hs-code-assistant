# -*- coding: utf-8 -*-
"""
Investigate the residual data defects that the query test surfaced:

1. Records whose `name` ends in "<number>" (or "<number><circled digit>") while
   `import_tariff` is 0 - i.e. the rate was parsed into the name but NOT into the
   numeric field.  Example: 1006.1089 "其他 65⑩" with import_tariff=0.0, where
   rice's MFN rate is 65%.
2. Records where the trailing number DOES equal import_tariff - harmless display
   noise, quantified separately.
3. How many records still read as a display name after cleaning.

Read-only.
"""
import io
import json
import re
import sys
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
D = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"
items = json.load(open(D, encoding="utf-8"))["items"]
print("records:", len(items))

NUM_TAIL = re.compile(r"[\s\u3000]+(\d+(?:\.\d+)?)([\u2460-\u2473\u2206]*)$")

equal, mismatch_zero, mismatch_other, no_tail = [], [], [], 0
for it in items:
    name = str(it.get("name") or "")
    m = NUM_TAIL.search(name)
    if not m:
        no_tail += 1
        continue
    tail = float(m.group(1))
    tariff = it.get("import_tariff")
    rec = {"hs_code": it["hs_code"], "name": name, "tail": tail,
           "tariff": tariff, "marker": m.group(2)}
    if tariff is not None and abs(float(tariff) - tail) < 1e-9:
        equal.append(rec)
    elif not tariff:
        mismatch_zero.append(rec)
    else:
        mismatch_other.append(rec)

print(f"name with no trailing number           : {no_tail}")
print(f"tail == import_tariff (display noise)  : {len(equal)}")
print(f"import_tariff == 0 but name has a rate : {len(mismatch_zero)}   <== REAL DEFECT")
print(f"tail != import_tariff (both non-zero)  : {len(mismatch_other)}")
print()
print("--- import_tariff==0 with a rate visible in the name (first 60) ---")
by_chapter = Counter()
for r in mismatch_zero:
    by_chapter[r["hs_code"][:2]] += 1
    print(f'  {r["hs_code"]}  name={json.dumps(r["name"], ensure_ascii=True)}  '
          f'marker={json.dumps(r["marker"], ensure_ascii=True)}')
print()
print("by chapter:", dict(sorted(by_chapter.items())))
print()
print("--- tail != tariff, both non-zero (first 30) ---")
for r in mismatch_other[:30]:
    print(f'  {r["hs_code"]}  name={json.dumps(r["name"], ensure_ascii=True)}  '
          f'tail={r["tail"]} tariff={r["tariff"]}')
print()
zero_total = sum(1 for i in items if not i.get("import_tariff"))
print(f"total zero-rate records: {zero_total}")
print(f"  of which name shows a non-zero rate: {len(mismatch_zero)}")
print(f"  of which name shows 0 or nothing   : {zero_total - len(mismatch_zero)}")
