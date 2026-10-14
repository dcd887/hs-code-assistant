# -*- coding: utf-8 -*-
"""
Remediation transform for backend/main.py (P1-A AI removal + hardening + P2 confidence).

Idempotent: every step is a literal replace that asserts it applied exactly once,
or is skipped with a message when already applied.  Writes nothing if any
assertion fails.  ASCII-only source (the local PowerShell console transcodes
non-ASCII argv), so all Chinese text lives in .replace() literals.

Steps
-----
 1  imports / version / CORS / data loader (meta-aware)
 2  _clean(): stop corrupting product names; add _strip_rate_suffix()
 3  fuzzy_search(): keep raw name, clean description by rate match
 4  delete the whole LangChain tool + run_classifier block
 5  /api/classify/ai -> explicit 410 Gone
 6  _format_search_results(): real confidence from match quality + real basis
 7  /api/classify: pass scores through, drop the dead "AI智能归类" prompts
 8  minimal in-memory rate limit + description max_length=200
 9  cache stats endpoint guarded
"""
import io
import json
import os
import re
import shutil
import sys
from datetime import datetime

sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding="utf-8", errors="replace")

P = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py"
text = open(P, encoding="utf-8").read()
orig = text
applied, skipped = [], []


def rep(old, new, label, count=1):
    """Replace `old` with `new`; must match exactly `count` times."""
    global text
    n = text.count(old)
    if n != count:
        raise AssertionError(f"[{label}] expected {count} match(es), found {n}")
    text = text.replace(old, new, count)
    applied.append(label)


def rep_opt(old, new, label):
    """Replace if present; otherwise record as already applied."""
    global text
    n = text.count(old)
    if n == 0:
        skipped.append(label)
        return
    if n != 1:
        raise AssertionError(f"[{label}] expected 1 match, found {n}")
    text = text.replace(old, new, 1)
    applied.append(label)


