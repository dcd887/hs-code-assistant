# -*- coding: utf-8 -*-
"""Dump the raw source records for the 45 problem codes, plus the current file."""
import io, json, re, sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
SRC = r"C:\Users\kjds\Desktop\关盾Agent_ModelScope_上传版_20261010\data\hs_codes_full.json"
CUR = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"

src = {r["hs_code"]: r for r in json.load(open(SRC, encoding="utf-8"))}
cur_raw = json.load(open(CUR, encoding="utf-8"))
cur = {r["hs_code"]: r for r in cur_raw["items"]}

NUM_TAIL = re.compile(r"[\s\u3000]+(\d+(?:\.\d+)?)([\u2460-\u2473\u2206]*)$")
problem = [c for c in src.values() if NUM_TAIL.search(str(c.get("name") or "")) and not c.get("import_tariff")]
print("problem records in the ORIGINAL source:", len(problem))
print()
for r in problem:
    print(json.dumps({k: r.get(k) for k in
                      ("hs_code", "name", "description", "import_tariff", "vat_rate",
                       "category", "basis")}, ensure_ascii=True))
print()
print("=" * 78)
print("current file after the (bad) recovery - the codes that changed:")
rec = cur_raw["meta"].get("recovered_fields", [])
print("meta.recovered_fields entries:", len(rec))
for c in rec:
    print("   ", c["hs_code"], "->", json.dumps(c["name_before"], ensure_ascii=True),
          "| rate", c["recovered_import_tariff"], "| desc_orig",
          json.dumps(c["description_original"], ensure_ascii=True))
print()
print("rec:" + " " * 0)
print(json.dumps(cur_raw["meta"].get("recovered_fields_note"), ensure_ascii=True))
print()
print("=" * 78)
print("Do any of these 45 lines share an hs_code with a problem record?")
src_codes = {r["hs_code"] for r in problem}
cur_codes_after = set(cur.keys())
print("source problem codes not present in current file:", sorted(src_codes - cur_codes_after))
