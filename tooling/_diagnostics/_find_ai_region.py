# -*- coding: utf-8 -*-
"""Locate the AI code region and unused-symbol usage in backend/main.py."""
import io, sys, re

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")
P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
L = open(P, encoding="utf-8").read().splitlines()
print("lines:", len(L))

# Where does the AI tool section start/end?
for i, l in enumerate(L, 1):
    if "工具定义" in l or "ChatPromptTemplate" in l or "SYSTEM_PROMPT" in l or "def _create_llm" in l \
       or "def run_classifier" in l or "API 接口" in l or "def calculate_tax" in l \
       or "def get_hs_detail" in l or "def search_hs_code" in l:
        print(i, repr(l[:110]))

print()
for name in ["SYSTEM_PROMPT", "_create_llm", "run_classifier", "cache_put", "cache_stats",
             "get_exact", "get_semantic", "ChatPromptTemplate", "AIMessage", "HumanMessage",
             "ToolMessage", "ChatOpenAI", "tool", "search_hs_code", "get_hs_detail",
             "calculate_tax", "FREE_MODELS", "LLM_CONFIG", "_model_index", "load_dotenv",
             "Optional", "CORSMiddleware", "HTTPException"]:
    hits = [i for i, l in enumerate(L, 1) if re.search(r"\b" + re.escape(name) + r"\b", l)]
    print(f"{name:20s} {len(hits):3d}  {hits[:12]}")
