# -*- coding: utf-8 -*-
"""Final claim-vs-implementation check on the remediated backend file."""
import io, re, sys

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
src = open(r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py",
           encoding="utf-8").read()

probes = [
    ('literal CORS wildcard allow_origins=["*"]', 'allow_origins=["*"]' in src),
    ("ALLOW_ORIGINS default restricted", "list(_DEFAULT_ORIGINS)" in src),
    ("410 Gone handler", "status_code=410" in src),
    ("langchain import", "from langchain" in src),
    ("run_classifier", "run_classifier" in src),
    ("LLM_CONFIG", "LLM_CONFIG" in src),
    ("FREE_MODELS", "FREE_MODELS" in src),
    ("load_dotenv", "load_dotenv" in src),
    ("cache module import", "from cache import" in src),
    ("fake confidence formula", "0.9 - idx" in src),
    ("real confidence function", "_confidence_from_score" in src),
    ("match_score exposed", "match_score" in src),
    ("rate limiter", "_rate_limit" in src),
    ("max_length=200", "max_length=200" in src),
    ("dead hs6 variable", "hs6 = hs_code.replace" in src),
    ("fragment-name down-rank", "FRAGMENT_NAME_RE" in src),
]
for label, present in probes:
    print(f"  {'YES' if present else 'no ':4s} {label}")

print()
print("routes:")
for m in re.finditer(r'@app\.(get|post)\("([^"]+)"\)', src):
    print("  ", m.group(1).upper(), m.group(2))

print()
print("imports:")
for line in src.splitlines()[:20]:
    if line.startswith(("import ", "from ")) or line.strip() == "":
        continue
    print("   ", line[:100])

print()
print("lines:", src.count("\n") + 1, "chars:", len(src))