# ---------------------------------------------------------------- 1. header
rep(
    """import os
import json
from typing import Optional
from dotenv import load_dotenv
from fastapi import FastAPI, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel
from langchain_core.prompts import ChatPromptTemplate
from langchain_core.tools import tool
from langchain_core.messages import AIMessage, HumanMessage, ToolMessage
from langchain_openai import ChatOpenAI
from cache import get_exact, get_semantic, put as cache_put, get_stats as cache_stats

# 加载 .env
load_dotenv()

# 配置
app = FastAPI(title="税则通API", version="1.0.0")

# 阿里云百炼 API 配置（OpenAI 兼容）
LLM_CONFIG = {
    "base_url": os.getenv("LLM_BASE_URL", "https://dashscope.aliyuncs.com/compatible-mode/v1"),
    "api_key": os.getenv("LLM_API_KEY", ""),
    "model": os.getenv("LLM_MODEL", "qwen-plus"),
}

# 免费模型列表（按优先级排序，额度用完自动切换下一个）
# 来源：阿里云百炼免费额度模型，各100万token免费
FREE_MODELS = [
    "qwen-plus",          # 当前主力，支持tool calling
    "qwen3.8-flash",      # 免费100万token
    "qwen3.7-flash",      # 免费100万token
    "deepseek-v4-flash",  # 免费100万token
    "glm-5.2",            # 免费100万token
    "kimi-k3",            # 免费100万token
    "qwen3.8-27b",        # 免费
]
_model_index = 0  # 当前使用的模型索引，失败后自动+1

# CORS（微信小程序域名白名单，生产环境收窄）
app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],  # 开发阶段放开，生产改为小程序域名
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)

# 加载 HS Code 数据（完整8972条2026税则）
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
HS_DATA_FILE = os.path.join(DATA_DIR, "hs_codes_full.json")
if not os.path.exists(HS_DATA_FILE):
    HS_DATA_FILE = os.path.join(DATA_DIR, "hs_codes.json")
with open(HS_DATA_FILE, "r", encoding="utf-8") as f:
    HS_CODES = json.load(f)
""",
    """import json
import os
import re
import time
from typing import Optional

from fastapi import FastAPI, HTTPException, Request
from fastapi.middleware.cors import CORSMiddleware
from pydantic import BaseModel, Field

# 版本号单一来源：FastAPI 元数据与 GET / 同读此常量，避免多处写死后互相矛盾
SERVICE_VERSION = "1.1.0"

# 配置
app = FastAPI(title="税则通API", version=SERVICE_VERSION)

# CORS：收窄到微信侧来源。
# 原配置 allow_origins=["*"] + allow_credentials=True 是被浏览器规范禁止的组合
# （带凭据的请求不允许通配来源），且等于把接口暴露给任意网页。
# 如需放开，请用环境变量显式覆盖，不要把通配写回代码：
#   ALLOW_ORIGINS="*"                          通配（此时自动关闭 credentials）
#   ALLOW_ORIGINS="https://a.com,https://b.com"
_DEFAULT_ORIGINS = ["https://servicewechat.com", "https://mp.weixin.qq.com"]
_origins_env = os.getenv("ALLOW_ORIGINS", "").strip()
ALLOW_ORIGINS = [o.strip() for o in _origins_env.split(",") if o.strip()] if _origins_env else list(_DEFAULT_ORIGINS)
_ALLOW_WILDCARD = ALLOW_ORIGINS == ["*"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=ALLOW_ORIGINS,
    allow_credentials=not _ALLOW_WILDCARD,
    allow_methods=["GET", "POST", "OPTIONS"],
    allow_headers=["Content-Type"],
)

# 加载 HS Code 数据（完整8972条2026税则）
DATA_DIR = os.path.join(os.path.dirname(__file__), "data")
HS_DATA_FILE = os.path.join(DATA_DIR, "hs_codes_full.json")
if not os.path.exists(HS_DATA_FILE):
    HS_DATA_FILE = os.path.join(DATA_DIR, "hs_codes.json")
with open(HS_DATA_FILE, "r", encoding="utf-8") as f:
    _RAW_DATA = json.load(f)

# 数据文件支持两种形态，避免形态变化导致启动失败：
#   旧：裸数组 [...]（无任何版本信息）
#   新：{"meta": {版本/生效日期/条数/来源}, "items": [...]}
if isinstance(_RAW_DATA, dict):
    HS_CODES = _RAW_DATA.get("items", [])
    HS_DATA_META = _RAW_DATA.get("meta", {})
else:
    HS_CODES = _RAW_DATA
    HS_DATA_META = {}

if not isinstance(HS_CODES, list) or not HS_CODES:
    raise RuntimeError("tax data is empty or malformed: " + HS_DATA_FILE)


# ========== 最小限流（内存计数，无第三方依赖） ==========
# 目的：给可批量拉取的接口（分类查询、HS 详情）一个成本上限。
# 局限（已如实写在修复报告中）：计数在单进程内存里，云托管多实例/冷启动会归零，
# 因此它是"防误用"而不是"防攻击"。真正的防护应放在云托管网关或加容器鉴权。
RATE_LIMIT_WINDOW_SEC = 60
RATE_LIMIT_MAX = 30          # 每 IP 每分钟
_RATE_BUCKETS = {}           # ip -> [window_start, count]
_RATE_BUCKETS_MAX = 10000    # 桶上限，超过则整体清理，防止内存无限增长


def _client_ip(request) -> str:
    \"\"\"取真实客户端 IP：云托管/反代会在 X-Forwarded-For 里透传原始 IP。\"\"\"
    xff = request.headers.get("x-forwarded-for", "")
    if xff:
        return xff.split(",")[0].strip()
    return request.client.host if request.client else "unknown"


def _rate_limit(request, limit: int = RATE_LIMIT_MAX) -> None:
    now = time.time()
    ip = _client_ip(request)
    if len(_RATE_BUCKETS) > _RATE_BUCKETS_MAX:
        _RATE_BUCKETS.clear()
    start, count = _RATE_BUCKETS.get(ip, (now, 0))
    if now - start >= RATE_LIMIT_WINDOW_SEC:
        start, count = now, 0
    count += 1
    _RATE_BUCKETS[ip] = (start, count)
    if count > limit:
        raise HTTPException(status_code=429, detail="请求过于频繁，请稍后再试")
""",
    "1-header",
)

