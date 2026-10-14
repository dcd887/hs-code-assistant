# -*- coding: utf-8 -*-
"""Read-only: what is inside the deployment artifacts, and how do the copies differ?"""
import hashlib
import io
import json
import os
import sys
import zipfile

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")


def md5f(p):
    h = hashlib.md5()
    with open(p, "rb") as f:
        for c in iter(lambda: f.read(1 << 20), b""):
            h.update(c)
    return h.hexdigest().upper()


P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant"
DESK = r"C:\Users\kjds\Desktop"

print("=" * 78)
print("A. hs-code-api-deploy.zip contents")
z = os.path.join(P, "hs-code-api-deploy.zip")
print("zip:", z, os.path.getsize(z), "bytes")
with zipfile.ZipFile(z) as zf:
    for info in zf.infolist():
        print(f"   {info.file_size:>10}  {info.date_time}  {info.filename}")
    names = zf.namelist()
    cand = [n for n in names if n.endswith("main.py")]
    for n in cand:
        data = zf.read(n)
        print(f"   -- {n}: {len(data)} bytes")
        for probe in (b"classify/ai", b"langchain", b"allow_origins", b"FREE_MODELS"):
            print(f"        contains {probe!r}: {probe in data}")
    for n in [x for x in names if x.endswith("hs_codes_full.json")]:
        data = zf.read(n)
        print(f"   -- {n}: {len(data)} bytes  md5={hashlib.md5(data).hexdigest().upper()}")
        try:
            obj = json.loads(data.decode("utf-8"))
            if isinstance(obj, list):
                nz = sum(1 for r in obj if r.get("import_tariff"))
                print(f"        list of {len(obj)}; non-zero import_tariff={nz}")
                print("        first:", json.dumps(obj[0], ensure_ascii=True)[:200])
            else:
                print("        dict keys:", list(obj)[:5])
        except Exception as e:
            print("        parse error:", e)

print()
print("=" * 78)
print("B. every hs_codes_full.json on disk")
CANDIDATES = [
    os.path.join(P, "backend", "data", "hs_codes_full.json"),
    os.path.join(P, "data", "hs_codes_full.json"),
    os.path.join(DESK, "关盾Agent_ModelScope_上传版_20261010", "data", "hs_codes_full.json"),
    os.path.join(DESK, "关盾Agent_ModelScope_上传版_20260929", "data", "hs_codes_full.json"),
    os.path.join(DESK, "关盾Agent_ModelScope_修复版_20260920", "data", "hs_codes_full.json"),
]
for c in CANDIDATES:
    if not os.path.exists(c):
        print("  MISSING", c)
        continue
    with open(c, encoding="utf-8") as f:
        obj = json.load(f)
    items = obj["items"] if isinstance(obj, dict) else obj
    nz = sum(1 for r in items if r.get("import_tariff"))
    print(f"  {os.path.getsize(c):>9} B  md5={md5f(c)}  records={len(items):>5}  "
          f"non_zero={nz:>5}  shape={'{meta,items}' if isinstance(obj, dict) else 'list'}")
    print(f"       {c}")

print()
print("=" * 78)
print("C. every main.py on disk (excluding backups)")
for root in [os.path.join(P, "backend"), P]:
    for f in sorted(os.listdir(root)):
        if not f.startswith("main.py"):
            continue
        full = os.path.join(root, f)
        if not os.path.isfile(full):
            continue
        src = open(full, "rb").read()
        print(f"  {len(src):>7} B  {f:45s} ai_route={b'classify/ai' in src}  "
              f"langchain={b'langchain' in src}  wildcard_cors={b'allow_origins=[\"*\"]' in src}")
