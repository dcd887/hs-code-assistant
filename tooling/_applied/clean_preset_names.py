# -*- coding: utf-8 -*-
"""
Two follow-ups found by running the verification suite:

  1. PRESET_CODES display names still carry the old parser noise, e.g.
     '其他 15' / '唇用化妆品 5' / '电缆 20'.  Normalise every preset `name` with
     _clean()-style stripping of a TRAILING rate number only, leaving meaningful
     numbers inside the name untouched ('维生素AD3' has no space+number tail).
  2. Preset responses had no `match_score`, so the front-end could not show the
     same field for preset and search modes.  Presets get 100.0 (they are exact,
     curated matches by construction).

Idempotent; assertion-guarded; writes only after all checks pass.
"""
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
text = open(P, encoding="utf-8").read()
orig = text

PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)
TAIL = re.compile(r"[\s\u3000]+\d+(?:\.\d+)?[\u2460-\u2473\u2206]*$")

m = PRESET_RE.search(text)
assert m, "PRESET_CODES not found"
ns = {}
exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
presets = ns["PRESET"]

renamed, emptied = [], []
for key, entry in presets.items():
    old = entry.get("name") or ""
    new = TAIL.sub("", old).strip()
    if new != old:
        renamed.append((key, entry.get("hs_code"), old, new))
        if not new:
            emptied.append(key)
        entry["name"] = new
    if not entry.get("name"):
        emptied.append(key)

print(f"[names] normalised {len(renamed)} preset display names")
for key, code, old, new in renamed[:25]:
    print("   ", json.dumps(key, ensure_ascii=True), code, "|",
          json.dumps(old, ensure_ascii=True), "->", json.dumps(new, ensure_ascii=True))
print(f"[names] would become empty: {len(set(emptied))} {sorted(set(emptied))[:10]}")
assert not emptied, "refusing to blank a preset name"

if renamed:
    lines = []
    for key, entry in presets.items():
        inner = ", ".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in entry.items())
        lines.append(f'    "{key}": {{{inner}}},')
    text = PRESET_RE.sub(lambda _mm: "PRESET_CODES = {\n" + "\n".join(lines) + "\n}", text, count=1)

# ---- match_score on preset responses -------------------------------------
OLD_BLOCK = '''            "recommendations": [{
                "hs_code": preset["hs_code"],
                "name": preset["name"],
                "confidence": preset["confidence"],
                "reason": preset["reason"],
                "basis": preset["basis"],'''
NEW_BLOCK = '''            "recommendations": [{
                "hs_code": preset["hs_code"],
                "name": preset["name"],
                "confidence": preset["confidence"],
                # 预置表条目是人工核对过的精确命中，检索分按满分标注，
                # 字段与 search 模式保持一致，前端无需两套逻辑。
                "match_score": 100.0,
                "reason": preset["reason"],
                "basis": preset["basis"],'''
n = text.count(OLD_BLOCK)
if n == 1:
    text = text.replace(OLD_BLOCK, NEW_BLOCK, 1)
    print("[match_score] added to preset response")
elif text.count(NEW_BLOCK) == 1:
    print("[match_score] already present")
else:
    raise AssertionError(f"preset response block: OLD={n} NEW={text.count(NEW_BLOCK)}")

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.presetnames-{stamp}"
shutil.copy2(P, bk)
with open(P, "w", encoding="utf-8") as f:
    f.write(text)
print("backup:", bk)
print(f"chars {len(orig)} -> {len(text)}")