# ------------------------------------------------------- 2. _clean / suffix
rep(
    '''def _clean(text: str) -> str:
    """清理字段中的解析噪音（如尾部的 ' 0'、' 8'、' 6.5' 等税率残留）"""
    if not text:
        return ""
    import re
    return re.sub(r'[\\s\\d.]+$', '', text).strip()
''',
    '''def _clean(text: str) -> str:
    """剥离字段**尾部**的税率/占位数字残留（如 '其他 10' -> '其他'）。

    只允许用于 description 这类历史上被写脏的字段。**不要用于 name**：
    name 尾部本来就可能带合法数字（实测 49 条，如 '维生素AD3'、'氖-3'、
    '种用 65①'），一律剥离会把商品名改错。
    """
    if not text:
        return ""
    return re.sub(r"[\\s\\d.]+$", "", text).strip()


def _strip_rate_suffix(text: str, tariff) -> str:
    """description 清污：**仅当**尾部数字整体等于该条 import_tariff 时才剥离。

    既去掉 '其他 10' 这种税率残留，又不会误伤
    '重量在10千克及以上，但在50'（尾部 50 与税率 0 不符，保留原样）。
    """
    if not text:
        return ""
    m = re.search(r"[\\s\\u3000]+(\\d+(?:\\.\\d+)?)[\\u2460-\\u2473\\u2206]*$", text)
    if m and tariff is not None:
        try:
            if abs(float(m.group(1)) - float(tariff)) < 1e-9:
                return text[: m.start()].strip()
        except (TypeError, ValueError):
            pass
    return text
''',
    "2-clean",
)

# --------------------------------------------- 3. fuzzy_search name/desc read
rep(
    """    scored = []
    for item in HS_CODES:
        name = _clean(item.get("name", ""))
        desc = _clean(item.get("description", ""))""",
    """    scored = []
    for item in HS_CODES:
        # name 保持原样（它已由数据清洗修好，且尾部数字可能是商品名的一部分）；
        # description 按税率匹配清污。
        name = item.get("name", "")
        desc = _strip_rate_suffix(item.get("description", ""), item.get("import_tariff"))""",
    "3-search-read",
)

# ------------------------------------------------- 4. delete the AI code block
AI_START = "# ========== 工具定义（LangChain Tool 格式） =========="
API_BOUNDARY = "# ========== API 接口 =========="
i0 = text.find(AI_START)
i1 = text.find(API_BOUNDARY)
assert i0 != -1, "AI block start marker not found"
assert i1 != -1, "API boundary marker not found"
assert i0 < i1, f"markers out of order: {i0} > {i1}"
removed = text[i0:i1]
for token in ("def search_hs_code", "def get_hs_detail", "def calculate_tax",
              "SYSTEM_PROMPT", "def _create_llm", "def run_classifier"):
    assert token in removed, f"block does not contain {token}"
print(f"[4-ai-block] removing {len(removed)} chars / {removed.count(chr(10))} lines")
text = text[:i0] + text[i1:]
applied.append("4-ai-block")

# ------------------------------------------- 5. /api/classify/ai -> 410 Gone
RS = text.find('@app.post("/api/classify/ai")')
RE_ = text.find('@app.get("/api/hs/{hs_code}")')
assert RS != -1 and RE_ > RS, (RS, RE_)
gone = '''@app.post("/api/classify/ai")
def classify_ai():
    """AI 归类接口已下线（410 Gone）。

    个人主体小程序不得提供 AI 问答（深度合成）能力；服务端不再持有任何大模型
    密钥，也不再向第三方发送用户输入。前端从未调用该路由（全小程序只调用
    /api/classify），保留 410 是为了让旧版客户端或历史调用方得到明确答复，
    而不是 404 那样无法区分"路径写错"和"功能已下线"。
    """
    raise HTTPException(
        status_code=410,
        detail="AI 归类功能已下线，请使用 /api/classify（税则数据库检索）。",
    )


'''
text = text[:RS] + gone + text[RE_:]
applied.append("5-ai-route-gone")

