# -*- coding: utf-8 -*-
"""
Recover the last 45 tariff values that the source dataset lost.

FINDING (measured, see tooling/_residual_defects.py)
---------------------------------------------------
In the verified 2026 dataset, 45 records carry the tariff rate inside the `name`
text but have `import_tariff == 0.0`, e.g.
    1006.1089  name="其他 65⑩"   import_tariff=0.0    (rice, MFN 65%)
    1101.0000  name="小麦或混合麦的细粉 65①"  =0.0     (wheat flour, 65%)
    5201.0000  name="未梳的棉花 40①"          =0.0     (raw cotton, 40%)
The trailing number always equals the rate that line is known to carry
(65% cereals, 40% maize flour, 50% sugar, 50% urea, 20% natural rubber,
38% wool, 40% cotton), and the circled digit marks the footnote for the
in-quota / state-trading provision.  Chapters affected:
    10 cereals(14) 11 milling(8) 17 sugar(7) 31 fertiliser(2)
    40 rubber(3)    51 wool(9)    52 cotton(2)

WHAT IT DOES
------------
* Writes that number into `import_tariff` (and mirrors it into
  `description` with a clear RECOVERED marker so nothing is silently invented).
* Strips the now-duplicated number from the display `name`.
* Records every change in the dataset `meta.recovered_fields` list, so the
  repair stays visible and reversible.

These 45 values are the ONLY figures in the dataset that are not a direct copy of
the source field - they are reconstruction, and they are flagged as such.

Idempotent: re-running finds 0 recoverable records and writes nothing.
"""
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

DATA = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"
raw = json.load(open(DATA, encoding="utf-8"))
assert isinstance(raw, dict) and "items" in raw, "expected {meta, items} dataset"
items = raw["items"]
meta = raw["meta"]

NUM_TAIL = re.compile(r"[\s\u3000]+(\d+(?:\.\d+)?)([\u2460-\u2473\u2206]*)$")

changes = []
for it in items:
    if it.get("import_tariff"):
        continue
    name = str(it.get("name") or "")
    m = NUM_TAIL.search(name)
    if not m:
        continue
    rate = float(m.group(1))
    marker = m.group(2)
    clean_name = name[: m.start()].strip()
    if not clean_name:
        continue
    it["name"] = clean_name
    it["import_tariff"] = rate
    # audit trail: keep the original dirty text so the recovery is reviewable
    original_desc = str(it.get("description") or "")
    it["description"] = f"{original_desc} | RECOVERED_RATE_FROM_NAME={m.group(1)}{marker}"
    changes.append({
        "hs_code": it["hs_code"], "recovered_import_tariff": rate,
        "name_before": name, "name_after": clean_name,
        "description_original": original_desc, "marker": marker,
    })

print(f"records recovered: {len(changes)}")
for c in changes[:10]:
    print("   ", c["hs_code"], json.dumps(c["name_before"], ensure_ascii=True), "->",
          json.dumps(c["name_after"], ensure_ascii=True), "rate =", c["recovered_import_tariff"])

if not changes:
    print("nothing to do (already recovered)")
    sys.exit(0)

meta["recovered_fields"] = changes
meta["recovered_fields_note"] = (
    "import_tariff values reconstructed from the tariff number embedded in the "
    "source `name` text; the numeric field was 0 for these lines. Review before "
    "relying on them."
)
meta["non_zero_import_tariff"] = sum(1 for i in items if i.get("import_tariff"))
meta["updated_at"] = datetime.now().strftime("%Y-%m-%d")

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{DATA}.prerecover-{stamp}"
shutil.copy2(DATA, bk)
with open(DATA, "w", encoding="utf-8") as f:
    json.dump(raw, f, ensure_ascii=False, indent=1)
print("backup:", bk)
print("non_zero_import_tariff now:", meta["non_zero_import_tariff"])
