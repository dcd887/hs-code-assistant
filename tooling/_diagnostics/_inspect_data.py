# -*- coding: utf-8 -*-
"""Read-only schema inspection of the two hs_codes_full.json candidates."""
import json, sys, io, hashlib, collections, os

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

OLD = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"
NEW = r"C:\Users\kjds\Desktop\关盾Agent_ModelScope_上传版_20261010\data\hs_codes_full.json"


def md5(path):
    h = hashlib.md5()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest().upper()


def load(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def report(tag, path):
    print("=" * 70)
    print(tag, path)
    print("size_bytes:", os.path.getsize(path), "md5:", md5(path))
    data = load(path)
    print("top_type:", type(data).__name__, "len:", len(data))
    if isinstance(data, dict):
        print("top_keys:", list(data.keys())[:20])
        return
    keysets = collections.Counter()
    for rec in data:
        keysets[tuple(sorted(rec.keys()))] += 1
    print("distinct_keysets:", len(keysets))
    for ks, n in keysets.most_common(10):
        print("  n=%d keys=%s" % (n, list(ks)))
    # field stats
    for field in ["import_tariff", "vat_rate", "consumption_tax", "supervision"]:
        c = collections.Counter()
        for rec in data:
            c[repr(rec.get(field, "<MISSING>"))] += 1
        print("  %s -> %d distinct; top10=%s" % (field, len(c), c.most_common(10)))
    # non-zero tariff count
    nz = sum(1 for r in data if isinstance(r.get("import_tariff"), (int, float)) and r.get("import_tariff"))
    print("  non_zero import_tariff:", nz, "/", len(data))
    # name cleanliness
    import re
    tail = re.compile(r"[ \u3000]+\d+(\.\d+)?[\u2460-\u2473\u2206]*$")
    dirty = [r for r in data if tail.search(str(r.get("name", "")))]
    print("  names ending with a trailing number:", len(dirty), "/", len(data))
    for r in dirty[:8]:
        print("     ", r.get("hs_code"), json.dumps(r.get("name"), ensure_ascii=True))
    # samples
    print("  first 2 records (ascii-escaped):")
    for r in data[:2]:
        print("     ", json.dumps(r, ensure_ascii=True)[:600])
    # specific golden samples
    idx = {r.get("hs_code"): r for r in data}
    for code in ["8517.1300", "8471.3090", "8703.2341", "6109.1000", "2402.2000", "2710.1210", "0101.2900"]:
        r = idx.get(code)
        print("  GOLD", code, "->", json.dumps(r, ensure_ascii=True) if r else "NOT FOUND")


report("OLD (project backend)", OLD)
report("NEW (guandun 20261010)", NEW)

# compare basis field samples
print("=" * 70)
o = {r["hs_code"]: r for r in load(OLD)}
n = {r["hs_code"]: r for r in load(NEW)}
print("codes only in OLD:", len(set(o) - set(n)), "only in NEW:", len(set(n) - set(o)))
diffs = collections.Counter()
for code in set(o) & set(n):
    ks = set(o[code].keys()) ^ set(n[code].keys())
    diffs[tuple(sorted(ks))] += 1
print("key-diff patterns across shared codes:", diffs.most_common(5))
print("OLD basis sample:", json.dumps(o.get("8517.1300", {}).get("basis"), ensure_ascii=True))
print("NEW basis sample:", json.dumps(n.get("8517.1300", {}).get("basis"), ensure_ascii=True))
print("NEW 0101.2900:", json.dumps(n.get("0101.2900"), ensure_ascii=True))