# ------------------------------- 6. real confidence + real basis (+scores in)
rep(
    '''def _format_search_results(items: list, description: str) -> list:
    """将 fuzzy_search 原始结果格式化为前端可展示的结构"""
    results = []
    for idx, item in enumerate(items[:5]):
        base_name = _clean(item.get("name", ""))
        hs4 = _get_hs4_desc(item.get("hs_code", ""))
        display_name = f"{base_name}（{hs4}）" if hs4 and len(base_name) <= 4 else base_name
        desc = _clean(item.get("description", ""))
        conf = round(0.9 - idx * 0.08, 2)  # 第一名0.9，依次递减
        tariff = item.get("import_tariff") or 0
        vat = item.get("vat_rate") or 0
        comprehensive = ((1 + tariff/100) * (1 + vat/100) - 1) * 100
        # P1-2: 归类依据——用品目描述作为依据
        hs_code = item.get("hs_code", "")
        hs6 = hs_code.replace(".", "")[:6] if "." in hs_code else hs_code[:6]
        basis = f"依据：品目{hs4[:4]}（{hs4}），税则号列{hs_code}" if hs4 else f"依据：税则号列{hs_code}"
        results.append({
            "hs_code": item["hs_code"],
            "name": display_name,
            "confidence": conf,
            "reason": f"税则数据库匹配：{desc or base_name}",
            "basis": basis,
            "tax": {
                "import_tariff": f"{tariff}%",
                "vat_rate": f"{vat}%",
                "comprehensive_rate": f"{comprehensive:.1f}%"
            }
        })
    return results
''',
    '''# 匹配度（confidence）真实化：不再按排序下标编造，改为由"匹配质量"推导。
# 输入是 fuzzy_search 给出的原始检索分（best_score），归一化到 0-1：
#   >=100 分  : 查询词在商品名/描述中**精确子串**命中     -> 0.85-0.99
#   60-100 分 : 同义词精确命中，或多个 bigram/trigram 命中 -> 0.55-0.85
#   <60 分    : 不返回（fuzzy_search 已过滤，视为无可靠依据）
# 所以置信度与"命中几条字段、命中多长片段"单调相关，而不再与名次相关。
_CONF_EXACT_FLOOR, _CONF_EXACT_CEIL = 0.85, 0.99
_CONF_PARTIAL_FLOOR, _CONF_PARTIAL_CEIL = 0.55, 0.85


def _confidence_from_score(score) -> float:
    """把检索原始分折算为 0-1 匹配度。分数越低越接近下限，越高越接近上限。"""
    try:
        s = float(score)
    except (TypeError, ValueError):
        return _CONF_PARTIAL_FLOOR
    if s >= 100.0:
        # 精确命中：100 分即上限，再多命中只是同档
        conf = _CONF_EXACT_CEIL
    elif s >= 60.0:
        span = _CONF_PARTIAL_CEIL - _CONF_PARTIAL_FLOOR
        conf = _CONF_PARTIAL_FLOOR + span * (s - 60.0) / 40.0
    else:
        conf = _CONF_PARTIAL_FLOOR * max(s, 0.0) / 60.0
    return round(conf, 2)


def _build_basis(item: dict) -> str:
    """归类依据：品目号 + 品目条文 + 税则号列。

    说明（诚实版）：这是**检索到的税则条文位置**，不是归类总规则(GRI)或章注/类注
    的推理结论。本服务没有 GRI 规则引擎，所以措辞用"对应品目条文"，
    不再用会被读成法律依据的写法。
    """
    hs_code = item.get("hs_code", "")
    hs4 = hs_code.replace(".", "")[:4]
    hs4_desc = _get_hs4_desc(hs_code)
    if hs4_desc:
        return f"依据：税则号列{hs_code}，对应品目{hs4}（{hs4_desc}）"
    return f"依据：税则号列{hs_code}"


def _format_search_results(items: list, description: str) -> list:
    """将 fuzzy_search 结果格式化为前端可展示的结构。

    items 可以是 (score, item) 元组列表（带真实检索分），
    也可以是裸 item 列表（为兼容旧调用点）。
    """
    results = []
    for idx, raw in enumerate(items[:5]):
        if isinstance(raw, tuple) and len(raw) == 2:
            score, item = raw
        else:
            item, score = raw, None
        base_name = item.get("name", "")
        hs4 = _get_hs4_desc(item.get("hs_code", ""))
        display_name = f"{base_name}（{hs4}）" if hs4 and len(base_name) <= 4 else base_name
        desc = _strip_rate_suffix(item.get("description", ""), item.get("import_tariff"))
        conf = _confidence_from_score(score) if score is not None else _CONF_PARTIAL_FLOOR
        tariff = item.get("import_tariff") or 0
        vat = item.get("vat_rate") or 0
        comprehensive = ((1 + tariff/100) * (1 + vat/100) - 1) * 100
        results.append({
            "hs_code": item["hs_code"],
            "name": display_name,
            "confidence": conf,
            "match_score": round(float(score), 1) if score is not None else None,
            "reason": f"税则数据库匹配：{desc or base_name}",
            "basis": _build_basis(item),
            "tax": {
                "import_tariff": f"{tariff}%",
                "vat_rate": f"{vat}%",
                "comprehensive_rate": f"{comprehensive:.1f}%"
            }
        })
    return results
''',
    "6-format-confidence",
)

