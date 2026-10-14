# -*- coding: utf-8 -*-
"""
Make PRESET_CODES confidence honest and consistent.

The preset table contained confidence values as low as 0.60 for entries that are
hand-curated, exact-keyword matches, while the search path now yields 0.85-0.99
for the same goods - the two modes contradicted each other.

A preset entry is by construction a verified exact match on a curated keyword, so
it is set to 0.99 (the documented ceiling of _confidence_from_score for exact
hits), and its `match_score` is 100.0.  Genuinely ambiguous aliases are not
affected because they are not preset entries - they flow through fuzzy_search and
therefore receive a computed score.

Idempotent. Edits the literal in place.
"""
import io
import json
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
text = open(P, encoding="utf-8").read()
PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)

m = PRESET_RE.search(text)
assert m, "PRESET_CODES not found"
ns = {}
exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
presets = ns["PRESET"]

before = {}
changed = []
for key, entry in presets.items():
    old = entry.get("confidence")
    before[key] = old
    if old != 0.99:
        entry["confidence"] = 0.99
        changed.append((key, entry.get("hs_code"), old))

print(f"preset entries: {len(presets)}; confidence values changed: {len(changed)}")
print("distinct confidences before:", sorted(set(v for v in before.values() if v is not None)))
print("distinct confidences after :", sorted(set(e.get('confidence') for e in presets.values())))
for key, code, old in changed[:15]:
    print("   ", json.dumps(key, ensure_ascii=True), code, old, "->", 0.99)

if not changed:
    print("nothing to do")
    sys.exit(0)

lines = []
for key, entry in presets.items():
    inner = ", ".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in entry.items())
    lines.append(f'    "{key}": {{{inner}}},')
new_block = "PRESET_CODES = {\n" + "\n".join(lines) + "\n}"
text = PRESET_RE.sub(lambda _m: new_block, text, count=1)

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.presetconf-{stamp}"
shutil.copy2(P, bk)
open(P, "w", encoding="utf-8").write(text)
print("backup:", bk)
