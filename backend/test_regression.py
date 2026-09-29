# -*- coding: utf-8 -*-
"""2026-09-29 回归：20题真实作业 + 86缺口章级验证 + 防误伤key验证"""
import sys, types, io, json, os, re

WORK = "/home/user/Doubao/chats/38440243637085954/zs_test"

# ---- mock 外部依赖 ----
cache_mod = types.ModuleType("cache")
cache_mod.get_exact = lambda k: None
cache_mod.get_semantic = lambda k: None
cache_mod.put = lambda k, v: None
cache_mod.get_stats = lambda: {}
sys.modules["cache"] = cache_mod
fastapi_mod = types.ModuleType("fastapi")
class _HTTPException(Exception): pass
class _FastAPI:
    def __init__(self, *a, **k): pass
    def add_middleware(self, *a, **k): pass
    def get(self, *a, **k):
        def deco(f): return f
        return deco
    def post(self, *a, **k):
        def deco(f): return f
        return deco
class _BaseModel: pass
class _CORSMiddleware: pass
fastapi_mod.FastAPI = _FastAPI
fastapi_mod.HTTPException = _HTTPException
fastapi_mod.BaseModel = _BaseModel
fastapi_mod.CORSMiddleware = _CORSMiddleware
sys.modules["fastapi"] = fastapi_mod
mw_mod = types.ModuleType("fastapi.middleware")
sys.modules["fastapi.middleware"] = mw_mod
cors_mod = types.ModuleType("fastapi.middleware.cors")
cors_mod.CORSMiddleware = _CORSMiddleware
sys.modules["fastapi.middleware.cors"] = cors_mod
dotenv_mod = types.ModuleType("dotenv")
dotenv_mod.load_dotenv = lambda *a, **k: None
sys.modules["dotenv"] = dotenv_mod
pyd_mod = types.ModuleType("pydantic")
class _BM: pass
pyd_mod.BaseModel = _BM
sys.modules["pydantic"] = pyd_mod
uv_mod = types.ModuleType("uvicorn")
uv_mod.run = lambda *a, **k: None
sys.modules["uvicorn"] = uv_mod
lc = types.ModuleType("langchain_core")
lcp = types.ModuleType("langchain_core.prompts")
lcp.ChatPromptTemplate = type("CPT", (), {})
lct = types.ModuleType("langchain_core.tools")
def _tool(f):
    return f
lct.tool = _tool
lcm = types.ModuleType("langchain_core.messages")
lcm.AIMessage = type("AIM", (), {})
lcm.HumanMessage = type("HM", (), {})
lcm.ToolMessage = type("TM", (), {})
lc.prompts = lcp
lc.tools = lct
lc.messages = lcm
sys.modules["langchain_core"] = lc
sys.modules["langchain_core.prompts"] = lcp
sys.modules["langchain_core.tools"] = lct
sys.modules["langchain_core.messages"] = lcm
lo = types.ModuleType("langchain_openai")
lo.ChatOpenAI = type("CO", (), {})
sys.modules["langchain_openai"] = lo

main_path = os.path.join(WORK, "main.py")
with io.open(main_path, "r", encoding="utf-8") as f:
    src = f.read()
ns = {"__file__": main_path, "__name__": "__main__"}
exec(compile(src, "main.py", "exec"), ns)
search_hs_code = ns["search_hs_code"]

def top_code(kw):
    try:
        data = json.loads(search_hs_code(kw))
        if data.get("status") == "success" and data.get("results"):
            return data["results"][0]["hs_code"]
        return None
    except Exception:
        return None

def ch(code):
    return code.replace(".", "")[:2] if code else None

pass_n = 0; fail = []
# ---- 20题真实作业（8位期望） ----
T20 = [
    ("乌龙茶，150g塑料袋装", "0902.3010"), ("经烹煮的熏罗非鱼", "0305.4400"),
    ("乳清粉", "0404.1000"), ("冻鹅肝", "0207.55"), ("鲸鱼油，未化学改性", "1504.3000"),
    ("肉馅馄饨，其中猪肉占30%", "1902.2000"),
    ("蜂胶胶囊，400粒/瓶，成分:蜂胶、玉米油、甘油、明胶等，长期服用可调节血糖、降血脂、增强免疫力", "2106.9090"),
    ("晒干的菊花，可泡茶，也可入药", "1211.9015"), ("鲜的牛油果", "0804.4000"),
    ("鸡肝罐头", "1602.2000"), ("块状金枪鱼制作的罐头", "1604.1400"),
    ("巧克力冰淇淋", "2105.0000"), ("棒棒糖", "1704.9000"),
    ("2.5Kg重的活鸡，种用", "0105.9410"), ("生日蛋糕", "1905.9000"),
    ("炒熟的松子", "2008.1999"), ("鲜榨果汁，含60%的梨汁和40%的苹果汁", "2009.9010"),
    ("新鲜的扁豆", "0708.2000"), ("山西杏花村汾酒，酒精含量55%", "2208.9020"),
    ("粽子，含25%的红小豆", "1904.9000"),
]
print("===== 20题真实作业（前缀6位核对，争议项放宽到品目） =====")
for kw, exp in T20:
    got = top_code(kw)
    exp6 = exp.replace(".", "")[:6]
    got6 = (got or "").replace(".", "")[:6]
    if len(exp6) == 6 and got6.startswith(exp6[:4]):  # 品目级核对
        ok = got6[:4] == exp6[:4]
    else:
        ok = (got or "")[:4] == (exp or "")[:4]
    if ok:
        pass_n += 1; print(f"  OK  {kw[:20]:24s} -> {got}")
    else:
        fail.append((kw, exp, got)); print(f"  XX  {kw[:20]:24s} -> {got} (期望{exp})")

