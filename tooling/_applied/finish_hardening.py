# -*- coding: utf-8 -*-
"""
Finish the backend hardening:
  1. /api/classify must receive the FastAPI Request to rate-limit correctly.
  2. Re-apply the PRESET_CODES tariff fill (it was lost when main.py was restored
     from the pre-patch backup during recovery).

Idempotent and assertion-guarded.
"""
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

BACKEND = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend"
P = os.path.join(BACKEND, "main.py")
DATA = os.path.join(BACKEND, "data", "hs_codes_full.json")
text = open(P, encoding="utf-8").read()
orig = text
applied, skipped = [], []

# ---------------------------------------------------------- 1. Request arg
OLD = '''@app.post("/api/classify")
def classify(request: ClassifyRequest):
    """商品归类接口：输入商品描述，返回HS Code候选（纯税则数据库检索）"""
    _rate_limit(request)
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")
'''
NEW = '''@app.post("/api/classify")
def classify(payload: ClassifyRequest, request: Request):
    """商品归类接口：输入商品描述，返回HS Code候选（纯税则数据库检索）"""
    _rate_limit(request)
    if not payload.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")
'''
# the rest of the body still says request.description -> rename those uses too
n = text.count(OLD)
if n == 1:
    text = text.replace(OLD, NEW, 1)
    applied.append("classify-request-arg")
elif text.count(NEW) == 1:
    skipped.append("classify-request-arg")
else:
    raise AssertionError(f"classify signature: OLD={n} NEW={text.count(NEW)}")

# within the classify function body, request.description -> payload.description
start = text.find(NEW)
end = text.find('@app.post("/api/classify/ai")')
assert start != -1 and end > start
body = text[start:end]
body_new = body.replace("request.description", "payload.description")
if body_new != body:
    text = text[:start] + body_new + text[end:]
    applied.append("classify-body-rename")

# ---------------------------------------- 2. re-apply PRESET_CODES fill-in
with open(DATA, encoding="utf-8") as f:
    raw = json.load(f)
items = raw["items"] if isinstance(raw, dict) else raw
by_code = {r["hs_code"]: r for r in items}

PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)
m = PRESET_RE.search(text)
assert m, "PRESET_CODES not found"
ns = {}
exec("PRESET = " + m.group(1), {"__builtins__": {}}, ns)
presets = ns["PRESET"]

none_before = sum(1 for v in presets.values() if v.get("import_tariff") is None)
filled, kept, absent = [], [], []
for key, entry in presets.items():
    code = entry.get("hs_code")
    rec = by_code.get(code)
    for field in ("import_tariff", "vat_rate", "consumption_tax"):
        if entry.get(field) is not None:
            continue
        if rec is None or rec.get(field) is None:
            kept.append((key, code, field))
            if rec is None and key not in absent:
                absent.append(key)
            continue
        filled.append((key, code, field, rec[field]))
        entry[field] = rec[field]

print(f"[preset] None before={none_before} filled={len(filled)} kept_none={len(kept)}"
      f" codes_absent_from_dataset={len(absent)}")

if filled:
    lines = []
    for key, entry in presets.items():
        inner = ", ".join(f'"{k}": {json.dumps(v, ensure_ascii=False)}' for k, v in entry.items())
        lines.append(f'    "{key}": {{{inner}}},')
    new_block = "PRESET_CODES = {\n" + "\n".join(lines) + "\n}"
    text = PRESET_RE.sub(lambda _mm: new_block, text, count=1)
    applied.append(f"preset-fill({len(filled)})")

none_after = sum(1 for v in presets.values() if v.get("import_tariff") is None)
print(f"[preset] None after={none_after}")
for k, code, field in kept[:20]:
    print("   STILL NONE:", json.dumps(k, ensure_ascii=True), code, field)

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.harden-{stamp}"
shutil.copy2(P, bk)
with open(P, "w", encoding="utf-8") as f:
    f.write(text)
print("applied:", applied)
print("skipped:", skipped)
print("backup:", bk)
print(f"chars {len(orig)} -> {len(text)}")
