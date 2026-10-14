# -*- coding: utf-8 -*-
"""2026-09-29 扩大测试：覆盖1-97章代表商品 + 热点/禁限/工艺商品（期望以库内存在性为基准）"""
import sys, types, io, json, os

WORK = r"C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend"

cache_mod = types.ModuleType("cache")
for a in ("get_exact","get_semantic","put","get_stats"): setattr(cache_mod, a, lambda *x, **k: None)
sys.modules["cache"] = cache_mod
fastapi_mod = types.ModuleType("fastapi")
class _HTTPException(Exception): pass
class _F:
    def __init__(self,*a,**k): pass
    def add_middleware(self,*a,**k): pass
    def get(self,*a,**k):
        def d(f): return f
        return d
    def post(self,*a,**k):
        def d(f): return f
        return d
fastapi_mod.FastAPI=_F; fastapi_mod.HTTPException=_HTTPException; fastapi_mod.BaseModel=type("B",(),{}); fastapi_mod.CORSMiddleware=type("C",(),{})
sys.modules["fastapi"]=fastapi_mod
mw=types.ModuleType("fastapi.middleware"); sys.modules["fastapi.middleware"]=mw
cors=types.ModuleType("fastapi.middleware.cors"); cors.CORSMiddleware=fastapi_mod.CORSMiddleware; sys.modules["fastapi.middleware.cors"]=cors
dv=types.ModuleType("dotenv"); dv.load_dotenv=lambda *a,**k: None; sys.modules["dotenv"]=dv
pd=types.ModuleType("pydantic"); pd.BaseModel=type("B",(),{}); sys.modules["pydantic"]=pd
uv=types.ModuleType("uvicorn"); uv.run=lambda *a,**k: None; sys.modules["uvicorn"]=uv
lc=types.ModuleType("langchain_core"); lcp=types.ModuleType("langchain_core.prompts"); lcp.ChatPromptTemplate=type("CPT",(),{})
lct=types.ModuleType("langchain_core.tools")
def _tool(f): return f
lct.tool=_tool
lcm=types.ModuleType("langchain_core.messages")
for n in ("AIMessage","HumanMessage","ToolMessage"): setattr(lcm,n,type(n,(),{}))
lc.prompts=lcp; lc.tools=lct; lc.messages=lcm
sys.modules["langchain_core"]=lc; sys.modules["langchain_core.prompts"]=lcp; sys.modules["langchain_core.tools"]=lct; sys.modules["langchain_core.messages"]=lcm
lo=types.ModuleType("langchain_openai"); lo.ChatOpenAI=type("CO",(),{}); sys.modules["langchain_openai"]=lo

main_path = os.path.join(WORK, "main.py")
src = open(main_path, encoding="utf-8").read()
ns = {"__file__": main_path, "__name__": "__main__"}
exec(compile(src, "main.py", "exec"), ns)
search_hs_code = ns["search_hs_code"]
fuzzy_search = ns["fuzzy_search"]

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

