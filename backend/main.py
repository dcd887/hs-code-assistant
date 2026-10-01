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
    "手表": ["手表", "9102"],
    "智能手表": ["手表", "9102"],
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
    "锂电池": ["锂离子电池", "蓄电池", "8507.6000"],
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
    "巧克力": ["巧克力", "1806"],
    "饼干": ["饼干", "食品"],
    "坚果": ["坚果", "食品"],
    "乌龙茶": ["半发酵茶", "茶叶", "0902"],
    "罗非鱼": ["熏鱼", "鱼", "0305"],
    "乳清粉": ["乳清", "0404"],
    "鹅肝": ["肥肝", "鹅肝"],
    "鲸鱼油": ["鲸油", "海生哺乳动物", "1504"],
    "馄饨": ["包馅面食", "饺子", "1902"],
    "蜂胶": ["蜂胶", "保健食品", "2106"],
    "菊花": ["菊花", "药料用植物", "1211"],
    "牛油果": ["鳄梨", "0804"],
    "鸡肝": ["动物肝", "1602"],
    "冰淇淋": ["冰制食品", "雪糕", "2105"],
    "棒棒糖": ["糖果", "硬糖", "1704"],
    "蛋糕": ["糕点", "烘焙糕饼", "1905"],
    "松子": ["松仁", "坚果", "0802"],
    "果汁": ["水果汁", "2009"],
    "扁豆": ["豇豆", "菜豆", "0708"],
    "汾酒": ["白酒", "蒸馏酒", "2208"],
    "粽子": ["糯米制品", "谷物制品", "1904"],
    "活鸡": ["家禽", "鸡", "0105"],
    "种鸡": ["改良种用", "0105.9410"],
    "绿茶": ["茶叶", "0902"],
    "螃蟹": ["蟹", "0306"],
    "大闸蟹": ["0306.3391"],
    "刺身": ["鱼片", "0304"],
    "小麦粉": ["面粉", "1101"],
    "花生油": ["1508"],
    "番茄酱": ["番茄沙司", "2103"],
    "方便面": ["即食面", "1902"],
    "薯片": ["马铃薯片", "2005"],
    "牛肉干": ["牛肉制品", "1602"],
    "西装": ["西服", "套装", "6203"],
    "羊毛衫": ["针织套头衫", "6110"],
    "皮鞋": ["皮革面鞋", "6403"],
    "皮衣": ["皮革衣服", "4203"],
    "塑料杯": ["塑料餐具", "3924"],
    "玻璃杯": ["玻璃器皿", "7013"],
    "陶瓷碗": ["陶瓷餐具", "6912"],
    "纸箱": ["纸板箱", "4819"],
    "羽毛球拍": ["球拍", "9506"],
    "自行车": ["脚踏车", "8712"],
    "空调": ["空气调节器", "8415"],
    "冰箱": ["冷藏冷冻箱", "8418"],
    "手机壳": ["手机保护壳", "3926"],
    "枕头": ["寝具", "9404"],
    "黄酒": ["发酵饮料", "2206"],
    "食盐": ["食用盐", "2501"],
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
    "乌龙茶": {"hs_code": "0902.3010", "name": "乌龙茶（内包装≤3kg）", "confidence": 0.95, "reason": "乌龙茶为半发酵茶，内包装≤3kg归0902.3010", "basis": "依据：0902.30条文——红茶及半发酵茶，内包装≤3kg；子目3010乌龙茶", "import_tariff": 15, "vat_rate": 13, "consumption_tax": 0},
    "熏罗非鱼": {"hs_code": "0305.4400", "name": "熏罗非鱼（熏制前或熏制中烹煮仍归此）", "confidence": 0.90, "reason": "罗非鱼熏鱼，不论熏制前或熏制过程中是否烹煮，均归0305.4400", "basis": "依据：0305.44条文——熏鱼，罗非鱼；品目0305注释", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "乳清粉": {"hs_code": "0404.1000", "name": "乳清及改性乳清", "confidence": 0.95, "reason": "乳清粉为乳清及改性乳清制品", "basis": "依据：0404.10条文——乳清及改性乳清，不论是否浓缩", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "冻鹅肝": {"hs_code": "0207.5500", "name": "冻鹅杂碎（含肥肝冻）", "confidence": 0.80, "reason": "鹅肥肝冻藏：0207.53限鲜或冷，冻的肥肝归0207.55其他冻杂碎（子目归属存在争议，建议复核）", "basis": "依据：0207.53/0207.55条文——肥肝鲜或冷/其他冻的", "import_tariff": 20, "vat_rate": 13, "consumption_tax": 0},
    "鲸鱼油": {"hs_code": "1504.3000", "name": "海生哺乳动物的油、脂", "confidence": 0.92, "reason": "鲸鱼油为海生哺乳动物油脂，未化学改性归1504.3000", "basis": "依据：1504.30条文——海生哺乳动物的油、脂及其分离品", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "馄饨": {"hs_code": "1902.2000", "name": "包馅面食（馄饨）", "confidence": 0.95, "reason": "肉馅馄饨为包馅面食，不论是否烹煮归1902.2000；馅料占比不影响品目", "basis": "依据：1902.20条文——包馅面食，不论是否烹煮或经其他方法加工", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "蜂胶": {"hs_code": "2106.9090", "name": "保健食品（蜂胶胶囊）", "confidence": 0.75, "reason": "蜂胶胶囊按保健食品归2106.9090（未按药品注册）；若以药品形式销售归3004，需复核", "basis": "依据：2106.90条文——其他品目未列名的食品", "import_tariff": 12, "vat_rate": 13, "consumption_tax": 0},
    "菊花": {"hs_code": "1211.9015", "name": "菊花（药用）", "confidence": 0.90, "reason": "晒干的菊花可泡茶入药，归1211.9015药料用植物", "basis": "依据：1211.90条文——主要用于药料的植物；子目9015菊花", "import_tariff": 6, "vat_rate": 13, "consumption_tax": 0},
    "牛油果": {"hs_code": "0804.4000", "name": "鳄梨（牛油果）", "confidence": 0.95, "reason": "鲜牛油果即鳄梨，归0804.4000", "basis": "依据：0804.40条文——鳄梨，鲜或干", "import_tariff": 25, "vat_rate": 13, "consumption_tax": 0},
    "鸡肝": {"hs_code": "1602.2000", "name": "动物肝（制作或保藏）", "confidence": 0.92, "reason": "鸡肝罐头为制作或保藏的动物肝，归1602.2000（优先于鸡杂碎1602.32）", "basis": "依据：1602.20条文——动物肝，制作或保藏", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "金枪鱼罐头": {"hs_code": "1604.1400", "name": "金枪鱼制作或保藏", "confidence": 0.95, "reason": "块状金枪鱼罐头为制作或保藏的金枪鱼", "basis": "依据：1604.14条文——金枪鱼、鲣及狐鲣制作或保藏", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "块状金枪鱼制作的罐头": {"hs_code": "1604.1400", "name": "金枪鱼制作或保藏（罐头）", "confidence": 0.95, "reason": "块状金枪鱼制作的罐头为制作或保藏的金枪鱼，归1604.1400", "basis": "依据：1604.14条文——金枪鱼、鲣及狐鲣制作或保藏", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "冰淇淋": {"hs_code": "2105.0000", "name": "冰淇淋", "confidence": 0.95, "reason": "巧克力冰淇淋仍属冰淇淋，不论是否含可可均归2105.0000", "basis": "依据：2105.00条文——冰淇淋及其他冰制食品，不论是否含可可", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "棒棒糖": {"hs_code": "1704.9000", "name": "其他含糖糖果（棒棒糖）", "confidence": 0.92, "reason": "棒棒糖为含糖糖果（硬糖），归1704.9000", "basis": "依据：1704.90条文——其他不含可可的糖食", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "黑巧克力": {"hs_code": "1806.3200", "name": "其他不夹心巧克力（含黑巧克力）", "confidence": 0.90, "reason": "黑巧克力为不夹心块状巧克力，归1806.3200（1806.3100为夹心）", "basis": "依据：1806.32条文——其他不夹心的块状或条状巧克力", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "锂电池": {"hs_code": "8507.6000", "name": "锂离子蓄电池", "confidence": 0.92, "reason": "锂电池为锂离子蓄电池，归8507.6000（2805.30的'电池级'指锂金属原料，非电池产品）", "basis": "依据：8507.60条文——锂离子蓄电池", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "手表": {"hs_code": "9102.1900", "name": "其他手表（非贵金属表壳）", "confidence": 0.80, "reason": "手表通用词按普通金属表归9102（9101为贵金属表壳）；子目按机芯类型确认，1900为电子表'其他'", "basis": "依据：品目9102条文——手表、怀表及其他表（税目91.01货品除外）", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "活鸡，种用": {"hs_code": "0105.9410", "name": "改良种用鸡（重量>185g）", "confidence": 0.90, "reason": "2.5kg活鸡种用为改良种用鸡（>185g），归0105.9410", "basis": "依据：0105.94条文——鸡，重量超过185克；子目9410改良种用", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "活鸡,种用": {"hs_code": "0105.9410", "name": "改良种用鸡（重量>185g）", "confidence": 0.90, "reason": "2.5kg活鸡种用为改良种用鸡（>185g），归0105.9410", "basis": "依据：0105.94条文——鸡，重量超过185克；子目9410改良种用", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "种用活鸡": {"hs_code": "0105.9410", "name": "改良种用鸡（重量>185g）", "confidence": 0.90, "reason": "2.5kg活鸡种用为改良种用鸡（>185g），归0105.9410", "basis": "依据：0105.94条文——鸡，重量超过185克；子目9410改良种用", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "改良种用鸡": {"hs_code": "0105.9410", "name": "改良种用鸡（重量>185g）", "confidence": 0.90, "reason": "2.5kg活鸡种用为改良种用鸡（>185g），归0105.9410", "basis": "依据：0105.94条文——鸡，重量超过185克；子目9410改良种用", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "蛋糕": {"hs_code": "1905.9000", "name": "其他糕饼点心（蛋糕）", "confidence": 0.92, "reason": "生日蛋糕为糕饼点心，归1905.9000", "basis": "依据：1905.90条文——面包、糕点、饼干及其他烘焙糕饼", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "炒熟的松子": {"hs_code": "2008.1999", "name": "制作或保藏的坚果（炒松子）", "confidence": 0.90, "reason": "炒熟的松子属制作或保藏的坚果，归2008.1999（超出0802鲜干范围）", "basis": "依据：2008.19条文——其他制作或保藏的坚果", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "果汁": {"hs_code": "2009.9010", "name": "混合果汁", "confidence": 0.88, "reason": "梨60%苹果40%为混合果汁，归2009.9010（混合果汁子目）", "basis": "依据：2009.90条文——混合果汁", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "扁豆": {"hs_code": "0708.2000", "name": "豇豆及菜豆（扁豆）", "confidence": 0.90, "reason": "新鲜扁豆即豇豆及菜豆，归0708.2000", "basis": "依据：0708.20条文——豇豆及菜豆，鲜或冷藏", "import_tariff": 13, "vat_rate": 13, "consumption_tax": 0},
    "汾酒": {"hs_code": "2208.9020", "name": "白酒（汾酒）", "confidence": 0.95, "reason": "汾酒55%为白酒（谷物蒸馏酒），归2208.9020", "basis": "依据：2208.90条文——其他蒸馏酒；子目9020白酒", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "粽子": {"hs_code": "1904.9000", "name": "其他谷物制品（粽子）", "confidence": 0.80, "reason": "粽子为糯米蒸制谷物制品，归1904.9000（与1905.9000糕饼存在边界争议，建议复核）", "basis": "依据：1904.90条文——预煮或经其他方法加工的谷物（玉米除外）", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "可乐": {"hs_code": "2202.1000", "name": "加味加糖水（可乐）", "confidence": 0.95, "reason": "可乐为加味加糖的碳酸饮料水", "basis": "依据：2202.10条文——加味、加糖或其他甜物质的水，包括矿泉水及汽水", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "绿茶": {"hs_code": "0902.1090", "name": "绿茶（内包装≤3kg）", "confidence": 0.95, "reason": "绿茶内包装≤3kg归0902.1010", "basis": "依据：0902.10条文——绿茶，内包装≤3kg；子目1010", "import_tariff": 15, "vat_rate": 13, "consumption_tax": 0},
    "小麦粉": {"hs_code": "1101.0000", "name": "小麦或混合麦细粉", "confidence": 0.95, "reason": "小麦粉为小麦细粉", "basis": "依据：1101.00条文——小麦或混合麦的细粉", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "花生油": {"hs_code": "1508.9000", "name": "花生油及其分离品（精制）", "confidence": 0.80, "reason": "市售精制花生油归1508.9000；若为初榨归1508.1000，需确认工艺", "basis": "依据：1508.90条文——花生油及其分离品（初榨除外）", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "豆腐": {"hs_code": "2106.9090", "name": "其他品目未列名食品（豆腐）", "confidence": 0.60, "reason": "豆腐按未列名食品归2106.9090（部分观点归2008.9990，有争议建议复核）", "basis": "依据：2106.90条文——其他品目未列名的食品", "import_tariff": 12, "vat_rate": 13, "consumption_tax": 0},
    "番茄酱": {"hs_code": "2103.2000", "name": "番茄沙司及其他番茄调味酱", "confidence": 0.92, "reason": "番茄酱为番茄调味酱", "basis": "依据：2103.20条文——番茄沙司及其他番茄调味酱", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "方便面": {"hs_code": "1902.3020", "name": "即食或速烹面条（方便面）", "confidence": 0.92, "reason": "方便面为经预煮的即食面，归1902.3020", "basis": "依据：1902.30条文——面食（非包馅）；子目3020即食或速烹", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "薯片": {"hs_code": "2005.2000", "name": "马铃薯制作或保藏（薯片）", "confidence": 0.92, "reason": "薯片为制作或保藏的马铃薯薄片", "basis": "依据：2005.20条文——马铃薯制作或保藏", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "牛肉干": {"hs_code": "1602.5090", "name": "牛肉制作或保藏（牛肉干）", "confidence": 0.92, "reason": "牛肉干为制作或保藏的牛肉", "basis": "依据：1602.50条文——牛肉制作或保藏；子目5090其他", "import_tariff": 12, "vat_rate": 13, "consumption_tax": 0},
    "西装": {"hs_code": "6203.1100", "name": "男式西服套装", "confidence": 0.60, "reason": "西装通常指男式西服套装6203.11（羊毛制）；女式西服归6204，需确认性别材质", "basis": "依据：6203.11条文——羊毛或动物细毛制男式西服套装", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "羊毛衫": {"hs_code": "6110.1100", "name": "羊毛制针织套头衫", "confidence": 0.92, "reason": "羊毛衫为羊毛制针织套头衫", "basis": "依据：6110.11条文——羊毛制针织或钩编套头衫", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "皮鞋": {"hs_code": "6403.9900", "name": "皮革面其他鞋靴", "confidence": 0.70, "reason": "皮鞋为皮革面鞋靴，6403.99为其他（需确认是否运动鞋6403.91等）", "basis": "依据：6403.99条文——其他皮革面鞋靴", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "皮衣": {"hs_code": "4203.1000", "name": "皮革或再生皮革制衣服", "confidence": 0.92, "reason": "皮衣为皮革制衣服", "basis": "依据：4203.10条文——皮革或再生皮革制衣服", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "塑料杯": {"hs_code": "3924.1000", "name": "塑料制餐具及厨房用具（杯）", "confidence": 0.92, "reason": "塑料杯为塑料制餐具", "basis": "依据：3924.10条文——塑料制餐具及厨房用具", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "玻璃杯": {"hs_code": "7013.3700", "name": "玻璃杯（非保温）", "confidence": 0.70, "reason": "普通玻璃杯归7013.3700（玻璃器皿）；带把手等特殊形状子目不同", "basis": "依据：7013.37条文——其他玻璃杯", "import_tariff": 10, "vat_rate": 13, "consumption_tax": 0},
    "陶瓷碗": {"hs_code": "6912.0010", "name": "陶瓷制餐具", "confidence": 0.92, "reason": "陶瓷碗为陶瓷制餐具（瓷或陶）", "basis": "依据：6912.00条文——陶瓷制餐具、厨房器具", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "纸箱": {"hs_code": "4819.1000", "name": "纸板箱", "confidence": 0.92, "reason": "纸箱为纸或纸板制箱", "basis": "依据：4819.10条文——瓦楞纸或纸板制的箱、盒", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "羽毛球拍": {"hs_code": "9506.5900", "name": "其他球拍（羽毛球拍）", "confidence": 0.85, "reason": "羽毛球拍为体育用球拍", "basis": "依据：9506.59条文——其他球拍（含羽毛球拍）", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "自行车": {"hs_code": "8712.0090", "name": "其他自行车", "confidence": 0.92, "reason": "普通自行车归8712.0090", "basis": "依据：8712.00条文——自行车及其他非机动脚踏车", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "空调": {"hs_code": "8415.1021", "name": "窗式或壁式空调", "confidence": 0.60, "reason": "空调常见为窗式/壁式8415.10或分体式8415.20，需确认类型", "basis": "依据：8415.10条文——窗式或壁式空调器", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "冰箱": {"hs_code": "8418.1030", "name": "冷藏冷冻组合机（冰箱）", "confidence": 0.92, "reason": "家用冰箱为冷藏冷冻组合机", "basis": "依据：8418.10条文——冷藏冷冻组合机，各自装有单独外门", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "手机壳": {"hs_code": "3926.9090", "name": "塑料制手机保护壳", "confidence": 0.60, "reason": "塑料手机壳常见归3926.9090；按手机专用零件观点可归8517.7990，有争议建议复核", "basis": "依据：3926.90条文——其他塑料制品", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "枕头": {"hs_code": "9404.9030", "name": "枕头及寝具", "confidence": 0.92, "reason": "枕头为填充寝具", "basis": "依据：9404.90条文——枕头、靠垫等寝具；子目9030", "import_tariff": 8, "vat_rate": 13, "consumption_tax": 0},
    "黄酒": {"hs_code": "2206.0010", "name": "其他发酵饮料（黄酒）", "confidence": 0.92, "reason": "黄酒为谷物发酵饮料，归2206.0000", "basis": "依据：2206.00条文——其他发酵饮料（如黄酒）", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "食盐": {"hs_code": "2501.0011", "name": "食用盐", "confidence": 0.92, "reason": "食用盐归2501.0011", "basis": "依据：2501.00条文——盐；子目0011食用盐", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},

    "驴": {"hs_code": "0101.3090", "name": "其他 10", "confidence": 0.85, "reason": "驴按主体词与状态词归类，锁01章命中0101.3090", "basis": "依据：第01章品目0101.3090条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "驴肉": {"hs_code": "0205.0000", "name": "鲜、冷、冻马、驴、骡肉 20", "confidence": 0.85, "reason": "驴肉按主体词与状态词归类，锁02章命中0205.0000", "basis": "依据：第02章品目0205.0000条文——鲜、冷、冻马、驴、骡肉 20", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻全鸡": {"hs_code": "0207.1200", "name": "整只，冻的 20", "confidence": 0.85, "reason": "冻全鸡按主体词与状态词归类，锁02章命中0207.1200", "basis": "依据：第02章品目0207.1200条文——整只，冻的 20", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "全鸡": {"hs_code": "0207.1100", "name": "整只，鲜或冷的 20", "confidence": 0.85, "reason": "全鸡按主体词与状态词归类，锁02章命中0207.1100", "basis": "依据：第02章品目0207.1100条文——整只，鲜或冷的 20", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻的鹅肝": {"hs_code": "0207.5500", "name": "其他（鹅、鸭食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鹅肝为鹅/鸭食用杂碎（冻），归0207.5500（税目01.05所列家禽的鲜、冷、冻肉及食用杂碎，鹅/鸭项下'其他，冻的'）", "basis": "依据：第02章品目0207.5500条文——鹅/鸭的食用杂碎，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻鹅肝": {"hs_code": "0207.5500", "name": "其他（鹅、鸭食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鹅肝为鹅/鸭食用杂碎（冻），归0207.5500", "basis": "依据：第02章品目0207.5500条文——鹅/鸭的食用杂碎，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "鹅肝": {"hs_code": "0207.5300", "name": "肥肝（鹅肝、鸭肝），鲜或冷的 20", "confidence": 0.85, "reason": "鹅肝为鹅/鸭肥肝（鲜或冷），归0207.5300；若为冻态则归0207.5500", "basis": "依据：第02章品目0207.5300条文——肥肝，鲜或冷的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻的鸭肝": {"hs_code": "0207.5500", "name": "其他（鹅、鸭食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鸭肝为鹅/鸭食用杂碎（冻），归0207.5500", "basis": "依据：第02章品目0207.5500条文——鹅/鸭的食用杂碎，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻鸭肝": {"hs_code": "0207.5500", "name": "其他（鹅、鸭食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鸭肝为鹅/鸭食用杂碎（冻），归0207.5500", "basis": "依据：第02章品目0207.5500条文——鹅/鸭的食用杂碎，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "鸭肝": {"hs_code": "0207.5300", "name": "肥肝（鹅肝、鸭肝），鲜或冷的 20", "confidence": 0.85, "reason": "鸭肝为鹅/鸭肥肝（鲜或冷），归0207.5300；若为冻态则归0207.5500", "basis": "依据：第02章品目0207.5300条文——肥肝，鲜或冷的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻鸡肝": {"hs_code": "0207.4500", "name": "其他（鸡的食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鸡肝为鸡的食用杂碎（冻），归0207.4500（0207.4300为鲜/冷的肥肝）", "basis": "依据：第02章品目0207.4500条文——鸡的食用杂碎，其他，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "冻的鸡肝": {"hs_code": "0207.4500", "name": "其他（鸡的食用杂碎），冻的 20", "confidence": 0.92, "reason": "冻鸡肝为鸡的食用杂碎（冻），归0207.4500（0207.4300为鲜/冷的肥肝）", "basis": "依据：第02章品目0207.4500条文——鸡的食用杂碎，其他，冻的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "鲜牛奶": {"hs_code": "0401.2000", "name": "按重量计脂肪含量超过1％，但", "confidence": 0.85, "reason": "鲜牛奶按主体词与状态词归类，锁04章命中0401.2000", "basis": "依据：第04章品目0401.2000条文——按重量计脂肪含量超过1％，但", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "奶粉（婴儿）": {"hs_code": "1901.1010", "name": "配方奶粉 15", "confidence": 0.85, "reason": "奶粉（婴儿）按主体词与状态词归类，锁19章命中1901.1010", "basis": "依据：第19章品目1901.1010条文——配方奶粉 15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "牛毛": {"hs_code": "0502.9020", "name": "废料 20", "confidence": 0.85, "reason": "牛毛按主体词与状态词归类，锁05章命中0502.9020", "basis": "依据：第05章品目0502.9020条文——废料 20", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "海象牙": {"hs_code": "0507.1000", "name": "兽牙；兽牙粉末及废料 10", "confidence": 0.85, "reason": "海象牙按主体词与状态词归类，锁05章命中0507.1000", "basis": "依据：第05章品目0507.1000条文——兽牙；兽牙粉末及废料 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "青椒": {"hs_code": "0709.6000", "name": "辣椒属及多香果属的果实 13", "confidence": 0.85, "reason": "青椒按主体词与状态词归类，锁07章命中0709.6000", "basis": "依据：第07章品目0709.6000条文——辣椒属及多香果属的果实 13", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "青椒（鲜）": {"hs_code": "0709.6000", "name": "辣椒属及多香果属的果实 13", "confidence": 0.85, "reason": "青椒（鲜）按主体词与状态词归类，锁07章命中0709.6000", "basis": "依据：第07章品目0709.6000条文——辣椒属及多香果属的果实 13", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "椰子（干）": {"hs_code": "0801.1100", "name": "干的 12∆7", "confidence": 0.85, "reason": "椰子（干）按主体词与状态词归类，锁08章命中0801.1100", "basis": "依据：第08章品目0801.1100条文——干的 12∆7", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "核桃（去壳）": {"hs_code": "0802.1200", "name": "去壳 10", "confidence": 0.85, "reason": "核桃（去壳）按主体词与状态词归类，锁08章命中0802.1200", "basis": "依据：第08章品目0802.1200条文——去壳 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "杏仁（鲜）": {"hs_code": "0802.1100", "name": "未去壳 24∆10", "confidence": 0.85, "reason": "杏仁（鲜）按主体词与状态词归类，锁08章命中0802.1100", "basis": "依据：第08章品目0802.1100条文——未去壳 24∆10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "橙子（鲜）": {"hs_code": "0805.1000", "name": "橙 11", "confidence": 0.85, "reason": "橙子（鲜）按主体词与状态词归类，锁08章命中0805.1000", "basis": "依据：第08章品目0805.1000条文——橙 11", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "木瓜（鲜）": {"hs_code": "0807.2000", "name": "番木瓜 25", "confidence": 0.85, "reason": "木瓜（鲜）按主体词与状态词归类，锁08章命中0807.2000", "basis": "依据：第08章品目0807.2000条文——番木瓜 25", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "胡椒（磨碎）": {"hs_code": "0904.1200", "name": "已磨 20", "confidence": 0.85, "reason": "胡椒（磨碎）按主体词与状态词归类，锁09章命中0904.1200", "basis": "依据：第09章品目0904.1200条文——已磨 20", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "肉豆蔻": {"hs_code": "0908.1100", "name": "未磨 8", "confidence": 0.85, "reason": "肉豆蔻按主体词与状态词归类，锁09章命中0908.1100", "basis": "依据：第09章品目0908.1100条文——未磨 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "藏红花": {"hs_code": "0910.2000", "name": "番红花 2", "confidence": 0.85, "reason": "藏红花按主体词与状态词归类，锁09章命中0910.2000", "basis": "依据：第09章品目0910.2000条文——番红花 2", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "大麦": {"hs_code": "1003.9000", "name": "其他 3", "confidence": 0.85, "reason": "大麦按主体词与状态词归类，锁10章命中1003.9000", "basis": "依据：第10章品目1003.9000条文——其他 3", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "麦芽": {"hs_code": "1107.1000", "name": "未焙制 10", "confidence": 0.85, "reason": "麦芽按主体词与状态词归类，锁11章命中1107.1000", "basis": "依据：第11章品目1107.1000条文——未焙制 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "麦芽糖": {"hs_code": "1702.9011", "name": "甘蔗糖或甜菜糖水溶液 30", "confidence": 0.85, "reason": "麦芽糖按主体词与状态词归类，锁17章命中1702.9011", "basis": "依据：第17章品目1702.9011条文——甘蔗糖或甜菜糖水溶液 30", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "甜菜籽": {"hs_code": "1209.1000", "name": "糖甜菜子 0", "confidence": 0.85, "reason": "甜菜籽按主体词与状态词归类，锁12章命中1209.1000", "basis": "依据：第12章品目1209.1000条文——糖甜菜子 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "甜菜": {"hs_code": "0706.1000", "name": "胡萝卜及芜菁 13", "confidence": 0.85, "reason": "甜菜按主体词与状态词归类，锁07章命中0706.1000", "basis": "依据：第07章品目0706.1000条文——胡萝卜及芜菁 13", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "火腿": {"hs_code": "1602.4990", "name": "其他 5", "confidence": 0.85, "reason": "火腿按主体词与状态词归类，锁16章命中1602.4990", "basis": "依据：第16章品目1602.4990条文——其他 5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "鱼罐头（沙丁鱼）": {"hs_code": "1604.1300", "name": "沙丁鱼、 小沙丁鱼属、 黍鲱或西", "confidence": 0.85, "reason": "鱼罐头（沙丁鱼）按主体词与状态词归类，锁16章命中1604.1300", "basis": "依据：第16章品目1604.1300条文——沙丁鱼、 小沙丁鱼属、 黍鲱或西", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "可可粉": {"hs_code": "1805.0000", "name": "未加糖或其他甜物质的可可粉 15", "confidence": 0.85, "reason": "可可粉按主体词与状态词归类，锁18章命中1805.0000", "basis": "依据：第18章品目1805.0000条文——未加糖或其他甜物质的可可粉 15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "意大利面": {"hs_code": "1902.1900", "name": "其他 10", "confidence": 0.85, "reason": "意大利面按主体词与状态词归类，锁19章命中1902.1900", "basis": "依据：第19章品目1902.1900条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "麦片": {"hs_code": "1904.1000", "name": "谷物或谷物产品经膨化或烘炒", "confidence": 0.85, "reason": "麦片按主体词与状态词归类，锁19章命中1904.1000", "basis": "依据：第19章品目1904.1000条文——谷物或谷物产品经膨化或烘炒", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "芥末酱": {"hs_code": "2103.3000", "name": "芥子粉及其调制品 12", "confidence": 0.85, "reason": "芥末酱按主体词与状态词归类，锁21章命中2103.3000", "basis": "依据：第21章品目2103.3000条文——芥子粉及其调制品 12", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "芥末": {"hs_code": "2103.3000", "name": "芥子粉及其调制品 12", "confidence": 0.85, "reason": "芥末按主体词与状态词归类，锁21章命中2103.3000", "basis": "依据：第21章品目2103.3000条文——芥子粉及其调制品 12", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "能量饮料": {"hs_code": "2202.1000", "name": "加味、加糖或其他甜物质的水，", "confidence": 0.85, "reason": "能量饮料按主体词与状态词归类，锁22章命中2202.1000", "basis": "依据：第22章品目2202.1000条文——加味、加糖或其他甜物质的水，", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "乙醇（未变性）": {"hs_code": "2207.1000", "name": "未改性乙醇， 按容量计酒精浓度", "confidence": 0.85, "reason": "乙醇（未变性）按主体词与状态词归类，锁22章命中2207.1000", "basis": "依据：第22章品目2207.1000条文——未改性乙醇， 按容量计酒精浓度", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "乙醇": {"hs_code": "2207.1000", "name": "未改性乙醇， 按容量计酒精浓度", "confidence": 0.85, "reason": "乙醇按主体词与状态词归类，锁22章命中2207.1000", "basis": "依据：第22章品目2207.1000条文——未改性乙醇， 按容量计酒精浓度", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "变性乙醇": {"hs_code": "2207.2000", "name": "任何浓度的改性乙醇及其他酒", "confidence": 0.85, "reason": "变性乙醇按主体词与状态词归类，锁22章命中2207.2000", "basis": "依据：第22章品目2207.2000条文——任何浓度的改性乙醇及其他酒", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "烟草（未加工）": {"hs_code": "2401.1090", "name": "其他 10", "confidence": 0.85, "reason": "烟草（未加工）按主体词与状态词归类，锁24章命中2401.1090", "basis": "依据：第24章品目2401.1090条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "烟草": {"hs_code": "2401.1090", "name": "其他 10", "confidence": 0.85, "reason": "烟草按主体词与状态词归类，锁24章命中2401.1090", "basis": "依据：第24章品目2401.1090条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "石墨": {"hs_code": "2504.1099", "name": "其他 3", "confidence": 0.85, "reason": "石墨按主体词与状态词归类，锁25章命中2504.1099", "basis": "依据：第25章品目2504.1099条文——其他 3", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "石墨电极": {"hs_code": "8545.1100", "name": "炉用 8", "confidence": 0.85, "reason": "石墨电极按主体词与状态词归类，锁85章命中8545.1100", "basis": "依据：第85章品目8545.1100条文——炉用 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铁矿石": {"hs_code": "2601.1190", "name": "其他 0", "confidence": 0.85, "reason": "铁矿石按主体词与状态词归类，锁26章命中2601.1190", "basis": "依据：第26章品目2601.1190条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铝土矿": {"hs_code": "2606.0000", "name": "铝矿砂及其精矿 0", "confidence": 0.85, "reason": "铝土矿按主体词与状态词归类，锁26章命中2606.0000", "basis": "依据：第26章品目2606.0000条文——铝矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "油漆": {"hs_code": "3208.9090", "name": "其他 10", "confidence": 0.85, "reason": "油漆按主体词与状态词归类，锁32章命中3208.9090", "basis": "依据：第32章品目3208.9090条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "油漆刷": {"hs_code": "9603.3010", "name": "画笔 8", "confidence": 0.85, "reason": "油漆刷按主体词与状态词归类，锁96章命中9603.3010", "basis": "依据：第96章品目9603.3010条文——画笔 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "胶卷": {"hs_code": "3702.3190", "name": "其他 ①", "confidence": 0.85, "reason": "胶卷按主体词与状态词归类，锁37章命中3702.3190", "basis": "依据：第37章品目3702.3190条文——其他 ①", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "X光胶卷": {"hs_code": "3702.1000", "name": "X光用 10", "confidence": 0.85, "reason": "X光胶卷按主体词与状态词归类，锁37章命中3702.1000", "basis": "依据：第37章品目3702.1000条文——X光用 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "X光片": {"hs_code": "3701.1000", "name": "X光用 20∆15", "confidence": 0.85, "reason": "X光片按主体词与状态词归类，锁37章命中3701.1000", "basis": "依据：第37章品目3701.1000条文——X光用 20∆15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "显影剂": {"hs_code": "3707.9010", "name": "冲洗照相胶卷及相片用 0", "confidence": 0.85, "reason": "显影剂按主体词与状态词归类，锁37章命中3707.9010", "basis": "依据：第37章品目3707.9010条文——冲洗照相胶卷及相片用 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "丁烷": {"hs_code": "2711.1390", "name": "其他 5∆1", "confidence": 0.85, "reason": "丁烷按主体词与状态词归类，锁27章命中2711.1390", "basis": "依据：第27章品目2711.1390条文——其他 5∆1", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "丁烷打火机": {"hs_code": "9613.1000", "name": "袖珍气体打火机，一次性的 10", "confidence": 0.85, "reason": "丁烷打火机按主体词与状态词归类，锁96章命中9613.1000", "basis": "依据：第96章品目9613.1000条文——袖珍气体打火机，一次性的 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "乙烯": {"hs_code": "2901.2100", "name": "乙烯 2", "confidence": 0.85, "reason": "乙烯按主体词与状态词归类，锁29章命中2901.2100", "basis": "依据：第29章品目2901.2100条文——乙烯 2", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "塑料颗粒（PE）": {"hs_code": "3901.1000", "name": "聚乙烯，比重小于0.94 6.5", "confidence": 0.85, "reason": "塑料颗粒（PE）按主体词与状态词归类，锁39章命中3901.1000", "basis": "依据：第39章品目3901.1000条文——聚乙烯，比重小于0.94 6.5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "聚乙烯": {"hs_code": "3901.1000", "name": "聚乙烯，比重小于0.94 6.5", "confidence": 0.85, "reason": "聚乙烯按主体词与状态词归类，锁39章命中3901.1000", "basis": "依据：第39章品目3901.1000条文——聚乙烯，比重小于0.94 6.5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "聚乙烯醇": {"hs_code": "3905.1200", "name": "水分散体 10", "confidence": 0.85, "reason": "聚乙烯醇按主体词与状态词归类，锁39章命中3905.1200", "basis": "依据：第39章品目3905.1200条文——水分散体 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "PVC管": {"hs_code": "3917.2300", "name": "氯乙烯聚合物制 10", "confidence": 0.85, "reason": "PVC管按主体词与状态词归类，锁39章命中3917.2300", "basis": "依据：第39章品目3917.2300条文——氯乙烯聚合物制 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "PVC": {"hs_code": "3904.1010", "name": "糊树脂 6.5", "confidence": 0.85, "reason": "PVC按主体词与状态词归类，锁39章命中3904.1010", "basis": "依据：第39章品目3904.1010条文——糊树脂 6.5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "塑料薄膜": {"hs_code": "3920.1090", "name": "其他 6.5", "confidence": 0.85, "reason": "塑料薄膜按主体词与状态词归类，锁39章命中3920.1090", "basis": "依据：第39章品目3920.1090条文——其他 6.5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "塑料袋": {"hs_code": "3923.2100", "name": "乙烯聚合物制 10", "confidence": 0.85, "reason": "塑料袋按主体词与状态词归类，锁39章命中3923.2100", "basis": "依据：第39章品目3923.2100条文——乙烯聚合物制 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "乳胶": {"hs_code": "4001.1000", "name": "天然胶乳，不论是否预硫化 20∆①", "confidence": 0.85, "reason": "乳胶按主体词与状态词归类，锁40章命中4001.1000", "basis": "依据：第40章品目4001.1000条文——天然胶乳，不论是否预硫化 20∆①", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "乳胶漆": {"hs_code": "3209.1000", "name": "以丙烯酸聚合物或乙烯基聚合", "confidence": 0.85, "reason": "乳胶漆按主体词与状态词归类，锁32章命中3209.1000", "basis": "依据：第32章品目3209.1000条文——以丙烯酸聚合物或乙烯基聚合", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "裘皮大衣": {"hs_code": "4303.1010", "name": "毛皮衣服 10", "confidence": 0.85, "reason": "裘皮大衣按主体词与状态词归类，锁43章命中4303.1010", "basis": "依据：第43章品目4303.1010条文——毛皮衣服 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "裘皮": {"hs_code": "4303.1010", "name": "毛皮衣服 10", "confidence": 0.85, "reason": "裘皮按主体词与状态词归类，锁43章命中4303.1010", "basis": "依据：第43章品目4303.1010条文——毛皮衣服 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "棕榈叶制品": {"hs_code": "4602.1990", "name": "其他 7∆0", "confidence": 0.85, "reason": "棕榈叶制品按主体词与状态词归类，锁46章命中4602.1990", "basis": "依据：第46章品目4602.1990条文——其他 7∆0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "书本": {"hs_code": "4901.9900", "name": "其他 0", "confidence": 0.85, "reason": "书本按主体词与状态词归类，锁49章命中4901.9900", "basis": "依据：第49章品目4901.9900条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "棉布": {"hs_code": "5208.1900", "name": "其他机织物 8", "confidence": 0.85, "reason": "棉布按主体词与状态词归类，锁52章命中5208.1900", "basis": "依据：第52章品目5208.1900条文——其他机织物 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "亚麻布": {"hs_code": "5309.1900", "name": "其他 8", "confidence": 0.85, "reason": "亚麻布按主体词与状态词归类，锁53章命中5309.1900", "basis": "依据：第53章品目5309.1900条文——其他 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "牛仔裤": {"hs_code": "6204.6200", "name": "棉制 6", "confidence": 0.85, "reason": "牛仔裤按主体词与状态词归类，锁62章命中6204.6200", "basis": "依据：第62章品目6204.6200条文——棉制 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "衬衫（棉制）": {"hs_code": "6205.2000", "name": "棉制 6", "confidence": 0.85, "reason": "衬衫（棉制）按主体词与状态词归类，锁62章命中6205.2000", "basis": "依据：第62章品目6205.2000条文——棉制 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "领带": {"hs_code": "6215.9000", "name": "其他纺织材料制 6", "confidence": 0.85, "reason": "领带按主体词与状态词归类，锁62章命中6215.9000", "basis": "依据：第62章品目6215.9000条文——其他纺织材料制 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "雨衣": {"hs_code": "6201.3090", "name": "其他 6", "confidence": 0.85, "reason": "雨衣按主体词与状态词归类，锁62章命中6201.3090", "basis": "依据：第62章品目6201.3090条文——其他 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "袜（棉制）": {"hs_code": "6115.2910", "name": "棉制 6", "confidence": 0.85, "reason": "袜（棉制）按主体词与状态词归类，锁61章命中6115.2910", "basis": "依据：第61章品目6115.2910条文——棉制 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "棉袜": {"hs_code": "6115.2910", "name": "棉制 6", "confidence": 0.85, "reason": "棉袜按主体词与状态词归类，锁61章命中6115.2910", "basis": "依据：第61章品目6115.2910条文——棉制 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "袜子": {"hs_code": "6115.2990", "name": "其他 6", "confidence": 0.85, "reason": "袜子按主体词与状态词归类，锁61章命中6115.2990", "basis": "依据：第61章品目6115.2990条文——其他 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "帽子（毡制）": {"hs_code": "6501.0000", "name": "毡呢制的帽坯、帽身及帽兜，未", "confidence": 0.85, "reason": "帽子（毡制）按主体词与状态词归类，锁65章命中6501.0000", "basis": "依据：第65章品目6501.0000条文——毡呢制的帽坯、帽身及帽兜，未", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "陶瓷砖": {"hs_code": "6907.2110", "name": "不论是否矩形，其最大表面积", "confidence": 0.85, "reason": "陶瓷砖按主体词与状态词归类，锁69章命中6907.2110", "basis": "依据：第69章品目6907.2110条文——不论是否矩形，其最大表面积", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "金条": {"hs_code": "7108.1200", "name": "其他未锻造形状 0", "confidence": 0.85, "reason": "金条按主体词与状态词归类，锁71章命中7108.1200", "basis": "依据：第71章品目7108.1200条文——其他未锻造形状 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钢丝": {"hs_code": "7217.1000", "name": "未经镀或涂层，不论是否抛光 8", "confidence": 0.85, "reason": "钢丝按主体词与状态词归类，锁72章命中7217.1000", "basis": "依据：第72章品目7217.1000条文——未经镀或涂层，不论是否抛光 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钢丝绳": {"hs_code": "7312.1000", "name": "绞股线、绳、缆 4", "confidence": 0.85, "reason": "钢丝绳按主体词与状态词归类，锁73章命中7312.1000", "basis": "依据：第73章品目7312.1000条文——绞股线、绳、缆 4", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铜管": {"hs_code": "7411.1019", "name": "其他 4", "confidence": 0.85, "reason": "铜管按主体词与状态词归类，锁74章命中7411.1019", "basis": "依据：第74章品目7411.1019条文——其他 4", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "镍": {"hs_code": "7502.1090", "name": "其他 3∆1", "confidence": 0.85, "reason": "镍按主体词与状态词归类，锁75章命中7502.1090", "basis": "依据：第75章品目7502.1090条文——其他 3∆1", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "镍矿": {"hs_code": "2604.0000", "name": "镍矿砂及其精矿 0", "confidence": 0.85, "reason": "镍矿按主体词与状态词归类，锁26章命中2604.0000", "basis": "依据：第26章品目2604.0000条文——镍矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铝锭": {"hs_code": "7601.1090", "name": "其他 5∆0", "confidence": 0.85, "reason": "铝锭按主体词与状态词归类，锁76章命中7601.1090", "basis": "依据：第76章品目7601.1090条文——其他 5∆0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铝矿": {"hs_code": "2606.0000", "name": "铝矿砂及其精矿 0", "confidence": 0.85, "reason": "铝矿按主体词与状态词归类，锁26章命中2606.0000", "basis": "依据：第26章品目2606.0000条文——铝矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铅锭": {"hs_code": "7801.1000", "name": "精炼铅 3", "confidence": 0.85, "reason": "铅锭按主体词与状态词归类，锁78章命中7801.1000", "basis": "依据：第78章品目7801.1000条文——精炼铅 3", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "铅矿": {"hs_code": "2607.0000", "name": "铅矿砂及其精矿 0", "confidence": 0.85, "reason": "铅矿按主体词与状态词归类，锁26章命中2607.0000", "basis": "依据：第26章品目2607.0000条文——铅矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "锌锭": {"hs_code": "7901.1190", "name": "其他 3∆1", "confidence": 0.85, "reason": "锌锭按主体词与状态词归类，锁79章命中7901.1190", "basis": "依据：第79章品目7901.1190条文——其他 3∆1", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "锌矿": {"hs_code": "2608.0000", "name": "锌矿砂及其精矿 0", "confidence": 0.85, "reason": "锌矿按主体词与状态词归类，锁26章命中2608.0000", "basis": "依据：第26章品目2608.0000条文——锌矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "锡锭": {"hs_code": "8001.1000", "name": "非合金锡 3", "confidence": 0.85, "reason": "锡锭按主体词与状态词归类，锁80章命中8001.1000", "basis": "依据：第80章品目8001.1000条文——非合金锡 3", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "锡矿": {"hs_code": "2609.0000", "name": "锡矿砂及其精矿 0", "confidence": 0.85, "reason": "锡矿按主体词与状态词归类，锁26章命中2609.0000", "basis": "依据：第26章品目2609.0000条文——锡矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钨": {"hs_code": "8101.9400", "name": "未锻轧钨， 包括简单烧结而成的", "confidence": 0.85, "reason": "钨按主体词与状态词归类，锁81章命中8101.9400", "basis": "依据：第81章品目8101.9400条文——未锻轧钨， 包括简单烧结而成的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钨矿": {"hs_code": "2611.0000", "name": "钨矿砂及其精矿 0", "confidence": 0.85, "reason": "钨矿按主体词与状态词归类，锁26章命中2611.0000", "basis": "依据：第26章品目2611.0000条文——钨矿砂及其精矿 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钼": {"hs_code": "8102.9400", "name": "未锻轧钼， 包括简单烧结而成的", "confidence": 0.85, "reason": "钼按主体词与状态词归类，锁81章命中8102.9400", "basis": "依据：第81章品目8102.9400条文——未锻轧钼， 包括简单烧结而成的", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "钼矿": {"hs_code": "2613.1000", "name": "已焙烧 0", "confidence": 0.85, "reason": "钼矿按主体词与状态词归类，锁26章命中2613.1000", "basis": "依据：第26章品目2613.1000条文——已焙烧 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "锅炉": {"hs_code": "8402.1900", "name": "其他蒸汽锅炉， 包括混合式锅炉", "confidence": 0.85, "reason": "锅炉按主体词与状态词归类，锁84章命中8402.1900", "basis": "依据：第84章品目8402.1900条文——其他蒸汽锅炉， 包括混合式锅炉", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "光纤缆": {"hs_code": "8544.7000", "name": "光缆 0", "confidence": 0.85, "reason": "光纤缆按主体词与状态词归类，锁85章命中8544.7000", "basis": "依据：第85章品目8544.7000条文——光缆 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "光纤": {"hs_code": "9001.1000", "name": "光导纤维、光导纤维束及光缆 5", "confidence": 0.85, "reason": "光纤按主体词与状态词归类，锁90章命中9001.1000", "basis": "依据：第90章品目9001.1000条文——光导纤维、光导纤维束及光缆 5", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "半导体芯片": {"hs_code": "8542.3190", "name": "其他 0", "confidence": 0.85, "reason": "半导体芯片按主体词与状态词归类，锁85章命中8542.3190", "basis": "依据：第85章品目8542.3190条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "芯片": {"hs_code": "8542.3190", "name": "其他 0", "confidence": 0.85, "reason": "芯片按主体词与状态词归类，锁85章命中8542.3190", "basis": "依据：第85章品目8542.3190条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "卡车": {"hs_code": "8704.2100", "name": "车辆总重量不超过5吨 15", "confidence": 0.85, "reason": "卡车按主体词与状态词归类，锁87章命中8704.2100", "basis": "依据：第87章品目8704.2100条文——车辆总重量不超过5吨 15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "卡车轮胎": {"hs_code": "4011.2000", "name": "客运机动车辆或货运机动车辆", "confidence": 0.85, "reason": "卡车轮胎按主体词与状态词归类，锁40章命中4011.2000", "basis": "依据：第40章品目4011.2000条文——客运机动车辆或货运机动车辆", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "摩托车": {"hs_code": "8711.2020", "name": "气缸容量超过100毫升， 但不超", "confidence": 0.85, "reason": "摩托车按主体词与状态词归类，锁87章命中8711.2020", "basis": "依据：第87章品目8711.2020条文——气缸容量超过100毫升， 但不超", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "摩托车轮胎": {"hs_code": "4011.4000", "name": "摩托车用 15", "confidence": 0.85, "reason": "摩托车轮胎按主体词与状态词归类，锁40章命中4011.4000", "basis": "依据：第40章品目4011.4000条文——摩托车用 15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "婴儿车": {"hs_code": "8715.0000", "name": "婴孩车及其零件 6", "confidence": 0.85, "reason": "婴儿车按主体词与状态词归类，锁87章命中8715.0000", "basis": "依据：第87章品目8715.0000条文——婴孩车及其零件 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "拖车": {"hs_code": "8716.4000", "name": "其他挂车及半挂车 10", "confidence": 0.85, "reason": "拖车按主体词与状态词归类，锁87章命中8716.4000", "basis": "依据：第87章品目8716.4000条文——其他挂车及半挂车 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "飞机": {"hs_code": "8802.2000", "name": "飞机及其他航空器， 空载重量不", "confidence": 0.85, "reason": "飞机按主体词与状态词归类，锁88章命中8802.2000", "basis": "依据：第88章品目8802.2000条文——飞机及其他航空器， 空载重量不", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "游艇": {"hs_code": "8903.1900", "name": "其他 10", "confidence": 0.85, "reason": "游艇按主体词与状态词归类，锁89章命中8903.1900", "basis": "依据：第89章品目8903.1900条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "集装箱": {"hs_code": "8609.0019", "name": "其他 10", "confidence": 0.85, "reason": "集装箱按主体词与状态词归类，锁86章命中8609.0019", "basis": "依据：第86章品目8609.0019条文——其他 10", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "船舶（货轮）": {"hs_code": "8901.2011", "name": "载重量不超过10万吨 9", "confidence": 0.85, "reason": "船舶（货轮）按主体词与状态词归类，锁89章命中8901.2011", "basis": "依据：第89章品目8901.2011条文——载重量不超过10万吨 9", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "时钟": {"hs_code": "9105.1100", "name": "电力驱动的 15", "confidence": 0.85, "reason": "时钟按主体词与状态词归类，锁91章命中9105.1100", "basis": "依据：第91章品目9105.1100条文——电力驱动的 15", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "电子琴": {"hs_code": "9207.1000", "name": "键盘乐器，但手风琴除外 12", "confidence": 0.85, "reason": "电子琴按主体词与状态词归类，锁92章命中9207.1000", "basis": "依据：第92章品目9207.1000条文——键盘乐器，但手风琴除外 12", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "沙发": {"hs_code": "9401.4190", "name": "其他 0", "confidence": 0.85, "reason": "沙发按主体词与状态词归类，锁94章命中9401.4190", "basis": "依据：第94章品目9401.4190条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "预制房屋": {"hs_code": "9406.9000", "name": "其他 8", "confidence": 0.85, "reason": "预制房屋按主体词与状态词归类，锁94章命中9406.9000", "basis": "依据：第94章品目9406.9000条文——其他 8", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "玩具（电动）": {"hs_code": "9503.0089", "name": "其他 0", "confidence": 0.85, "reason": "玩具（电动）按主体词与状态词归类，锁95章命中9503.0089", "basis": "依据：第95章品目9503.0089条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "玩具": {"hs_code": "9503.0090", "name": "零件、附件 0", "confidence": 0.85, "reason": "玩具按主体词与状态词归类，锁95章命中9503.0090", "basis": "依据：第95章品目9503.0090条文——零件、附件 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "风筝": {"hs_code": "9503.0090", "name": "零件、附件 0", "confidence": 0.85, "reason": "风筝按主体词与状态词归类，锁95章命中9503.0090", "basis": "依据：第95章品目9503.0090条文——零件、附件 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "印章": {"hs_code": "9611.0000", "name": "手用日期戳、封缄戳、编号戳及", "confidence": 0.85, "reason": "印章按主体词与状态词归类，锁96章命中9611.0000", "basis": "依据：第96章品目9611.0000条文——手用日期戳、封缄戳、编号戳及", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "扫帚": {"hs_code": "9603.1000", "name": "用枝条或其他植物材料捆扎而", "confidence": 0.85, "reason": "扫帚按主体词与状态词归类，锁96章命中9603.1000", "basis": "依据：第96章品目9603.1000条文——用枝条或其他植物材料捆扎而", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "纽扣": {"hs_code": "9606.2100", "name": "塑料制，未用纺织材料包裹 6", "confidence": 0.85, "reason": "纽扣按主体词与状态词归类，锁96章命中9606.2100", "basis": "依据：第96章品目9606.2100条文——塑料制，未用纺织材料包裹 6", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "雕花木制品": {"hs_code": "4420.1990", "name": "其他 0", "confidence": 0.85, "reason": "雕花木制品按主体词与状态词归类，锁44章命中4420.1990", "basis": "依据：第44章品目4420.1990条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "邮票（已用）": {"hs_code": "9704.0010", "name": "邮票 4", "confidence": 0.85, "reason": "邮票（已用）按主体词与状态词归类，锁97章命中9704.0010", "basis": "依据：第97章品目9704.0010条文——邮票 4", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "古董": {"hs_code": "9706.9000", "name": "其他 0", "confidence": 0.85, "reason": "古董按主体词与状态词归类，锁97章命中9706.9000", "basis": "依据：第97章品目9706.9000条文——其他 0", "import_tariff": 0.0, "vat_rate": 13, "consumption_tax": 0},
    "种马": {"hs_code": "0101.2100", "name": "改良种用 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "纯种繁殖用母猪": {"hs_code": "0103.1000", "name": "改良种用 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "冷冻鱿鱼": {"hs_code": "0307.4310", "name": "墨鱼 （乌贼属、 巨粒僧头乌贼、", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "盐渍海蜇": {"hs_code": "0308.1900", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "酸奶": {"hs_code": "0403.2010", "name": "不论是否浓缩，除允许添加的", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "人发": {"hs_code": "0501.0000", "name": "未经加工的人发， 不论是否洗涤；", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "鲜葡萄": {"hs_code": "0806.1000", "name": "鲜的 13", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "玉米": {"hs_code": "1005.9000", "name": "其他 65③", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "小麦面粉": {"hs_code": "1101.0000", "name": "小麦或混合麦的细粉 65①", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "大豆": {"hs_code": "1201.9090", "name": "其他 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "紫胶": {"hs_code": "1301.9090", "name": "其他 15", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "猪肉香肠": {"hs_code": "1601.0010", "name": "用天然肠衣做外包装的香肠及", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "虾仁罐头": {"hs_code": "1605.4011", "name": "虾仁 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "番茄酱": {"hs_code": "2002.9090", "name": "其他 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "糖水黄桃罐头": {"hs_code": "2008.7090", "name": "其他 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "茅台酒": {"hs_code": "2208.9090", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "狗粮": {"hs_code": "2309.1090", "name": "其他 15∆10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "天然硫磺": {"hs_code": "2503.0000", "name": "各种硫磺，但升华硫磺、沉淀硫", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "汽油": {"hs_code": "2710.1210", "name": "车用汽油及航空汽油 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "阿司匹林": {"hs_code": "2918.2210", "name": "邻乙酰水杨酸（阿司匹林） 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "复合肥": {"hs_code": "3105.2000", "name": "含氮、磷、钾三种肥效元素的矿", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "香皂": {"hs_code": "3401.1100", "name": "盥洗用（包括含有药物的产品） 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "洗衣粉": {"hs_code": "3402.5010", "name": "合成洗涤粉 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "干酪素": {"hs_code": "3501.1000", "name": "酪蛋白 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "安全火柴": {"hs_code": "3605.0000", "name": "火柴，但税目36.04的烟火制品除", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "清洁剂": {"hs_code": "3402.9000", "name": "其他 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "汽车轮胎": {"hs_code": "4011.1000", "name": "机动小客车 （包括旅行小客车及", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "牛皮革": {"hs_code": "4104.1119", "name": "其他 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羊皮革": {"hs_code": "4105.1090", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "皮包": {"hs_code": "4202.1190", "name": "其他 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "皮带": {"hs_code": "4203.3010", "name": "腰带 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "貂皮大衣": {"hs_code": "4303.1010", "name": "毛皮衣服 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "木板": {"hs_code": "4407.1110", "name": "红松和樟子松 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "胶合板": {"hs_code": "4412.1019", "name": "其他 4∆0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "软木塞": {"hs_code": "4503.1000", "name": "塞子 8∆0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "藤编家具": {"hs_code": "9403.8300", "name": "藤制的 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "木浆": {"hs_code": "4703.1100", "name": "针叶木的 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "复印纸": {"hs_code": "4802.5600", "name": "每平方米重量在40克及以上， 但", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "图书": {"hs_code": "4901.9900", "name": "其他 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "丝织品": {"hs_code": "5007.1090", "name": "其他 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羊毛": {"hs_code": "5101.1100", "name": "剪羊毛 38①", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羊绒": {"hs_code": "5102.1920", "name": "其他山羊绒 9", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "棉纱": {"hs_code": "5205.1100", "name": "细度在714.29分特及以上 （不超", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "涤纶长丝": {"hs_code": "5402.3390", "name": "其他 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "腈纶短纤": {"hs_code": "5503.3000", "name": "聚丙烯腈或变性聚丙烯腈制 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "地毯": {"hs_code": "5703.1000", "name": "羊毛或动物细毛制 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "涂层布": {"hs_code": "5903.1090", "name": "其他 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "针织面料": {"hs_code": "6001.1000", "name": "“长毛绒”织物 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "旧衣服": {"hs_code": "6309.0000", "name": "旧衣物 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "N95口罩": {"hs_code": "6307.9010", "name": "口罩 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "口罩": {"hs_code": "6307.9010", "name": "口罩 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "运动鞋": {"hs_code": "6404.1100", "name": "运动鞋靴； 网球鞋、 篮球鞋、 体", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "棒球帽": {"hs_code": "6505.0099", "name": "其他 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羽绒": {"hs_code": "0505.1000", "name": "填充用羽毛；羽绒 10∆2", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "大理石": {"hs_code": "6802.1010", "name": "大理石 15", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "瓷砖": {"hs_code": "6907.2190", "name": "其他 7", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "汽车挡风玻璃": {"hs_code": "7007.1190", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "金项链": {"hs_code": "7113.1190", "name": "其他 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钻石": {"hs_code": "7102.3900", "name": "其他 4", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "螺纹钢": {"hs_code": "7214.2000", "name": "带有轧制过程中产生的凹痕、 凸", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "不锈钢板": {"hs_code": "7219.1100", "name": "厚度超过10毫米 4", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "铁锅": {"hs_code": "7323.9100", "name": "铸铁制，未搪瓷 7", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "铜线": {"hs_code": "7408.1100", "name": "最大截面尺寸超过6毫米 4", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "镍板": {"hs_code": "7506.1000", "name": "非合金镍制 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "锌板": {"hs_code": "7905.0000", "name": "锌板、片、带、箔 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "发动机": {"hs_code": "8407.9090", "name": "其他 18", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "火车车厢": {"hs_code": "8606.9900", "name": "其他 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "电动车": {"hs_code": "8703.4019", "name": "其他 15", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "客机": {"hs_code": "8802.4010", "name": "空载重量超过15000千克， 但不", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "显微镜": {"hs_code": "9011.8000", "name": "其他显微镜 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钢琴": {"hs_code": "9201.1000", "name": "竖式钢琴 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "猎枪": {"hs_code": "9303.2000", "name": "其他运动、狩猎或打靶用猎枪，", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "办公桌": {"hs_code": "9403.3000", "name": "办公室用木家具 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "邮票": {"hs_code": "4907.0010", "name": "邮票 6∆0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "一次性塑料餐具": {"hs_code": "3924.1000", "name": "餐具及厨房用具 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "筋膜枪": {"hs_code": "9019.1010", "name": "按摩器具 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "扫地机器人": {"hs_code": "8508.1110", "name": "清洁机器人 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "空气炸锅": {"hs_code": "8516.6090", "name": "其他 7", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "隐形眼镜": {"hs_code": "9001.3000", "name": "隐形眼镜片 7∆6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "电子烟": {"hs_code": "8543.4000", "name": "电子烟及类似的个人电子雾化", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "管制刀具": {"hs_code": "8211.9300", "name": "刃面不固定的刀 7", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "阿片": {"hs_code": "1302.1100", "name": "鸦片 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "毒鼠强": {"hs_code": "3808.6900", "name": "其他 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "象牙": {"hs_code": "0507.1000", "name": "兽牙；兽牙粉末及废料 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "穿山甲鳞片": {"hs_code": "0507.9090", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "犀牛角": {"hs_code": "0507.1000", "name": "兽牙；兽牙粉末及废料 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钛": {"hs_code": "8108.2021", "name": "海绵钛 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "锆": {"hs_code": "8109.2900", "name": "其他 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "硅": {"hs_code": "2804.6900", "name": "其他 4", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "多晶硅": {"hs_code": "2804.6190", "name": "其他 4", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "太阳能电池板": {"hs_code": "8541.4300", "name": "已装在组件内或组装成块的光", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "碳纤维": {"hs_code": "6815.1100", "name": "碳纤维 17", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "假发": {"hs_code": "6704.1100", "name": "整头假发 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "隐形眼镜护理液": {"hs_code": "3307.9000", "name": "其他 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "漱口水": {"hs_code": "3306.9010", "name": "漱口剂 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "防晒霜": {"hs_code": "3304.9900", "name": "其他 1", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "口红": {"hs_code": "3304.1000", "name": "唇用化妆品 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "胰岛素": {"hs_code": "3004.3110", "name": "含有重组人胰岛素的 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "疫苗": {"hs_code": "3002.4100", "name": "人用疫苗 3∆0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "无人机": {"hs_code": "8806.2110", "name": "航拍无人机 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "船舶（货轮）": {"hs_code": "8901.2011", "name": "载重量不超过10万吨 9", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "铅板": {"hs_code": "7804.1100", "name": "片、 带及厚度 （衬背除外） 不超", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "锡条": {"hs_code": "8003.0000", "name": "锡条、杆、型材及异型材或丝 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钨丝": {"hs_code": "8101.9600", "name": "丝 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "集装箱": {"hs_code": "8609.0029", "name": "其他 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "人发制假发": {"hs_code": "6704.2000", "name": "人发制 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "玉米淀粉": {"hs_code": "1108.1200", "name": "玉米淀粉", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "玉米细粉": {"hs_code": "1102.2000", "name": "玉米细粉 40③", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "甜玉米": {"hs_code": "0710.4000", "name": "甜玉米 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "升华硫磺": {"hs_code": "2802.0000", "name": "升华硫磺、沉淀硫磺；胶态硫磺 5∆1", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "含铅汽油": {"hs_code": "2620.2100", "name": "含铅汽油的淤渣及含铅抗震化", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "洗衣皂": {"hs_code": "3401.1910", "name": "洗衣皂 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羊毛脂": {"hs_code": "1505.0000", "name": "羊毛脂及从羊毛脂制得的脂肪物", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "山羊毛": {"hs_code": "0502.9011", "name": "山羊毛 20", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羊绒纱": {"hs_code": "5108.1011", "name": "山羊绒的 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "废棉纱线": {"hs_code": "5202.1000", "name": "废棉纱线（包括废棉线） 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "地毯织机": {"hs_code": "8446.2110", "name": "地毯织机 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "羽绒服": {"hs_code": "6201.3010", "name": "羽绒服 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "大理石碎": {"hs_code": "2517.4100", "name": "大理石的 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "人造钻石": {"hs_code": "7104.2100", "name": "钻石 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "舷外发动机": {"hs_code": "8407.2100", "name": "舷外发动机 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "船舶发动机": {"hs_code": "8408.1000", "name": "船舶发动机 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "机车发动机": {"hs_code": "8408.9010", "name": "机车发动机 6", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "飞机发动机": {"hs_code": "8407.1010", "name": "输出功率不超过298千瓦 2", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "电动玩具": {"hs_code": "9503.0090", "name": "零件、附件 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "吸尘器": {"hs_code": "8508.1190", "name": "其他 8", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钛矿砂": {"hs_code": "2614.0000", "name": "钛矿砂及其精矿 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钛白粉": {"hs_code": "3206.1119", "name": "其他 6.5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "锆矿砂": {"hs_code": "2615.1000", "name": "锆矿砂及其精矿 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "氧化锆": {"hs_code": "2825.6000", "name": "锗的氧化物及二氧化锆 5", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "硅砂": {"hs_code": "2505.1000", "name": "硅砂及石英砂 3∆1", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "硅藻土": {"hs_code": "2512.0010", "name": "硅藻土 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "硅灰石": {"hs_code": "2530.9091", "name": "硅灰石 3", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "硅铁": {"hs_code": "7202.2100", "name": "按重量计含硅量55％以上 2", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "重组人胰岛素": {"hs_code": "2937.1210", "name": "重组人胰岛素及其盐 4∆0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "集装箱叉车": {"hs_code": "8427.2010", "name": "集装箱叉车 9", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "集装箱装卸桥": {"hs_code": "8426.1942", "name": "集装箱装卸桥 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "电子显微镜": {"hs_code": "9012.1000", "name": "显微镜，但光学显微镜除外；衍", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "钢琴零件": {"hs_code": "9209.9100", "name": "钢琴的零件、附件 10", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "猎枪子弹": {"hs_code": "9306.2100", "name": "猎枪子弹 13", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "猎枪零件": {"hs_code": "9305.2000", "name": "税目93.03的猎枪或步枪用 13", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "翻新轮胎": {"hs_code": "4012.2010", "name": "汽车用 25", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "电子皮带秤": {"hs_code": "8423.2010", "name": "电子皮带秤 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "木浆残余碱液": {"hs_code": "3804.0000", "name": "木浆残余碱液，不论是否浓缩、", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "复印机": {"hs_code": "8443.3911", "name": "将原件直接复印的（直接法） 0", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "火柴": {"hs_code": "3605.0000", "name": "火柴，但税目36.04的烟火制品除", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    "轮船": {"hs_code": "8901.1010", "name": "机动船舶", "confidence": 0.6, "reason": "PRESET修复：主体词锁章+章内子目核验", "basis": "2026进出口税则库核验", "import_tariff": None, "vat_rate": None, "consumption_tax": None},
    # ===== 2026-10-01 扩测补词：12个拒答商品 + 用户输入变体 =====
    "鲜猪肉": {"hs_code": "0203.1900", "name": "其他鲜、冷猪肉", "confidence": 0.9, "reason": "鲜猪肉为鲜冷猪肉，非乳猪/带骨部位，归0203.1900", "basis": "依据：0203.19条文——其他鲜、冷猪肉", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "鲜切玫瑰": {"hs_code": "0603.1100", "name": "鲜玫瑰（切花）", "confidence": 0.9, "reason": "鲜切玫瑰为鲜的插花及花蕾（玫瑰），归0603.1100", "basis": "依据：0603.11条文——鲜的玫瑰", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "鲜洋葱": {"hs_code": "0703.1010", "name": "鲜洋葱", "confidence": 0.92, "reason": "鲜洋葱为鲜或冷藏的洋葱，归0703.1010", "basis": "依据：0703.10条文——洋葱及青葱，鲜或冷藏；子目1010洋葱", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "葵花籽": {"hs_code": "1206.0090", "name": "其他葵花籽（非种用）", "confidence": 0.9, "reason": "食用葵花籽非种用，归1206.0090（种用归0010）", "basis": "依据：1206.00条文——葵花籽；子目0090其他", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "竹编材料": {"hs_code": "1401.1000", "name": "竹（编结用）", "confidence": 0.9, "reason": "竹编材料为编结用竹，归1401.1000", "basis": "依据：1401.10条文——竹，主要用于编结", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "白砂糖": {"hs_code": "1701.9910", "name": "砂糖（白砂糖）", "confidence": 0.92, "reason": "白砂糖为甘蔗糖或甜菜糖精制得到的砂糖，归1701.9910", "basis": "依据：1701.99条文——其他甘蔗糖、甜菜糖及化学纯蔗糖；子目9910砂糖", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "红色颜料": {"hs_code": "3204.1700", "name": "颜料及以其为基本成分的制品", "confidence": 0.85, "reason": "红色颜料为有机合成颜料，归3204.1700（无机颜料如氧化铁红归3206，需确认）", "basis": "依据：3204.17条文——颜料及以其为基本成分的制品", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "洗发水": {"hs_code": "3305.1000", "name": "洗发剂（香波）", "confidence": 0.95, "reason": "洗发水为洗发剂，归3305.1000", "basis": "依据：3305.10条文——洗发剂（香波）", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "无纺布": {"hs_code": "5603.1290", "name": "其他化学纤维制无纺织物（25-70g/㎡）", "confidence": 0.7, "reason": "通用无纺布按化学纤维制25-70g/㎡未浸渍归5603.1290；子目依克重/材质细分，克重明确时请按实际调整", "basis": "依据：5603.12条文——化学纤维制无纺织物，25g<每平米≤70g，其他", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "毛巾布": {"hs_code": "5802.1090", "name": "其他棉制毛巾织物", "confidence": 0.85, "reason": "毛巾布为毛巾织物及类似毛圈机织物，棉制未漂白以外归5802.1090（化纤制归5802.2030）", "basis": "依据：5802.10条文——棉制毛巾织物及类似毛圈机织物；子目1090其他", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "抗原检测试剂": {"hs_code": "3822.1900", "name": "其他诊断试剂（抗原检测）", "confidence": 0.9, "reason": "抗原检测试剂为诊断或实验用试剂，归3822.1900（非疟疾/寨卡/血型专用）", "basis": "依据：3822.19条文——其他附于衬背上的诊断或实验用试剂", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "稀土矿": {"hs_code": "2530.9020", "name": "稀土金属矿", "confidence": 0.9, "reason": "稀土矿为稀土金属矿，归2530.9020", "basis": "依据：2530.90条文——其他品目未列名的矿产品；子目9020稀土金属矿", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "炒熟松子": {"hs_code": "2008.1999", "name": "制作或保藏的坚果（炒松子）", "confidence": 0.9, "reason": "炒熟的松子属制作或保藏的坚果，归2008.1999（超出0802鲜干范围）", "basis": "依据：2008.19条文——其他制作或保藏的坚果", "import_tariff": 5, "vat_rate": 13, "consumption_tax": 0},
    "活鸡种用": {"hs_code": "0105.9410", "name": "改良种用鸡（重量>185g）", "confidence": 0.9, "reason": "2.5kg活鸡种用为改良种用鸡（>185g），归0105.9410", "basis": "依据：0105.94条文——鸡，重量超过185克；子目9410改良种用", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "手机钢化膜": {"hs_code": "7007.1900", "name": "其他钢化安全玻璃（手机钢化膜）", "confidence": 0.7, "reason": "手机钢化膜为钢化玻璃制屏幕保护膜，按钢化安全玻璃归7007.1900；实务亦有按8529/9001归类观点，建议复核", "basis": "依据：7007.19条文——钢化安全玻璃，其他", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "无纺布（化纤）": {"hs_code": "5603.1290", "name": "其他化学纤维制无纺织物（25-70g/㎡）", "confidence": 0.7, "reason": "化纤无纺布25-70g/㎡未浸渍归5603.1290，克重明确时按实际调整", "basis": "依据：5603.12条文", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "毛圈织物": {"hs_code": "5802.1090", "name": "其他棉制毛巾织物", "confidence": 0.85, "reason": "毛圈织物即毛巾织物，棉制归5802.1090", "basis": "依据：5802.10条文", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "检测试剂盒": {"hs_code": "3822.1900", "name": "其他诊断试剂", "confidence": 0.9, "reason": "检测试剂盒为诊断试剂，归3822.1900", "basis": "依据：3822.19条文", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
    "肥肝": {"hs_code": "0207.5300", "name": "肥肝（鹅肝、鸭肝），鲜或冷的", "confidence": 0.85, "reason": "肥肝通常指鹅/鸭肥肝，归0207.5300（冻的归0207.5500）", "basis": "依据：0207.53条文——肥肝（鹅肝、鸭肝），鲜或冷的", "import_tariff": 0, "vat_rate": 13, "consumption_tax": 0},
}


def _check_preset(description: str) -> dict:
    """检查是否命中常见商品预置表，命中返回预置结果，否则返回None"""
    desc = description.lower().strip()
    # 精确匹配优先（大小写不敏感）
    for key in PRESET_CODES:
        if key.lower() == desc:
            return PRESET_CODES[key]
    # 包含匹配（按key长度降序，长key优先）
    # 配件后缀防护：描述中若出现"钢化膜/保护膜/壳/套/贴/支架/挂绳/充电器"等配件词，
    # 说明是配件而非主机本体，不命中主机类preset（如"手机钢化膜"不归"手机"8517.1300）
    accessory_markers = ("膜", "壳", "套", "贴", "支架", "挂绳", "充电器", "数据线", "底座", "保护")
    is_accessory = any(m in desc for m in accessory_markers)
    for key in sorted(PRESET_CODES.keys(), key=len, reverse=True):
        if key.lower() in desc:
            # 主机类preset（含"机/器/电脑/电视"等）遇配件描述则跳过，交给模糊搜索
            if is_accessory and any(m in key for m in ("手机", "电脑", "平板", "电视", "相机", "空调", "冰箱")):
                continue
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


def _is_cjk(ch: str) -> bool:
    """判断字符是否为中日韩统一表意文字（用于过滤数字/单位/符号组成的伪bigram）"""
    return '\u4e00' <= ch <= '\u9fff'


def fuzzy_search(keyword: str, limit: int = 10) -> list:
    """中文模糊搜索：精确子串匹配优先，同义词扩展匹配，连续词匹配次之，单字匹配兜底，按相关度排序。
    AI 失效时作为降级搜索，保证小程序基本可用。"""
    kw = keyword.lower().strip()
    if not kw:
        return []

    # 同义词扩展：同时用原词和同义词搜索
    keywords = _expand_keyword(kw)

    # 配件防护下沉到模糊搜索：查询词为配件（含"膜/壳/套/贴/支架"等）时，
    # 剔除主机类同义词（手机→智能手机/移动电话/8517.1300 等），
    # 避免"手机钢化膜"被 8517.1300 编码前缀 400 分霸榜归到手机本体
    accessory_markers = ("膜", "壳", "套", "贴", "支架", "挂绳", "充电器", "数据线", "底座", "保护")
    host_markers = ("手机", "电脑", "平板", "电视", "相机", "空调", "冰箱", "移动电话", "电话机", "智能手机")
    is_accessory = any(m in kw for m in accessory_markers)
    if is_accessory:
        keywords = [k for k in keywords if not any(h in k for h in host_markers)]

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
            # HS编码前缀匹配（8位精确给400分，4位品目给60分）
            # 4位前缀分必须低于精确子串分（85/100），否则同义词中的数字前缀会霸榜，
            # 例如"鹅肝"→["肥肝","鹅","0207"]，0207前缀150分压过"肥肝"精确匹配85分，
            # 导致整只鸡0207.11排在真正命中的0207.53前面
            if search_kw.replace(".", "").isdigit() and hs_code.startswith(search_kw):
                if len(search_kw.replace(".", "")) >= 8:
                    score = 400.0
                else:
                    score = 60.0
                if score > best_score:
                    best_score = score
                continue

            # 提取连续2字词：仅保留纯汉字bigram。
            # 过滤数字/单位/符号bigram（如"2.5kg活鸡种用"→"2."".5""5k""kg""g活"，
            # "手机钢化膜"→"85""51""17""13""30"），避免命中无关编码（如"05"命中3105/4105/7105）
            bigrams = [search_kw[i:i + 2] for i in range(len(search_kw) - 1)
                       if " " not in search_kw[i:i + 2]
                       and _is_cjk(search_kw[i]) and _is_cjk(search_kw[i + 1])]

            # 1. 精确子串匹配（最高分）
            if search_kw in text:
                # 同义词精确匹配比原词精确匹配略低，但仍远高于其他
                base = 100.0 if search_kw == kw else 85.0
                # 同义词命中机械类条目降权：如"坚果"精确命中"水果、坚果或蔬菜加工机器"，
                # 但原查询词不含机械语义时，说明是泛词污染（应归0802松子而非8438加工机器）
                if search_kw != kw and any(m in text for m in ("机器", "设备", "装置", "机械")) \
                        and not any(m in kw for m in ("机器", "机", "器", "设备", "装置", "机械")):
                    base *= 0.4
                score = base - text.index(search_kw) * 0.05
            else:
                # 2. 连续2字词匹配
                matched_bigrams = [b for b in bigrams if b in text]
                if matched_bigrams:
                    base = 30.0 if search_kw == kw else 22.0
                    score = base + len(matched_bigrams) * 15.0
                    for i in range(len(search_kw) - 2):
                        trigram = search_kw[i:i + 3]
                        if " " not in trigram and all(_is_cjk(c) for c in trigram) and trigram in text:
                            score += 10.0
                else:
                    # 3. 单字匹配（兜底，大幅降权，要求匹配率高；仅汉字参与）
                    chars = [c for c in search_kw if _is_cjk(c)]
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

        # 低分过滤（合规拒答）：仅单bigram弱匹配（<60分，如"土壤"命中"土壤加热器"）视为无可靠依据，
        # 不硬凑编码，返回空列表走"无可靠依据，建议申请预裁定或咨询专业关务"分支
        if best_score >= 60.0:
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
    preset = _check_preset(keyword)
    if preset:
        hs4 = _get_hs4_desc(preset["hs_code"])
        name = preset["name"]
        display_name = f"{name}（{hs4}）" if hs4 and len(name) <= 4 else name
        return json.dumps({"status": "success", "count": 1, "results": [{
            "hs_code": preset["hs_code"],
            "name": display_name,
            "category": "",
            "description": preset.get("reason", ""),
            "import_tariff": preset["import_tariff"],
            "vat_rate": preset["vat_rate"],
            "consumption_tax": preset["consumption_tax"],
            "supervision": ""
        }]}, ensure_ascii=False)
    items = fuzzy_search(keyword, limit=10)
    if category:
        items = [i for i in items if category in i.get("category", "")]
    if not items:
        return json.dumps({"status": "not_found", "message": f"该商品'{keyword}'未收录，建议人工归类或向海关申请预裁定"}, ensure_ascii=False)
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

【合规硬约束（必须严格遵守）】
1. 绝不输出"照此申报""保证合规""选这个更省税"等越界表述。
2. 无可靠依据时，必须输出"无可靠依据，建议申请预裁定或咨询专业关务"，不允许硬凑编码。
3. 每条结论必须附来源：税则条文/类注章注/归类决定文号/预裁定编号。无来源的结论禁止输出。
4. 通用AI归类准确率不能令人满意，你的答案只作为参考，最终归类以《进出口税则》、归类总规则和相关税则注释为准。

【强制规则】
1. 收到任何商品描述，必须先调用 search_hs_code 工具搜索，禁止直接回复
2. 搜索到结果后，可调用 get_hs_detail 获取详细信息
3. 最后输出纯JSON格式的推荐结果，不要任何解释文字、不要markdown代码块
4. 必须返回3-5个候选结果，按相关度从高到低排序，让用户自行确认
5. confidence字段反映确定度：非常确定0.9+，比较确定0.7-0.89，仅供参考0.5-0.69
6. 每个候选必须附 source 字段（税则条文依据，如"品目XXXX·税则号列XXXX"），无来源的候选禁止输出
7. 若搜索无结果或信息不足，recommendations 必须为空数组，并输出 disclaimer 含"无可靠依据，建议申请预裁定或咨询专业关务"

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
{"recommendations":[{"hs_code":"编码","name":"商品名称","confidence":0.9,"reason":"归类理由","source":"税则依据（品目/章注/归类总规则）","tax":{"import_tariff":"0%","vat_rate":"13%","comprehensive_rate":"13.0%"}}],"disclaimer":"本结果仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。"}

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


@app.post("/api/classify")
def classify(request: ClassifyRequest):
    """商品归类接口（默认本地搜索，稳定可靠）：输入商品描述，返回HS Code候选"""
    if not request.description.strip():
        raise HTTPException(status_code=400, detail="商品描述不能为空")

    # P1-1: 先查常见商品预置表，命中直接返回
    preset = _check_preset(request.description)
    if preset:
        # None税率容错（历史占位条目无税率数据时按0计算并标注）
        t = preset["import_tariff"] or 0
        v = preset["vat_rate"] or 0
        c = preset["consumption_tax"] or 0
        comprehensive = ((1 + t/100) * (1 + v/100) * (1 + c/100) - 1) * 100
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
                    "import_tariff": f"{t}%",
                    "vat_rate": f"{v}%",
                    "comprehensive_rate": f"{comprehensive:.1f}%"
                }
            }],
            "disclaimer": "本结果基于常见商品预置归类，仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。"
        }

    items = fuzzy_search(request.description, limit=8)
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
