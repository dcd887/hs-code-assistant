# -*- coding: utf-8 -*-
"""Read-only: enumerate PRESET_CODES entries with missing tariff fields."""
import io, sys, re, ast, json

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

SRC = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
src = open(SRC, encoding="utf-8").read()

m = re.search(r"^PRESET_CODES = (\{.*?^\})", src, re.S | re.M)
block = m.group(1)
# Evaluate the literal safely-ish: it is a pure dict literal of str->dict
ns = {}
exec("PRESET = " + block, {"__builtins__": {}}, ns)
P = ns["PRESET"]
print("PRESET_CODES entries:", len(P))

none_tariff = [k for k, v in P.items() if v.get("import_tariff") is None]
none_vat = [k for k, v in P.items() if v.get("vat_rate") is None]
none_ct = [k for k, v in P.items() if v.get("consumption_tax") is None]
print("import_tariff None:", len(none_tariff))
print("vat_rate None:", len(none_vat))
print("consumption_tax None:", len(none_ct))
print()
for k in none_tariff:
    v = P[k]
    print(json.dumps({"key": k, "hs_code": v.get("hs_code"), "name": v.get("name"),
                      "import_tariff": v.get("import_tariff"), "vat_rate": v.get("vat_rate"),
                      "consumption_tax": v.get("consumption_tax")}, ensure_ascii=True))

# also list all distinct hs_codes in presets whose tariff is present, for cross-check
print()
print("distinct preset hs_codes:", len(set(v.get("hs_code") for v in P.values())))