# 商品清单：每章代表 + 热点/禁限/工艺。期望=章级(2位)+品目级(4位，库内核对)
ITEMS = [
# 01-10
("种马","0101"),("纯种繁殖用母猪","0103"),("冷冻牛肉","0202"),("鲜猪肉","0203"),
("冷冻鱿鱼","0307"),("盐渍海蜇","0308"),("脱脂奶粉","0402"),("酸奶","0403"),
("人发","0501"),("猪鬃","0502"),("鲜切玫瑰","0603"),("冷冻菠菜","0710"),
("鲜洋葱","0703"),("香蕉","0803"),("鲜葡萄","0806"),("咖啡豆","0901"),("绿茶","0902"),
("大米","1006"),("玉米","1005"),
# 11-20
("小麦面粉","1101"),("玉米淀粉","1108"),("大豆","1201"),("葵花籽","1206"),
("紫胶","1301"),("阿拉伯胶","1301"),("竹编材料","1401"),("花生油","1508"),
("橄榄油","1509"),("猪肉香肠","1601"),("虾仁罐头","1605"),("白砂糖","1701"),
("葡萄糖","1702"),("黑巧克力","1806"),("可可脂","1804"),("方便面","1902"),
("面包","1905"),("番茄酱","2002"),("糖水黄桃罐头","2008"),
# 21-30
("酱油","2103"),("啤酒","2203"),("葡萄酒","2204"),("茅台酒","2208"),("狗粮","2309"),
("雪茄","2402"),("烤烟","2401"),("水泥","2523"),("天然硫磺","2503"),("铁矿石","2601"),
("铜矿砂","2603"),("原油","2709"),("汽油","2710"),("液化天然气","2711"),("硫酸","2807"),
("烧碱","2815"),("乙烯","2901"),("甲醇","2905"),("阿司匹林","2918"),("维生素C","2936"),
# 31-40
("尿素","3102"),("复合肥","3105"),("乳胶漆","3209"),("红色颜料","3204"),("香水","3303"),
("洗发水","3305"),("香皂","3401"),("洗衣粉","3402"),("明胶","3503"),("干酪素","3501"),
("烟花","3604"),("安全火柴","3605"),("胶卷","3702"),("X光片","3701"),("杀虫剂","3808"),
("清洁剂","3402"),("塑料杯","3924"),("PVC管","3917"),("天然橡胶","4001"),("汽车轮胎","4011"),
# 41-50
("牛皮革","4104"),("羊皮革","4105"),("皮包","4202"),("皮带","4203"),("貂皮大衣","4303"),
("木板","4407"),("胶合板","4412"),("软木塞","4503"),("藤编家具","9403"),("木浆","4703"),
("复印纸","4802"),("瓦楞纸板","4808"),("图书","4901"),("地图","4905"),("蚕丝","5002"),
("丝织品","5007"),
# 51-60
("羊毛","5101"),("羊绒","5102"),("棉纱","5205"),("棉布","5208"),("亚麻纱","5306"),
("涤纶长丝","5402"),("腈纶短纤","5503"),("无纺布","5603"),("地毯","5703"),("毛巾布","5802"),
("涂层布","5903"),("针织面料","6001"),
# 61-70
("棉T恤","6109"),("西装","6203"),("连衣裙","6204"),("旧衣服","6309"),("N95口罩","6307"),
("运动鞋","6404"),("皮鞋","6403"),("棒球帽","6505"),("雨伞","6601"),("羽绒","0505"),
("大理石","6802"),("花岗岩","6802"),("瓷砖","6907"),("陶瓷餐具","6911"),("玻璃杯","7013"),
("汽车挡风玻璃","7007"),
# 71-80
("金项链","7113"),("钻石","7102"),("螺纹钢","7214"),("不锈钢板","7219"),("铁锅","7323"),
("铜线","7408"),("镍板","7506"),("铝箔","7607"),("铅板","7804"),("锌板","7905"),
("锡条","8003"),("钨丝","8101"),
# 81-90
("扳手","8204"),("剪刀","8213"),("挂锁","8301"),("洗衣机","8450"),("发动机","8407"),
("手机","8517"),("笔记本电脑","8471"),("锂电池","8507"),("空调","8415"),("火车车厢","8606"),
("小轿车","8703"),("电动车","8703"),("自行车","8712"),("客机","8802"),("无人机","8806"),
("货船","8901"),("显微镜","9011"),("体温计","9025"),("手表","9102"),("钢琴","9201"),
# 91-97
("猎枪","9303"),("办公桌","9403"),("床垫","9404"),("玩具车","9503"),("铅笔","9609"),
("纽扣","9606"),("油画","9701"),("邮票","4907"),
# 热点/工艺/争议/禁限
("抗原检测试剂","3822"),("一次性塑料餐具","3924"),("保温杯","9617"),("筋膜枪","9019"),
("扫地机器人","8508"),("空气炸锅","8516"),("电动剃须刀","8510"),("隐形眼镜","9001"),
("助听器","9021"),("电子烟","8543"),("管制刀具","8211"),("烟花爆竹","3604"),
("阿片","1302"),("毒鼠强","3808"),("石棉","2524"),("象牙","0507"),("穿山甲鳞片","0507"),
("犀牛角","0507"),("锂辉石","2530"),("稀土矿","2530"),("钛","8108"),("锆","8109"),
("硅","2804"),("多晶硅","2804"),("太阳能电池板","8541"),("碳纤维","6815"),("假发","6704"),
("隐形眼镜护理液","3307"),("漱口水","3306"),("防晒霜","3304"),("口红","3304"),
("胰岛素","3004"),("疫苗","3002"),
]

# 预检：期望品目在库内是否存在（缺失=该题跳过，记录待人工核）
with open(os.path.join(WORK,"data/hs_codes_full.json"),encoding="utf-8") as f:
    HS = json.load(f)
codes = set()
for it in HS:
    c = it.get("hs_code","")
    if c: codes.add(c.replace(".",""))
skip = []
for kw, exp4 in ITEMS:
    if not any(c.startswith(exp4) for c in codes):
        skip.append((kw, exp4))
print(f"预检：{len(ITEMS)}项，品目缺失待人工核 {len(skip)}项")
for s in skip: print("  SKIP", s)

pass_n = 0; fail = []
for kw, exp4 in ITEMS:
    if any(c.startswith(exp4) for c in codes):
        got = top_code(kw)
        got4 = (got or "").replace(".","")[:4]
        if got4 == exp4:
            pass_n += 1; print(f"  OK  {kw:12s} -> {got}")
        else:
            fail.append((kw, exp4, got)); print(f"  XX  {kw:12s} -> {got} (期望品目{exp4})")

total = len([1 for kw,e in ITEMS if any(c.startswith(e) for c in codes)])
print(f"\n===== 扩测汇总: 通过 {pass_n}/{total} 失败 {len(fail)} =====")
if fail:
    print("失败明细:")
    for kw, exp, got in fail:
        print(f"  {kw} -> {got} (期望{exp})")
