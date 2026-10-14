# -*- coding: utf-8 -*-
"""Would _clean() corrupt any legitimate product name in the new dataset?"""
import io, json, re, sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
D = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\data\hs_codes_full.json"
items = json.load(open(D, encoding="utf-8"))["items"]


def clean(t):
    if not t:
        return ""
    return re.sub(r"[\s\d.]+$", "", t).strip()


names = [it.get("name", "") for it in items]
changed = [(n, clean(n)) for n in names if n != clean(n)]
print("records whose name is changed by _clean():", len(changed))
for a, b in changed[:60]:
    print("   ", json.dumps(a, ensure_ascii=True), "->", json.dumps(b, ensure_ascii=True))
print("...")
# names that would become EMPTY after cleaning
emptied = [n for n in names if n and not clean(n)]
print("names emptied by _clean():", len(emptied), [json.dumps(x, ensure_ascii=True) for x in emptied[:20]])
# names that still contain a digit after cleaning (meaningful digits kept)
keep = [n for n in names if clean(n) and any(c.isdigit() for c in clean(n))]
print("names still containing digits after clean():", len(keep))
for n in keep[:25]:
    print("   ", json.dumps(n, ensure_ascii=True), "->", json.dumps(clean(n), ensure_ascii=True))