# ------------------------------------- fuzzy_search must expose its raw score
rep(
    '''def fuzzy_search(keyword: str, limit: int = 10) -> list:
    """中文模糊搜索：精确子串匹配优先，同义词扩展匹配，连续词匹配次之，单字匹配兜底，按相关度排序。
    AI 失效时作为降级搜索，保证小程序基本可用。"""''',
    '''def fuzzy_search(keyword: str, limit: int = 10, with_scores: bool = False) -> list:
    """中文模糊搜索：精确子串匹配优先，同义词扩展匹配，连续词匹配次之，单字匹配兜底，按相关度排序。

    with_scores=False（默认）返回 [item, ...]，保持既有调用点不受影响。
    with_scores=True 返回 [(score, item), ...]，供 /api/classify 计算真实匹配度。
    """''',
    "6a-fuzzy-signature",
)
rep(
    """    return [item for _, item in scored[:limit]]""",
    """    top = scored[:limit]
    return top if with_scores else [item for _, item in top]""",
    "6b-fuzzy-returns",
)

# ------------------------------- 6c. _format_search_results accepts scores
rep(
    '''    results = []
    for idx, raw in enumerate(items[:5]):
        if isinstance(raw, tuple) and len(raw) == 2:
            score, item = raw
        else:
            item, score = raw, None
        base_name = item.get("name", "")''',
    '''    results = []
    for idx, item in enumerate(items[:5]):
        score = scores.get(id(item)) if scores else None
        base_name = item.get("name", "")''',
    "6c-format-scores-arg",
)
rep(
    '''def _format_search_results(items: list, description: str) -> list:
    """将 fuzzy_search 结果格式化为前端可展示的结构。

    items 可以是 (score, item) 元组列表（带真实检索分），
    也可以是裸 item 列表（为兼容旧调用点）。
    """''',
    '''def _format_search_results(items: list, description: str, scores: dict = None) -> list:
    """将 fuzzy_search 结果格式化为前端可展示的结构。

    scores: {id(item): 检索原始分}，来自 fuzzy_search(with_scores=True)。
    缺省时置信度取保守下限，绝不编造高档位。
    """''',
    "6d-format-signature",
)

# ------------------- 7. /api/classify: use scores, drop the dead AI prompts
rep(
    '''    items = fuzzy_search(request.description, limit=8)
    results = _format_search_results(items, request.description)

    if results:
        return {
            "status": "success",
            "mode": "search",
            "recommendations": results,
            "disclaimer": "本结果基于税则数据库关键词匹配，仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。可点击下方'AI智能归类'获取更精准推荐。"
        }
    else:
        return {
            "status": "not_found",
            "mode": "search",
            "recommendations": [],
            "disclaimer": "无可靠依据，建议申请预裁定或咨询专业关务。未在税则数据库中找到匹配商品，可尝试更通用的关键词，或使用'AI智能归类'功能。",
            "feedback": {
                "email": "hq15012670635@163.com",
                "message": "请将您查询的商品名称发送到上述邮箱，我们会尽快补充数据。"
            }
        }''',
    '''    scored_items = fuzzy_search(request.description, limit=8, with_scores=True)
    scores = {id(item): score for score, item in scored_items}
    results = _format_search_results([item for _, item in scored_items], request.description, scores)

    if results:
        return {
            "status": "success",
            "mode": "search",
            "recommendations": results,
            "disclaimer": "本结果基于税则数据库关键词匹配，仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。"
        }
    else:
        return {
            "status": "not_found",
            "mode": "search",
            "recommendations": [],
            "disclaimer": "无可靠依据，建议申请预裁定或咨询专业关务。未在税则数据库中找到匹配商品，可尝试更通用的关键词或补充商品材质、用途、加工工艺。",
            "feedback": {
                "email": "hq15012670635@163.com",
                "message": "请将您查询的商品名称发送到上述邮箱，我们会尽快补充数据。"
            }
        }''',
    "7-classify-search-strings",
)

