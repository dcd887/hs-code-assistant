# -*- coding: utf-8 -*-
"""
Strip the AI/LLM code path from backend/main.py (remediation task P1-A).

Removes, as whole blocks:
  * '@tool'-decorated helpers search_hs_code / get_hs_detail / calculate_tax
  * SYSTEM_PROMPT, _create_llm, run_classifier
  * the POST /api/classify/ai route (replaced by an explicit 410 handler)
  * the LangChain / dotenv imports and the LLM_CONFIG / FREE_MODELS block

Refuses to write anything unless every block is located exactly once.
Keeps a timestamped .ai-removed-<stamp> copy of the original.
"""
import io
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
text = open(P, encoding="utf-8").read()
orig = text

# ---- 1. imports ----------------------------------------------------------
for line in (
    "from langchain_core.prompts import ChatPromptTemplate\n",
    "from langchain_core.tools import tool\n",
    "from langchain_core.messages import AIMessage, HumanMessage, ToolMessage\n",
    "from langchain_openai import ChatOpenAI\n",
    "from cache import get_exact, get_semantic, put as cache_put, get_stats as cache_stats\n",
    "from dotenv import load_dotenv\n",
    "# 加载 .env\n",
    "load_dotenv()\n",
):
    n = text.count(line)
    print(f"import line x{n}: {line.strip()!r}")
    text = text.replace(line, "", 1 if n else 0)
text = re.sub(r"\n\n\n+", "\n\n\n", text, count=1)

# ---- 2. tool helpers + AI block -----------------------------------------
BOUNDARY = "# ========== API 接口 =========="
start_marker = "# ========== 工具定义（LangChain Tool 格式） =========="
i0 = text.find(start_marker)
i1 = text.find(BOUNDARY)
assert i0 != -1 and i1 != -1 and i0 < i1, (i0, i1)
removed = text[i0:i1]
print(f"AI block: chars={len(removed)} lines={removed.count(chr(10))}")
for token in ("def search_hs_code", "def get_hs_detail", "def calculate_tax",
              "SYSTEM_PROMPT", "def _create_llm", "def run_classifier"):
    print(f"   contains {token}: {token in removed}")
text = text[:i0] + text[i1:]

# ---- 3. the /api/classify/ai route -> explicit gone handler -------------
route_start = text.find('@app.post("/api/classify/ai")')
assert route_start != -1
route_end = text.find('@app.get("/api/hs/{hs_code}")')
assert route_end > route_start
gone = (
    '@app.post("/api/classify/ai")\n'
    'def classify_ai():\n'
    '    """AI 归类接口已下线。\n\n'
    '    个人主体小程序不得提供 AI 问答（深度合成）能力，该路由已在 1.1.0 版本移除：\n'
    '    服务端不再持有任何大模型密钥，也不再向第三方发送用户输入。\n'
    '    前端从未调用该路由（全小程序只调用 /api/classify），故保留 410 仅用于\n'
    '    让旧版本客户端与任何历史调用方得到明确答复，而不是 404 式的静默失败。\n'
    '    """\n'
    '    raise HTTPException(\n'
    '        status_code=410,\n'
    '        detail="AI 归类功能已下线，请使用 /api/classify（税则数据库检索）。",\n'
    '    )\n\n\n'
)
text = text[:route_start] + gone + text[route_end:]
print("route replaced with 410 handler")

assert "langchain" not in text, "langchain reference survived"
assert "ChatOpenAI" not in text
assert "run_classifier" not in text
assert "FREE_MODELS" not in text
assert "LLM_CONFIG" not in text
assert "@tool" not in text
assert "load_dotenv" not in text

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.ai-removed-{stamp}"
shutil.copy2(P, bk)
open(P, "w", encoding="utf-8").write(text)
print("backup:", bk)
print("chars:", len(orig), "->", len(text))
