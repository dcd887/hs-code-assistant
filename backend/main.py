"""
税则通 - FastAPI 后端
提供商品编码与税率查询 API 接口
"""
import os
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

# 品目描述补全：从官方税则PDF提取的1228个品目描述（覆盖率100%）
HS4_FILE = os.path.join(DATA_DIR, "hs4_descriptions.json")
try:
    with open(HS4_FILE, "r", encoding="utf-8") as f:
        HS4_DESCRIPTIONS = json.load(f)
except Exception:
    HS4_DESCRIPTIONS = {}

def _get_hs4_desc(hs_code):
    """获取HS编码前4位的品目描述"""
    hs4 = hs_code.split(".")[0][:4] if "." in hs_code else hs_code[:4]
    return HS4_DESCRIPTIONS.get(hs4, "")


def _clean(text: str) -> str:
    """清理字段中的解析噪音（如尾部的 ' 0'、' 8'、' 6.5' 等税率残留）"""
    if not text:
        return ""
    import re
    return re.sub(r'[\s\d.]+$', '', text).strip()


# 口语词 → 税则专业词/相关词 同义词映射
SYNONYMS = {
    "口红": ["唇用化妆品", "唇", "化妆品", "3304.1000"],
    "唇膏": ["唇用化妆品", "唇", "化妆品", "3304.1000"],
    "唇彩": ["唇用化妆品", "唇", "化妆品"],
    "眼影": ["眼用化妆品", "化妆品"],
    "睫毛膏": ["眼用化妆品", "化妆品"],
    "粉底": ["化妆品", "粉"],
    "防晒霜": ["化妆品", "护肤"],
    "面膜": ["化妆品", "护肤"],
    "t恤": ["针织衬衫", "棉制", "T恤衫", "汗衫", "背心", "6109"],
    "t血": ["针织衬衫", "棉制", "T恤衫", "6109"],
    "短袖": ["针织衬衫", "棉制", "T恤衫", "汗衫", "6109"],
    "衬衫": ["针织衬衫", "棉制", "T恤衫", "6105", "6205"],
    "汗衫": ["棉制", "T恤衫", "背心", "6109"],
    "背心": ["棉制", "T恤衫", "背心", "6109"],
    "裤子": ["裤子", "长裤", "牛仔裤"],
    "牛仔裤": ["裤子", "牛仔裤"],
    "裙子": ["连衣裙", "裙子"],
    "连衣裙": ["连衣裙"],
    "外套": ["夹克", "上衣", "外套"],
    "羽绒服": ["羽绒服", "夹克"],
    "鞋子": ["鞋靴", "鞋"],
    "运动鞋": ["鞋靴", "运动鞋"],
    "高跟鞋": ["鞋靴"],
    "包包": ["包", "手提包", "背包"],
    "手提包": ["包", "手提包"],
    "背包": ["包", "背包"],
    "钱包": ["钱包", "包"],
    "手机": ["电话机", "移动电话", "智能手机", "8517.1300"],
    "智能手机": ["电话机", "移动电话", "智能手机", "8517.1300"],
    "手机壳": ["电话机", "保护壳"],
    "充电器": ["充电器", "电源"],
    "数据线": ["电缆", "电线"],
    "蓝牙耳机": ["耳机", "耳塞", "8518.3000"],
    "耳机": ["耳机", "耳塞", "8518.3000"],
    "电脑": ["自动数据处理设备", "便携式", "微型机", "8471"],
    "笔记本电脑": ["便携式自动数据处理设备", "其他", "自动数据处理设备", "8471.3090"],
    "手提电脑": ["便携式自动数据处理设备", "其他", "8471.3090"],
    "平板": ["平板电脑", "便携式", "自动数据处理设备", "8471.3010"],
    "平板电脑": ["平板电脑", "便携式", "自动数据处理设备", "8471.3010"],
    "键盘": ["键盘", "输入设备"],
    "鼠标": ["鼠标", "输入设备"],
    "手表": ["手表", "钟表", "9102"],
    "智能手表": ["手表", "钟表", "9102"],
    "玩具": ["玩具"],
    "乐高": ["玩具", "积木"],
    "书": ["书", "印刷品"],
    "书籍": ["书", "印刷品"],
    "奶粉": ["奶粉", "乳粉", "0402"],
    "咖啡": ["咖啡", "0901.2100", "0901", "焙炒咖啡"],
    "咖啡豆": ["咖啡", "0901.2100", "0901"],
    "生咖啡豆": ["未焙炒咖啡", "0901.1100", "0901"],
    "速溶咖啡": ["咖啡精汁", "2101.1100", "2101"],
    "茶叶": ["茶", "0902"],
    "红酒": ["葡萄酒", "2204"],
    "葡萄酒": ["葡萄酒", "2204"],
    "啤酒": ["麦芽酿造的啤酒", "2203"],
    "白酒": ["蒸馏酒", "2208"],
    "椅子": ["坐具", "椅子", "9401"],
    "办公椅": ["坐具", "椅子", "9401"],
    "桌子": ["桌子", "办公", "9403"],
    "书桌": ["桌子", "办公", "9403"],
    "家具": ["家具", "9403"],
    "灯": ["灯具", "照明", "9405"],
    "台灯": ["灯具", "照明", "9405"],
    "电池": ["电池", "8507"],
    "充电宝": ["锂离子电池", "8507.6000", "蓄电池", "移动电源"],
    "移动电源": ["锂离子电池", "8507.6000", "蓄电池"],
    "雨伞": ["雨伞", "伞", "6601"],
    "眼镜": ["眼镜", "9004"],
    "太阳镜": ["眼镜", "太阳镜", "9004"],
    "戒指": ["首饰", "戒指", "7117"],
    "项链": ["首饰", "项链", "7117"],
    "化妆品": ["化妆品", "3304"],
    "护肤品": ["化妆品", "护肤", "3304"],
    "水杯": ["杯", "餐具", "3924", "6912", "7323"],
    "杯子": ["杯", "餐具", "3924", "6912", "7323"],
    "保温杯": ["杯", "7323", "3924"],
    "锅": ["厨房器具", "炊具", "7323"],
    "不锈钢锅": ["厨房器具", "炊具", "7323.9300"],
    "不粘锅": ["厨房器具", "炊具", "7323"],
    "充电器": ["充电器", "电源", "8504"],
    "数据线": ["电缆", "电线", "8544"],
    "零食": ["食品", "零食"],
    "巧克力": ["巧克力", "食品", "1806"],
    "饼干": ["饼干", "食品"],
    "坚果": ["坚果", "食品"],
}

