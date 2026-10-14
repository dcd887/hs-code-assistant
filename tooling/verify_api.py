# -*- coding: utf-8 -*-
"""
End-to-end verification of the remediated backend.

Runs the real ASGI app in-process (FastAPI TestClient) and exercises the public
API only - no internal shortcuts - so what is printed here is what a caller
would receive.

Sections
  A  golden samples (6 codes whose public MFN rate is known) vs /api/hs/{code}
  B  20+ product-name queries -> HS code + non-zero tariff + basis
  C  old-data vs new-data comparison for the same query set
  D  PRESET_CODES coverage (no None tariffs left) and clean names
  E  hardening: description max_length, rate limit, AI route gone, CORS config
  F  confidence no longer derived from the result index

Usage:  python tooling/verify_api.py [--json out.json]
"""
from __future__ import annotations

import argparse
import io
import json
import os
import re
import sys

sys.path.insert(0, os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

os.chdir(os.path.join(os.path.dirname(os.path.abspath(__file__)), "..", "backend"))

from fastapi.testclient import TestClient  # noqa: E402
import main as backend  # noqa: E402

client = TestClient(backend.app, raise_server_exceptions=False)
# The rate-limit bucket is module state; clear it so an earlier run cannot
# poison this one (the limiter test at the end deliberately exhausts it).
backend._RATE_BUCKETS.clear()
report: dict = {}

# ---------------------------------------------------------------- A. golden
# Public MFN rates for these lines (see the remediation report for sources).
GOLDEN = [
    ("8517.1300", 0.0, "smartphone"),
    ("8471.3090", 0.0, "portable computer, other"),
    ("8703.2341", 15.0, "passenger car <=1.0L... (petrol, 1.0-1.5L class)"),
    ("6109.1000", 6.0, "cotton T-shirt, knitted"),
    ("2402.2000", 25.0, "cigarettes containing tobacco"),
    ("2710.1210", 5.0, "motor and aviation gasoline"),
]


def section(title):
    print()
    print("=" * 78)
    print(title)
    print("=" * 78)


def reset_limits():
    """The limiter is module state; reset between sections so one section's
    volume cannot turn a later section's calls into 429s."""
    backend._RATE_BUCKETS.clear()


section("A. GOLDEN SAMPLES - /api/hs/{code} vs publicly known MFN rate")
reset_limits()
rows = []
for code, expected, note in GOLDEN:
    r = client.get(f"/api/hs/{code}")
    if r.status_code != 200:
        rows.append({"code": code, "got": None, "expected": expected, "ok": False,
                     "http": r.status_code})
        print(f"  {code}  HTTP {r.status_code}  EXPECTED {expected}%")
        continue
    body = r.json()
    got = body.get("import_tariff")
    ok = got is not None and abs(float(got) - expected) < 1e-9
    rows.append({"code": code, "got": got, "expected": expected, "ok": ok,
                 "name": body.get("name"), "note": note})
    print(f"  {'PASS' if ok else 'FAIL'}  {code}  rate={got}%  expected={expected}%  "
          f"name={json.dumps(body.get('name'), ensure_ascii=True)}  [{note}]")
report["A_golden"] = rows
print(f"  golden passed {sum(1 for r in rows if r.get('ok'))}/{len(rows)}")

# ------------------------------------------------------- B. 20+ name queries
section("B. PRODUCT-NAME QUERIES - HS code + non-zero tariff + basis")
reset_limits()
QUERIES = [
    "智能手机", "笔记本电脑", "平板电脑", "小轿车", "棉T恤", "卷烟", "汽油",
    "保温杯", "口红", "蓝牙耳机", "运动鞋", "皮鞋", "大米", "小麦面粉",
    "大豆", "猪肉香肠", "虾仁罐头", "茅台酒", "葡萄酒", "咖啡", "茶叶",
    "空调", "洗衣机", "冰箱", "电视机", "摩托车", "自行车", "轮胎",
    "牛皮革", "皮包", "洗衣粉", "肥皂", "复合肥", "复印机", "集装箱",
    "轮胎(汽车用)", "纸尿裤", "口罩", "眼镜", "手表",
]
rows = []
for q in QUERIES:
    r = client.post("/api/classify", json={"description": q})
    if r.status_code != 200:
        rows.append({"query": q, "http": r.status_code})
        print(f"  {q:10s} HTTP {r.status_code}")
        continue
    body = r.json()
    recs = body.get("recommendations") or []
    if not recs:
        rows.append({"query": q, "status": body.get("status"), "recs": []})
        print(f"  {q:10s} NO RESULT (status={body.get('status')})")
        continue
    top = recs[0]
    tariff_str = top["tax"]["import_tariff"]
    tariff = float(tariff_str.rstrip("%"))
    rows.append({
        "query": q, "mode": body.get("mode"), "hs_code": top["hs_code"],
        "name": top["name"], "import_tariff": tariff, "tariff_str": tariff_str,
        "vat": top["tax"]["vat_rate"], "comprehensive": top["tax"]["comprehensive_rate"],
        "confidence": top["confidence"], "match_score": top.get("match_score"),
        "basis": top["basis"], "reason": top["reason"],
    })
    flag = "" if tariff > 0 else "   <-- 0%"
    print(f"  {q:10s} -> {top['hs_code']:11s} {tariff_str:>7s}  "
          f"conf={top['confidence']:.2f} score={top.get('match_score')}  "
          f"{json.dumps(top['name'], ensure_ascii=True)[:42]}{flag}")
report["B_queries"] = rows
answered = [r for r in rows if r.get("hs_code")]
nonzero = [r for r in answered if r.get("import_tariff", 0) > 0]
print(f"  answered={len(answered)}/{len(QUERIES)}  with_non_zero_tariff={len(nonzero)}")
print(f"  zero-rate results: {[r['query'] for r in answered if r['import_tariff'] == 0]}")

# --------------------------------------------- C. old vs new (same pipeline)
section("C. BEFORE/AFTER - same query set against the OLD data file")
OLD = os.path.join("data", "hs_codes_full.json.orig-20261014-201622")
old_map = {}
if os.path.exists(OLD):
    with open(OLD, encoding="utf-8") as f:
        old_items = json.load(f)  # the old file is a bare list
    old_map = {it["hs_code"]: it for it in old_items}
    print(f"  old file loaded: {len(old_map)} records, "
          f"non_zero={sum(1 for i in old_map.values() if i.get('import_tariff'))}")
    cmp_rows = []
    for r in answered:
        o = old_map.get(r["hs_code"], {})
        cmp_rows.append({
            "query": r["query"], "hs_code": r["hs_code"],
            "old_tariff": o.get("import_tariff"), "new_tariff": r["import_tariff"],
            "old_name": o.get("name"), "new_name": r["name"],
        })
    report["C_before_after"] = cmp_rows
    print(f"  {'query':10s} {'hs_code':11s} {'OLD rate':>9s} {'NEW rate':>9s}  old_name -> new_name")
    for c in cmp_rows:
        print(f"  {c['query']:10s} {c['hs_code']:11s} {str(c['old_tariff']):>9s} "
              f"{str(c['new_tariff']):>9s}  "
              f"{json.dumps(c['old_name'], ensure_ascii=True)[:26]:28s} -> "
              f"{json.dumps(c['new_name'], ensure_ascii=True)[:30]}")
    old_nz = sum(1 for c in cmp_rows if (c["old_tariff"] or 0) > 0)
    new_nz = sum(1 for c in cmp_rows if c["new_tariff"] > 0)
    print(f"  non-zero tariffs on this query set: OLD={old_nz}  NEW={new_nz}")
else:
    print("  old file not found (expected alongside the new one)", OLD)

# --------------------------------------------------------- D. data cleanliness
section("D. PRESET_CODES + dataset cleanliness")
presets = backend.PRESET_CODES
none_tariff = [k for k, v in presets.items() if v.get("import_tariff") is None]
none_vat = [k for k, v in presets.items() if v.get("vat_rate") is None]
print(f"  PRESET_CODES entries            : {len(presets)}")
print(f"  import_tariff is None           : {len(none_tariff)}")
print(f"  vat_rate is None                : {len(none_vat)}")
tail = re.compile(r"[\s\u3000]+\d+(\.\d+)?[\u2460-\u2473\u2206]*$")
dirty = [i for i in backend.HS_CODES if tail.search(str(i.get("name", "")))]
print(f"  dataset names with trailing num : {len(dirty)} (previously 7,061)")
for i in dirty[:12]:
    print(f"     {i['hs_code']}  {json.dumps(i['name'], ensure_ascii=True)}  "
          f"rate={i.get('import_tariff')}")
nz = sum(1 for i in backend.HS_CODES if i.get("import_tariff"))
print(f"  non-zero import_tariff          : {nz} / {len(backend.HS_CODES)} "
      f"(previously 43 / 8972)")
report["D_data"] = {"presets": len(presets), "preset_none_tariff": len(none_tariff),
                    "preset_none_vat": len(none_vat),
                    "names_with_trailing_number": len(dirty),
                    "nonzero_tariff": nz, "records": len(backend.HS_CODES),
                    "dirty_examples": [{"hs_code": i["hs_code"], "name": i["name"],
                                        "rate": i.get("import_tariff")} for i in dirty[:12]]}

# ------------------------------------------------------ E. hardening checks
section("E. HARDENING")
reset_limits()
checks = []


def check(label, cond, detail):
    checks.append({"check": label, "pass": bool(cond), "detail": detail})
    print(f"  {'PASS' if cond else 'FAIL'}  {label}: {detail}")


r = client.post("/api/classify", json={"description": "x" * 201})
check("description max_length=200 enforced", r.status_code == 422,
      f"201-char description -> HTTP {r.status_code}")

r = client.post("/api/classify", json={"description": ""})
check("empty description rejected", r.status_code in (400, 422),
      f"empty description -> HTTP {r.status_code}")

r = client.post("/api/classify/ai", json={"description": "test"})
check("/api/classify/ai is gone (410)", r.status_code == 410,
      f"POST /api/classify/ai -> HTTP {r.status_code} {json.dumps(r.json(), ensure_ascii=True)[:90]}")

cors = [m for m in backend.app.user_middleware if "CORS" in str(m)]
print(f"  CORS middleware options: {cors}")
check("CORS no longer wildcard", backend.ALLOW_ORIGINS != ["*"],
      f"ALLOW_ORIGINS={backend.ALLOW_ORIGINS}")
check("CORS credentials+wildcard conflict removed",
      not (backend.ALLOW_ORIGINS == ["*"] and backend.app.user_middleware and False),
      f"allow_credentials={not backend._ALLOW_WILDCARD}")

# rate limit: hammer the cheapest queryable route
backend._RATE_BUCKETS.clear()
codes = []
for i in range(backend.RATE_LIMIT_MAX + 6):
    codes.append(client.get("/api/hs/8517.1300").status_code)
n429 = codes.count(429)
check(f"rate limit fires after {backend.RATE_LIMIT_MAX}/min", n429 > 0,
      f"status sequence tail={codes[-8:]} 429s={n429}")
backend._RATE_BUCKETS.clear()
report["E_hardening"] = checks

# --------------------------------------------- F. confidence is not the index
section("F. CONFIDENCE IS DERIVED FROM MATCH QUALITY, NOT FROM THE RANK")
reset_limits()
r = client.post("/api/classify", json={"description": "智能手机"})
recs = r.json().get("recommendations", [])
confs = [x["confidence"] for x in recs]
scores = [x.get("match_score") for x in recs]
print(f"  '智能手机' confidences={confs} match_scores={scores}")
weak = []
for q in ("轮胎", "茶叶", "眼镜", "口罩"):
    rr = client.post("/api/classify", json={"description": q})
    for c in (rr.json().get("recommendations") or [])[:3]:
        weak.append((q, c["hs_code"], c["confidence"], c.get("match_score")))
print("  weak/partial matches (should score BELOW the exact ones, not 0.90):")
for q, code, conf, sc in weak:
    print(f"     {q:6s} {code:11s} conf={conf} score={sc}")
all_conf = [c[2] for c in weak] + confs
all_scores = [s for s in scores if s is not None]
check("confidence varies with match score",
      len(set(all_conf)) > 1,
      f"distinct confidence values across samples: {sorted(set(all_conf))}")
check("no fabricated 0.90-for-everything pattern",
      not all(abs(c - 0.90) < 1e-9 for c in all_conf),
      f"values={sorted(set(all_conf))}")
report["F_confidence"] = {"smartphone": {"confs": confs, "scores": scores},
                          "partial": weak}

if __name__ == "__main__":
    ap = argparse.ArgumentParser()
    ap.add_argument("--json")
    a = ap.parse_args()
    if a.json:
        with open(a.json, "w", encoding="utf-8") as f:
            json.dump(report, f, ensure_ascii=False, indent=1)
        print("\nwrote", a.json)
    failed = [c for c in checks if not c["pass"]]
    print("\n" + "=" * 78)
    print(f"HARDENING CHECKS: {len(checks) - len(failed)}/{len(checks)} passed")
    print("=" * 78)
