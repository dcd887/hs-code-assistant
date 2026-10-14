# -*- coding: utf-8 -*-
"""Quantify records whose display name is a truncated fragment (PDF parse artefact)."""
import io, json, re, sys
from collections import Counter

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
D = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"
items = json.load(open(D, encoding="utf-8"))["items"]

PUNCT_START = re.compile(r"^[\s\u3000,;:.\uff0c\uff1b\uff1a\u3001)\uff09\]\u3011]")
names = [(i["hs_code"], str(i.get("name") or ""), i.get("import_tariff")) for i in items]

starts_punct = [n for n in names if PUNCT_START.match(n[1])]
print(f"records total                              : {len(names)}")
print(f"name starts with punctuation (fragment)    : {len(starts_punct)}")
for c, n, t in starts_punct[:20]:
    print(f"   {c}  {json.dumps(n, ensure_ascii=True)}  rate={t}")

# duplicated 6-digit subheadings: the parse split one line into several rows
sub = Counter(c.replace('.', '')[:6] for c, _, _ in names)
dupes = {k: v for k, v in sub.items() if v > 1}
print()
print(f"distinct 6-digit subheadings               : {len(sub)}")
print(f"6-digit subheadings split into >1 row       : {len(dupes)}")
print("worst:", sorted(dupes.items(), key=lambda kv: -kv[1])[:12])
print(f"records inside a split subheading           : {sum(dupes.values())}")

# names that are very short - likely fragments too
short = [n for n in names if 0 < len(n[1]) <= 3]
print()
print(f"names of <=3 characters                    : {len(short)}")
for c, n, t in short[:15]:
    print(f"   {c}  {json.dumps(n, ensure_ascii=True)}  rate={t}")