# P1-1: 常见商品预置表——高频商品直接返回正确税号，不走模糊匹配
# 格式：关键词(小写) -> {hs_code, name, confidence, reason, basis, import_tariff, vat_rate, consumption_tax}
PRESET_CODES = {
    "笔记本电脑": {
        "hs_code": "8471.3090", "name": "其他便携式自动数据处理设备",
        "confidence": 0.95, "reason": "便携式自动数据处理设备，重量≤10kg，带键盘和显示器",
        "basis": "依据：8471.30条文——便携式自动数据处理设备（重量≤10kg，至少有键盘和显示器）",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "手提电脑": {
        "hs_code": "8471.3090", "name": "其他便携式自动数据处理设备",
        "confidence": 0.95, "reason": "便携式自动数据处理设备，重量≤10kg，带键盘和显示器",
        "basis": "依据：8471.30条文——便携式自动数据处理设备（重量≤10kg，至少有键盘和显示器）",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "平板电脑": {
        "hs_code": "8471.3010", "name": "平板电脑",
        "confidence": 0.92, "reason": "便携式自动数据处理设备，无物理键盘，以触摸屏为主要输入",
        "basis": "依据：8471.30条文——便携式自动数据处理设备，子目3010为平板电脑",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "平板": {
        "hs_code": "8471.3010", "name": "平板电脑",
        "confidence": 0.85, "reason": "通常指平板电脑，便携式自动数据处理设备",
        "basis": "依据：8471.30条文——便携式自动数据处理设备，子目3010为平板电脑",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "手机": {
        "hs_code": "8517.1300", "name": "移动电话",
        "confidence": 0.95, "reason": "蜂窝网络或其他无线网络的移动电话",
        "basis": "依据：8517.13条文——移动电话，包括智能手机",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "智能手机": {
        "hs_code": "8517.1300", "name": "移动电话",
        "confidence": 0.95, "reason": "蜂窝网络或其他无线网络的移动电话，具备智能操作系统",
        "basis": "依据：8517.13条文——移动电话，包括智能手机",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "保温杯": {
        "hs_code": "9617.0090", "name": "其他真空保温容器",
        "confidence": 0.90, "reason": "不锈钢真空保温容器，用于盛装饮品",
        "basis": "依据：9617.00条文——真空保温容器及零件，子目0090为其他",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "不锈钢保温杯": {
        "hs_code": "9617.0090", "name": "其他真空保温容器",
        "confidence": 0.92, "reason": "不锈钢材质真空保温容器",
        "basis": "依据：9617.00条文——真空保温容器及零件，子目0090为其他",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "口红": {
        "hs_code": "3304.1000", "name": "唇用化妆品",
        "confidence": 0.95, "reason": "唇用化妆品，含唇膏、唇彩等",
        "basis": "依据：3304.10条文——唇用化妆品",
        "import_tariff": 5, "vat_rate": 13, "consumption_tax": 15
    },
    "唇膏": {
        "hs_code": "3304.1000", "name": "唇用化妆品",
        "confidence": 0.95, "reason": "唇用化妆品",
        "basis": "依据：3304.10条文——唇用化妆品",
        "import_tariff": 5, "vat_rate": 13, "consumption_tax": 15
    },
    "蓝牙耳机": {
        "hs_code": "8518.3000", "name": "耳机耳塞机",
        "confidence": 0.90, "reason": "蓝牙无线耳机，属于耳机耳塞机",
        "basis": "依据：8518.30条文——耳机、耳塞机，不论是否装有传声器",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "耳机": {
        "hs_code": "8518.3000", "name": "耳机耳塞机",
        "confidence": 0.88, "reason": "耳机、耳塞机，不论有线无线",
        "basis": "依据：8518.30条文——耳机、耳塞机，不论是否装有传声器",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "充电宝": {
        "hs_code": "8507.6000", "name": "锂离子蓄电池",
        "confidence": 0.90, "reason": "移动电源，核心为锂离子蓄电池",
        "basis": "依据：8507.60条文——锂离子蓄电池",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "移动电源": {
        "hs_code": "8507.6000", "name": "锂离子蓄电池",
        "confidence": 0.90, "reason": "移动电源，核心为锂离子蓄电池",
        "basis": "依据：8507.60条文——锂离子蓄电池",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "咖啡": {
        "hs_code": "0901.2100", "name": "已焙炒咖啡，未浸除咖啡碱",
        "confidence": 0.85, "reason": "通常指已焙炒咖啡，未脱咖啡因",
        "basis": "依据：0901.21条文——已焙炒咖啡，未浸除咖啡碱",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "咖啡豆": {
        "hs_code": "0901.2100", "name": "已焙炒咖啡，未浸除咖啡碱",
        "confidence": 0.88, "reason": "已焙炒咖啡豆，未脱咖啡因",
        "basis": "依据：0901.21条文——已焙炒咖啡，未浸除咖啡碱",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "速溶咖啡": {
        "hs_code": "2101.1100", "name": "咖啡浓缩精汁及以其为基本成分的制品",
        "confidence": 0.92, "reason": "速溶咖啡属于咖啡精汁及制品",
        "basis": "依据：2101.11条文——咖啡浓缩精汁及以其为基本成分的制品",
        "import_tariff": 12, "vat_rate": 13, "consumption_tax": 0
    },
    "红酒": {
        "hs_code": "2204.2100", "name": "葡萄汽酒以外的鲜葡萄酿造的酒，装入2升及以下容器",
        "confidence": 0.90, "reason": "鲜葡萄酿造的酒，通常装入2升及以下容器",
        "basis": "依据：2204.21条文——鲜葡萄酿造的酒（葡萄汽酒除外），装入2升及以下容器",
        "import_tariff": 14, "vat_rate": 13, "consumption_tax": 10
    },
    "葡萄酒": {
        "hs_code": "2204.2100", "name": "葡萄汽酒以外的鲜葡萄酿造的酒，装入2升及以下容器",
        "confidence": 0.90, "reason": "鲜葡萄酿造的酒，通常装入2升及以下容器",
        "basis": "依据：2204.21条文——鲜葡萄酿造的酒（葡萄汽酒除外），装入2升及以下容器",
        "import_tariff": 14, "vat_rate": 13, "consumption_tax": 10
    },
    "啤酒": {
        "hs_code": "2203.0000", "name": "麦芽酿造的啤酒",
        "confidence": 0.95, "reason": "麦芽酿造的啤酒",
        "basis": "依据：2203.00条文——麦芽酿造的啤酒",
        "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0
    },
    "t恤": {
        "hs_code": "6109.1000", "name": "棉制T恤衫、汗衫及其他背心",
        "confidence": 0.88, "reason": "针织T恤衫，通常为棉制",
        "basis": "依据：6109.10条文——棉制T恤衫、汗衫及其他背心",
        "import_tariff": 14, "vat_rate": 13, "consumption_tax": 0
    },
    "运动鞋": {
        "hs_code": "6404.1100", "name": "橡胶、塑料、皮革及再生皮革制外底的纺织材料制面的运动鞋",
        "confidence": 0.82, "reason": "运动鞋通常为纺织面、橡胶底",
        "basis": "依据：6404.11条文——纺织材料制面的运动鞋，橡胶/塑料/皮革外底",
        "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0
    },
    "雨伞": {
        "hs_code": "6601.9100", "name": "折叠伞",
        "confidence": 0.88, "reason": "通常指折叠雨伞",
        "basis": "依据：6601.91条文——折叠伞",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
    "眼镜": {
        "hs_code": "9004.9090", "name": "其他眼镜",
        "confidence": 0.80, "reason": "眼镜，未明确是否太阳镜，按其他眼镜归类",
        "basis": "依据：9004.90条文——其他眼镜",
        "import_tariff": 6, "vat_rate": 13, "consumption_tax": 0
    },
    "太阳镜": {
        "hs_code": "9004.1000", "name": "太阳镜",
        "confidence": 0.92, "reason": "太阳镜，变色镜除外",
        "basis": "依据：9004.10条文——太阳镜",
        "import_tariff": 6, "vat_rate": 13, "consumption_tax": 0
    },
    "奶粉": {
        "hs_code": "0402.2100", "name": "脂肪含量≤1.5%的固状乳及奶油",
        "confidence": 0.85, "reason": "奶粉通常为脱脂或低脂固状乳",
        "basis": "依据：0402.21条文——脂肪含量≤1.5%的固状乳及奶油",
        "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0
    },
    "不锈钢锅": {
        "hs_code": "7323.9300", "name": "不锈钢制厨房器具",
        "confidence": 0.90, "reason": "不锈钢制厨房用锅具",
        "basis": "依据：7323.93条文——不锈钢制厨房器具",
        "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0
    },
}


def _check_preset(description: str) -> dict:
    """检查是否命中常见商品预置表，命中返回预置结果，否则返回None"""
    desc = description.lower().strip()
    # 精确匹配优先
    if desc in PRESET_CODES:
        return PRESET_CODES[desc]
    # 包含匹配（按key长度降序，长key优先）
    for key in sorted(PRESET_CODES.keys(), key=len, reverse=True):
        if key in desc:
            return PRESET_CODES[key]
    return None


def _expand_keyword(kw: str) -> list:
    """扩展关键词：原词 + 同义词，去重保序。
    优化：优先匹配最长的同义词key，避免短词污染（如'笔记本电脑'匹配后不再匹配'电脑'）。"""
    expanded = [kw]
    # 按key长度降序排列，长key优先匹配
    sorted_keys = sorted(SYNONYMS.keys(), key=len, reverse=True)
    matched_keys = set()
    for key in sorted_keys:
        # 如果这个key已经被更长的key覆盖了，跳过
        if any(key in mk or mk in key for mk in matched_keys):
            continue
        if len(kw) <= 2:
            matched = (key == kw)
        else:
            matched = (key in kw or kw in key)
        if matched:
            matched_keys.add(key)
            for s in SYNONYMS[key]:
                if s not in expanded:
                    expanded.append(s)
    return expanded


def fuzzy_search(keyword: str, limit: int = 10) -> list:
    """中文模糊搜索：精确子串匹配优先，同义词扩展匹配，连续词匹配次之，单字匹配兜底，按相关度排序。
    AI 失效时作为降级搜索，保证小程序基本可用。"""
    kw = keyword.lower().strip()
    if not kw:
        return []

    # 同义词扩展：同时用原词和同义词搜索
    keywords = _expand_keyword(kw)

    scored = []
    for item in HS_CODES:
        name = _clean(item.get("name", ""))
        desc = _clean(item.get("description", ""))
        cat = item.get("category", "")
        hs4 = _get_hs4_desc(item.get("hs_code", ""))
        hs_code = item.get("hs_code", "")
        # 搜索文本包含HS编码，支持同义词直接映射到编码
        text = f"{name} {desc} {cat} {hs4} {hs_code}".lower()
        if not text.strip():
            continue

        best_score = 0.0
        for search_kw in keywords:
            # HS编码前缀匹配（8位精确给400分，4位品目给150分）
            if search_kw.replace(".", "").isdigit() and hs_code.startswith(search_kw):
                if len(search_kw.replace(".", "")) >= 8:
                    score = 400.0
                else:
                    score = 150.0
                if score > best_score:
                    best_score = score
                continue

            # 提取连续2字词
            bigrams = [search_kw[i:i + 2] for i in range(len(search_kw) - 1) if " " not in search_kw[i:i + 2]]

            # 1. 精确子串匹配（最高分）
            if search_kw in text:
                # 同义词精确匹配比原词精确匹配略低，但仍远高于其他
                base = 100.0 if search_kw == kw else 85.0
                score = base - text.index(search_kw) * 0.05
            else:
                # 2. 连续2字词匹配
                matched_bigrams = [b for b in bigrams if b in text]
                if matched_bigrams:
                    base = 30.0 if search_kw == kw else 22.0
                    score = base + len(matched_bigrams) * 15.0
                    for i in range(len(search_kw) - 2):
                        trigram = search_kw[i:i + 3]
                        if " " not in trigram and trigram in text:
                            score += 10.0
                else:
                    # 3. 单字匹配（兜底，大幅降权，要求匹配率高）
                    chars = [c for c in search_kw if not c.isspace()]
                    if not chars:
                        continue
                    unique_chars = set(chars)
                    matched = sum(1 for c in unique_chars if c in text)
                    ratio = matched / len(unique_chars)
                    if ratio < 0.7:  # 提高到70%，过滤更多噪音
                        continue
                    # 单字匹配大幅降权，同义词的单字匹配更低
                    base = 8.0 if search_kw == kw else 3.0
                    score = ratio * base

            if score > best_score:
                best_score = score

        if best_score > 0:
            scored.append((best_score, item))

    scored.sort(key=lambda x: x[0], reverse=True)

    # P0-1: HS编码层级过滤——同义词中含具体HS前缀时，优先返回同子目结果
    hs_prefixes = []
    for k in keywords:
        k_clean = k.replace(".", "")
        if k_clean.isdigit() and len(k_clean) >= 4:
            # 用前6位作为子目过滤前缀（如8471.3090 -> 847130），避免8位太精确导致匹配不足
            hs_prefixes.append(k_clean[:6])
    hs_prefixes = list(set(hs_prefixes))  # 去重
    if hs_prefixes and scored:
        # 先按前缀过滤
        prefix_matches = [(s, item) for s, item in scored
                          if any(item.get("hs_code", "").replace(".", "")[:6] == p for p in hs_prefixes)]
        # 前缀匹配≥2条就只用前缀结果，否则混合
        if len(prefix_matches) >= 2:
            scored = prefix_matches
        else:
            # 前缀匹配排前面，其余结果分数打5折
            non_prefix = [(s * 0.5, item) for s, item in scored
                           if not any(item.get("hs_code", "").replace(".", "")[:6] == p for p in hs_prefixes)]
            scored = prefix_matches + non_prefix
            scored.sort(key=lambda x: x[0], reverse=True)

    return [item for _, item in scored[:limit]]


# ========== 工具定义（LangChain Tool 格式） ==========

@tool
def search_hs_code(keyword: str, category: str = "") -> str:
    """根据商品描述关键词搜索HS Code（海关编码）。输入商品描述，返回匹配的HS Code、税率、监管条件。"""
    items = fuzzy_search(keyword, limit=10)
    if category:
        items = [i for i in items if category in i.get("category", "")]
    if not items:
        return json.dumps({"status": "not_found", "message": f"未找到与'{keyword}'相关的HS Code"}, ensure_ascii=False)
    results = []
    for item in items[:5]:
        base_name = _clean(item.get("name", ""))
        hs4 = _get_hs4_desc(item.get("hs_code", ""))
        display_name = f"{base_name}（{hs4}）" if hs4 and len(base_name) <= 4 else base_name
        results.append({
            "hs_code": item["hs_code"],
            "name": display_name,
            "category": item.get("category", ""),
            "description": _clean(item.get("description", "")),
            "import_tariff": item["import_tariff"],
            "vat_rate": item["vat_rate"],
            "consumption_tax": item["consumption_tax"],
            "supervision": item.get("supervision", "")
        })
    return json.dumps({"status": "success", "count": len(results), "results": results}, ensure_ascii=False)


@tool
def get_hs_detail(hs_code: str) -> str:
    """根据HS Code获取商品详细信息，包括税率、监管条件、归类依据。"""
    for item in HS_CODES:
        if item["hs_code"] == hs_code:
            comprehensive_rate = (1 + item["import_tariff"]/100) * (1 + item["vat_rate"]/100) * (1 + item["consumption_tax"]/100) - 1
            return json.dumps({
                "status": "success",
                "hs_code": item["hs_code"],
                "name": item["name"],
                "category": item["category"],
                "description": item["description"],
                "tax": {
                    "import_tariff": f"{item['import_tariff']}%",
                    "vat_rate": f"{item['vat_rate']}%",
                    "consumption_tax": f"{item['consumption_tax']}%",
                    "comprehensive_rate": f"{comprehensive_rate*100:.1f}%"
                },
                "supervision": item["supervision"],
                "classification_basis": item["basis"]
            }, ensure_ascii=False, indent=2)
    return json.dumps({"status": "not_found", "message": f"未找到HS Code '{hs_code}'"}, ensure_ascii=False)


@tool
def calculate_tax(hs_code: str, customs_value: float) -> str:
    """根据HS Code和完税价格计算进口税费（关税+增值税+消费税）。"""
    for item in HS_CODES:
        if item["hs_code"] == hs_code:
            tariff = customs_value * item["import_tariff"] / 100
            if item["consumption_tax"] > 0:
                consumption_base = (customs_value + tariff) / (1 - item["consumption_tax"]/100)
                consumption = consumption_base * item["consumption_tax"] / 100
            else:
                consumption = 0
            vat = (customs_value + tariff + consumption) * item["vat_rate"] / 100
            total = tariff + consumption + vat
            return json.dumps({
                "status": "success",
                "tax_breakdown": {
                    "import_tariff": round(tariff, 2),
                    "consumption_tax": round(consumption, 2),
                    "vat": round(vat, 2),
                    "total": round(total, 2)
                }
            }, ensure_ascii=False)
    return json.dumps({"status": "not_found", "message": f"未找到HS Code '{hs_code}'"}, ensure_ascii=False)


# ========== LLM + Tool Calling（不依赖 langchain.agents，避免numpy编译问题） ==========

SYSTEM_PROMPT = """你是一个专业的海关商品归类助手。用户会输入商品描述，你必须调用工具查询后给出HS Code推荐。

【强制规则】
1. 收到任何商品描述，必须先调用 search_hs_code 工具搜索，禁止直接回复
2. 搜索到结果后，可调用 get_hs_detail 获取详细信息
3. 最后输出纯JSON格式的推荐结果，不要任何解释文字、不要markdown代码块
4. 必须返回3-5个候选结果，按相关度从高到低排序，让用户自行确认
5. confidence字段反映确定度：非常确定0.9+，比较确定0.7-0.89，仅供参考0.5-0.69

【常见归类指引（搜索结果不明确时参考）】
- T恤/短袖/汗衫/背心 → 6109（针织T恤衫），棉制归6109.1000
- 笔记本电脑/手提电脑/便携式电脑 → 8471.3090（其他便携式自动数据处理设备），注意不是8471.3010平板电脑
- 平板电脑/ipad → 8471.3010
- 手机/智能手机 → 8517.1300
- 咖啡（未脱咖啡因）→ 0901.1100（已浸除咖啡碱指脱咖啡因咖啡，普通咖啡是未浸除）
- 蓝牙耳机/耳机 → 8518.3000
- 口红/唇膏 → 3304.1000（唇用化妆品）
- 水杯/杯子 → 7323（不锈钢）或6912（陶瓷）
- 奶粉/乳粉 → 0402
- 红酒/葡萄酒 → 2204
- 啤酒 → 2203

输出格式（纯JSON，3-5个候选）：
{"recommendations":[{"hs_code":"编码","name":"商品名称","confidence":0.9,"reason":"归类理由","tax":{"import_tariff":"0%","vat_rate":"13%","comprehensive_rate":"13.0%"}}],"disclaimer":"本结果仅供参考，实际归类以海关核定为准"}

注意：搜索不到就如实说recommendations为空，不要编造编码。"""

def _create_llm(model_name: str):
    """创建指定模型的LLM实例"""
    return ChatOpenAI(
        model=model_name,
        temperature=0.1,
        api_key=LLM_CONFIG["api_key"],
        base_url=LLM_CONFIG["base_url"],
        timeout=6,
        max_retries=0,
    )


def run_classifier(description: str) -> dict:
    """用 LLM + 工具调用实现商品归类，模型失败自动切换下一个免费模型"""
    global _model_index

    # 1. 精确缓存命中
    cached = get_exact(description)
    if cached:
        print(f"[classify] 精确缓存命中: {description[:30]}", flush=True)
        cached["from_cache"] = "exact"
        return cached

    # 2. 语义缓存命中
    cached, matched_key = get_semantic(description)
    if cached:
        print(f"[classify] 语义缓存命中: {description[:30]} ≈ {matched_key[:30]}", flush=True)
        cached["from_cache"] = "semantic"
        return cached

    tools = [search_hs_code, get_hs_detail, calculate_tax]
    messages = [
        ("system", SYSTEM_PROMPT),
        ("human", f"请查询以下商品的HS Code并输出JSON结果：{description}"),
    ]

    last_error = None
    # 最多尝试2个模型（CallContainer上限15秒，每个模型6秒，总12秒+网络）
    max_attempts = min(2, len(FREE_MODELS))
    for attempt in range(max_attempts):
        model_name = FREE_MODELS[(_model_index + attempt) % len(FREE_MODELS)]
        print(f"[classify] 尝试模型: {model_name} (第{attempt+1}次)", flush=True)
        try:
            llm = _create_llm(model_name)
            llm_with_tools = llm.bind_tools(tools)

            # 最多3轮工具调用
            for _ in range(3):
                response = llm_with_tools.invoke(messages)
                messages.append(response)

                if not response.tool_calls:
                    try:
                        result = json.loads(response.content)
                        # 成功，记录当前模型，写入缓存
                        _model_index = (_model_index + attempt) % len(FREE_MODELS)
                        print(f"[classify] 模型 {model_name} 成功返回 {len(result.get('recommendations',[]))} 条结果", flush=True)
                        cache_put(description, result)
                        return result
                    except json.JSONDecodeError:
                        print(f"[classify] 模型 {model_name} 返回非JSON: {response.content[:100]}", flush=True)
                        return {"status": "parse_error", "raw_output": response.content}

                for tool_call in response.tool_calls:
                    tool_name = tool_call["name"]
                    tool_args = tool_call["args"]
                    tool_id = tool_call["id"]
                    tool_map = {t.name: t for t in tools}
                    if tool_name in tool_map:
                        try:
                            tool_result = tool_map[tool_name].invoke(tool_args)
                        except Exception as e:
                            tool_result = json.dumps({"error": str(e)}, ensure_ascii=False)
                    else:
                        tool_result = json.dumps({"error": f"Unknown tool: {tool_name}"}, ensure_ascii=False)
                    messages.append(ToolMessage(content=tool_result, tool_call_id=tool_id))

            # 超过3轮，强制返回
            final_response = llm.invoke(messages)
            try:
                result = json.loads(final_response.content)
                _model_index = (_model_index + attempt) % len(FREE_MODELS)
                cache_put(description, result)
                return result
            except json.JSONDecodeError:
                return {"status": "max_iterations", "raw_output": final_response.content}

        except Exception as e:
            last_error = e
            print(f"[classify] 模型 {model_name} 调用失败: {type(e).__name__}: {str(e)[:200]}", flush=True)
            # 模型调用失败（额度用完/429/网络错误），切换下一个模型
            continue

    # 所有模型都失败
    print(f"[classify] 所有模型均失败，最后错误: {last_error}", flush=True)
    raise RuntimeError(f"所有模型均调用失败，最后错误: {last_error}")


# ========== API 接口 ==========

class ClassifyRequest(BaseModel):
    description: str
    category: Optional[str] = ""


class ClassifyResponse(BaseModel):
    status: str
    recommendations: list
    disclaimer: str


@app.get("/")
def root():
    return {"status": "ok", "service": "税则通", "version": "1.1.0", "cache": cache_stats()}


@app.get("/api/cache/stats")
def cache_stats_endpoint():
    """缓存统计接口"""
    return cache_stats()


def _format_search_results(items: list, description: str) -> list:
    """将 fuzzy_search 原始结果格式化为前端可展示的结构"""
    results = []
    for idx, item in enumerate(items[:5]):
        base_name = _clean(item.get("name", ""))
        hs4 = _get_hs4_desc(item.get("hs_code", ""))
        display_name = f"{base_name}（{hs4}）" if hs4 and len(base_name) <= 4 else base_name
        desc = _clean(item.get("description", ""))
        conf = round(0.9 - idx * 0.08, 2)  # 第一名0.9，依次递减
        comprehensive = ((1 + item["import_tariff"]/100) * (1 + item["vat_rate"]/100) - 1) * 100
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
                "import_tariff": f"{item['import_tariff']}%",
                "vat_rate": f"{item['vat_rate']}%",
                "comprehensive_rate": f"{comprehensive:.1f}%"
            }
        })
    return results


@app.post("/api/classify")
def classify(request: ClassifyRequest):
    """商品归类接口（默认本地搜索，稳定可靠）：输入商品描述，返回HS Code候选"""
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")

    # P1-1: 先查常见商品预置表，命中直接返回
    preset = _check_preset(request.description)
    if preset:
        comprehensive = ((1 + preset["import_tariff"]/100) * (1 + preset["vat_rate"]/100) * (1 + preset["consumption_tax"]/100) - 1) * 100
        return {
            "status": "success",
            "mode": "preset",
            "recommendations": [{
                "hs_code": preset["hs_code"],
                "name": preset["name"],
                "confidence": preset["confidence"],
                "reason": preset["reason"],
                "basis": preset["basis"],
                "tax": {
                    "import_tariff": f"{preset['import_tariff']}%",
                    "vat_rate": f"{preset['vat_rate']}%",
                    "comprehensive_rate": f"{comprehensive:.1f}%"
                }
            }],
            "disclaimer": "本结果基于常见商品预置归类，仅供参考，实际归类以海关核定为准。"
        }

    items = fuzzy_search(request.description, limit=8)
    results = _format_search_results(items, request.description)

    if results:
        return {
            "status": "success",
            "mode": "search",
            "recommendations": results,
            "disclaimer": "本结果基于税则数据库关键词匹配，仅供参考，实际归类以海关核定为准。可点击下方'AI智能归类'获取更精准推荐。"
        }
    else:
        return {
            "status": "not_found",
            "mode": "search",
            "recommendations": [],
            "disclaimer": "未在税则数据库中找到匹配商品，建议尝试更通用的关键词，或使用'AI智能归类'功能。",
            "feedback": {
                "email": "contact@example.com",
                "message": "请将您查询的商品名称发送到上述邮箱，我们会尽快补充数据。"
            }
        }


@app.post("/api/classify/ai")
def classify_ai(request: ClassifyRequest):
    """AI智能归类接口（可选增强）：LLM + 工具调用，返回更精准的多候选结果"""
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")

    try:
        result = run_classifier(request.description)
        result["mode"] = "ai"
        if "status" not in result:
            result["status"] = "success"
        return result
    except Exception as e:
        # AI失败时返回本地搜索结果作为兜底
        print(f"[classify_ai] AI失败，降级本地搜索: {e}", flush=True)
        items = fuzzy_search(request.description, limit=8)
        results = _format_search_results(items, request.description)
        return {
            "status": "ai_unavailable" if results else "not_found",
            "mode": "ai_fallback",
            "recommendations": results,
            "disclaimer": "AI智能归类暂时不可用，以下为税则数据库匹配结果，仅供参考。"
        }


@app.get("/api/hs/{hs_code}")
def get_hs(hs_code: str):
    """根据 HS Code 查询详细信息"""
    for item in HS_CODES:
        if item["hs_code"] == hs_code:
            return item
    raise HTTPException(status_code=404, detail="未找到该HS Code")


@app.get("/api/categories")
def get_categories():
    """获取商品类别列表"""
    categories = list(set(item["category"] for item in HS_CODES))
    return {"categories": sorted(categories)}


if __name__ == "__main__":
    import uvicorn
    uvicorn.run(app, host="0.0.0.0", port=8000)