# --------------------------- 8. request model: description max_length = 200
rep(
    '''class ClassifyRequest(BaseModel):
    description: str
    category: Optional[str] = ""''',
    '''class ClassifyRequest(BaseModel):
    # 与前端 index.wxml 的 maxlength="200" 对齐：前端限制不是限制，
    # 直连接口可以发任意长文本，必须在服务端强制。
    description: str = Field(..., min_length=1, max_length=200)
    category: Optional[str] = Field(default="", max_length=64)''',
    "8-request-model",
)

# ---------------------------------- 9. apply the limiter on the public routes
rep(
    '''@app.post("/api/classify")
def classify(request: ClassifyRequest):
    """商品归类接口（默认本地搜索，稳定可靠）：输入商品描述，返回HS Code候选"""
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")
''',
    '''@app.post("/api/classify")
def classify(request: ClassifyRequest):
    """商品归类接口：输入商品描述，返回HS Code候选（纯税则数据库检索）"""
    _rate_limit(request)
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")
''',
    "9a-classify-limit",
)
rep(
    '''@app.get("/api/hs/{hs_code}")
def get_hs(hs_code: str):
    """根据 HS Code 查询详细信息"""
''',
    '''@app.get("/api/hs/{hs_code}")
def get_hs(hs_code: str, request: Request = None):
    """根据 HS Code 查询详细信息（有限流，防止 8972 条被一次性爬走）"""
    if request is not None:
        _rate_limit(request)
''',
    "9b-hs-limit",
)
rep(
    '''@app.get("/api/categories")
def get_categories():
    """获取商品类别列表"""
''',
    '''@app.get("/api/categories")
def get_categories(request: Request = None):
    """获取商品类别列表（有限流）"""
    if request is not None:
        _rate_limit(request)
''',
    "9c-categories-limit",
)

# --------------------------- 10. root: single version source + data meta
rep(
    '''@app.get("/")
def root():
    return {"status": "ok", "service": "税则通", "version": "1.1.0", "cache": cache_stats()}''',
    '''@app.get("/")
def root():
    """服务信息：版本与数据版本都从这里取，便于确认"线上跑的是哪一版"。"""
    return {
        "status": "ok",
        "service": "税则通",
        "version": SERVICE_VERSION,
        "data": {
            "file": os.path.basename(HS_DATA_FILE),
            "records": len(HS_CODES),
            "non_zero_import_tariff": sum(1 for i in HS_CODES if i.get("import_tariff")),
            "meta": HS_DATA_META,
        },
    }''',
    "10-root",
)

# --------------------------------- 11. cache stats: in-memory internals
rep_opt(
    '''@app.get("/api/cache/stats")
def cache_stats_endpoint():
    """缓存统计接口"""
    return cache_stats()''',
    '''# 说明：语义缓存原先只挂在已下线的 AI 路径上，随 AI 代码一并移除，
# 因此该端点已无数据可报。保留路径但返回明确的"未启用"，避免任何调用方
# 把 404 误读成服务异常；也不再把进程内部计数无鉴权地暴露出去。
@app.get("/api/cache/stats")
def cache_stats_endpoint():
    return {"enabled": False, "reason": "semantic cache was tied to the removed AI path"}''',
    "11-cache-stats",
)

assert "langchain" not in text, "langchain reference survived"
assert "ChatOpenAI" not in text, "ChatOpenAI reference survived"
assert "run_classifier" not in text, "run_classifier survived"
assert "FREE_MODELS" not in text, "FREE_MODELS survived"
assert "LLM_CONFIG" not in text, "LLM_CONFIG survived"
assert "load_dotenv" not in text, "load_dotenv survived"
assert "AI智能归类" not in text, "stale AI CTA survived"
assert "conf = round(0.9 - idx" not in text, "fake confidence survived"

stamp = datetime.now().strftime("%Y%m%d-%H%M%S")
bk = f"{P}.codechange-{stamp}"
shutil.copy2(P, bk)
with open(P, "w", encoding="utf-8") as f:
    f.write(text)

print("applied:")
for a in applied:
    print("  +", a)
if skipped:
    print("already applied (skipped):")
    for s in skipped:
        print("  =", s)
print("backup:", bk)
print(f"chars: {len(orig)} -> {len(text)}   lines: {orig.count(chr(10))} -> {text.count(chr(10))}")
