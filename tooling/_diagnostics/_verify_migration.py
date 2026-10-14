# -*- coding: utf-8 -*-
"""Verify the migration: nothing lost, only the intended fields changed."""
import io, json, os, re, sys, hashlib

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
BK = r"C:\Users\kjds\.dsh\dsh-plugin-work\remediation-backups\hs-code\20261014-2015"
P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant"

PRESET_RE = re.compile(r"^PRESET_CODES = (\{.*?^\})", re.S | re.M)


def presets(path):
    txt = open(path, encoding="utf-8").read()
    ns = {}
    exec("PRESET = " + PRESET_RE.search(txt).group(1), {"__builtins__": {}}, ns)
    return ns["PRESET"]


old = presets(os.path.join(BK, "backend", "main.py"))
new = presets(os.path.join(P, "backend", "main.py"))
print("preset entries old/new:", len(old), "/", len(new))
print("key order identical:", list(old) == list(new))
print("keys only in old:", sorted(set(old) - set(new))[:10])
print("keys only in new:", sorted(set(new) - set(old))[:10])

changed = []
for k in old:
    if old[k] == new[k]:
        continue
    diffs = {f: (old[k].get(f), new[k].get(f))
             for f in set(old[k]) | set(new[k])
             if old[k].get(f) != new[k].get(f)}
    changed.append((k, diffs))
print("entries changed:", len(changed))
bad = [(k, d) for k, d in changed if not set(d) <= {"import_tariff", "vat_rate", "consumption_tax"}]
print("entries changed in an UNEXPECTED field:", len(bad))
for k, d in bad[:10]:
    print("   ", json.dumps(k, ensure_ascii=True), json.dumps(d, ensure_ascii=True))
unexpected_values = [(k, d) for k, d in changed
                     if any(v[0] is not None for v in d.values())]
print("entries where a NON-None value was overwritten:", len(unexpected_values))
for k, d in unexpected_values[:10]:
    print("   ", json.dumps(k, ensure_ascii=True), json.dumps(d, ensure_ascii=True))
still_none = [k for k, v in new.items() if v.get("import_tariff") is None]
print("still None in new presets:", len(still_none), still_none[:10])
print("sample change:", json.dumps(changed[0][0], ensure_ascii=True) if changed else "none",
      json.dumps(changed[0][1], ensure_ascii=True) if changed else "")

# --- dataset verification ---
old_ds = json.load(open(os.path.join(BK, "backend", "data", "hs_codes_full.json"), encoding="utf-8"))
new_raw = json.load(open(os.path.join(P, "backend", "data", "hs_codes_full.json"), encoding="utf-8"))
print()
print("new dataset top-level keys:", list(new_raw.keys()) if isinstance(new_raw, dict) else "list")
new_ds = new_raw["items"]
print("records old/new:", len(old_ds), "/", len(new_ds))
print("codes identical set:", {r["hs_code"] for r in old_ds} == {r["hs_code"] for r in new_ds})
nz_old = sum(1 for r in old_ds if r.get("import_tariff"))
nz_new = sum(1 for r in new_ds if r.get("import_tariff"))
print("non-zero import_tariff old/new:", nz_old, "/", nz_new)
tail = re.compile(r"[ \u3000]+\d+(\.\d+)?[\u2460-\u2473\u2206]*$")
d_old = [r for r in old_ds if tail.search(str(r.get("name", "")))]
d_new = [r for r in new_ds if tail.search(str(r.get("name", "")))]
print("names with trailing rate number old/new:", len(d_old), "/", len(d_new))
for r in d_new[:10]:
    print("    leftover:", r["hs_code"], json.dumps(r["name"], ensure_ascii=True),
          "tariff=", r.get("import_tariff"))
print("meta:", json.dumps(new_raw["meta"], ensure_ascii=True, indent=1))
keysets = {}
for r in new_ds:
    keysets[tuple(sorted(r))] = keysets.get(tuple(sorted(r)), 0) + 1
print("keysets:", {"/".join(k): v for k, v in keysets.items()})