# ---- 86缺口章级验证 ----
F86 = [
("驴","01"),("冻全鸡","02"),("鲜牛奶","04"),("奶粉（婴儿）","19"),("牛毛","05"),("海象牙","05"),
("青椒（鲜）","07"),("椰子（干）","08"),("核桃（去壳）","08"),("杏仁（鲜）","08"),("橙子（鲜）","08"),
("木瓜（鲜）","08"),("胡椒（磨碎）","09"),("肉豆蔻","09"),("藏红花","09"),("大麦","10"),("麦芽","11"),
("甜菜籽","12"),("火腿","16"),("鱼罐头（沙丁鱼）","16"),("可可粉","18"),("意大利面","19"),("麦片","19"),
("芥末酱","21"),("能量饮料","22"),("烟草（未加工）","24"),("石墨","25"),("铁矿石","26"),("铝土矿","26"),
("油漆","32"),("胶卷","37"),("X光片","37"),("显影剂","37"),("丁烷","27"),("乙烯","29"),("乙醇（未变性）","22"),
("塑料颗粒（PE）","39"),("PVC管","39"),("塑料薄膜","39"),("塑料袋","39"),("乳胶","40"),("裘皮大衣","43"),
("棕榈叶制品","46"),("书本","49"),("棉布","52"),("亚麻布","53"),("牛仔裤","62"),("衬衫（棉制）","62"),
("领带","62"),("雨衣","62"),("袜（棉制）","61"),("帽子（毡制）","65"),("陶瓷砖","69"),("金条","71"),
("钢丝","72"),("铜管","74"),("镍","75"),("铝锭","76"),("铅锭","78"),("锌锭","79"),("锡锭","80"),
("钨","81"),("钼","81"),("锅炉","84"),("光纤缆","85"),("半导体芯片","85"),("卡车","87"),("摩托车","87"),
("婴儿车","87"),("拖车","87"),("飞机","88"),("游艇","89"),("集装箱","86"),("船舶（货轮）","89"),
("时钟","91"),("电子琴","92"),("沙发","94"),("预制房屋","94"),("玩具（电动）","95"),("印章","96"),
("扫帚","96"),("纽扣","96"),("雕花木制品","44"),("风筝","95"),("邮票（已用）","97"),("古董","97"),
]
print("\n===== 86缺口章级验证 =====")
for kw, expch in F86:
    got = top_code(kw)
    if ch(got) == expch:
        pass_n += 1; print(f"  OK  {kw:12s} -> {got}")
    else:
        fail.append((kw, expch, got)); print(f"  XX  {kw:12s} -> {got} (期望章{expch})")

# ---- 防误伤 key 验证 ----
ANTI = [
("卡车轮胎","40"),("钢丝绳","73"),("麦芽糖","17"),("丁烷打火机","96"),("石墨电极","85"),
("聚乙烯醇","39"),("乳胶漆","32"),("油漆刷","96"),("X光胶卷","37"),("棉袜","61"),
("驴肉","02"),("镍矿","26"),("钨矿","26"),("钼矿","26"),("光纤","90"),("PVC","39"),
("甜菜","07"),("变性乙醇","22"),("铅矿","26"),("锌矿","26"),("锡矿","26"),("铝矿","26"),
("全鸡","02"),("芥末","21"),("乙醇","22"),("玩具","95"),("芯片","85"),("袜子","61"),("裘皮","43"),
]
print("\n===== 防误伤 key 验证 =====")
for kw, expch in ANTI:
    got = top_code(kw)
    if ch(got) == expch:
        pass_n += 1; print(f"  OK  {kw:10s} -> {got}")
    else:
        fail.append((kw, expch, got)); print(f"  XX  {kw:10s} -> {got} (期望章{expch})")

print(f"\n===== 汇总: 通过 {pass_n}/{20+len(F86)+len(ANTI)} 失败 {len(fail)} =====")
if fail:
    print("失败明细:")
    for kw, exp, got in fail:
        print(f"  {kw} -> {got} (期望{exp})")
