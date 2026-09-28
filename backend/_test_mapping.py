# -*- coding: utf-8 -*-
"""独立测试ALIAS_MAP和SUBJECT_MAP的匹配，不导入main.py"""
import re
import json

# 读取main.py中的ALIAS_MAP和SUBJECT_MAP
with open('main.py', 'r', encoding='utf-8') as f:
    content = f.read()

# 简单提取ALIAS_MAP的key列表（用正则匹配"key":）
alias_keys = re.findall(r'"([^"]+)":\s*\{\s*"hs_code"', content)
subject_keys = re.findall(r'"([^"]+)":\s*\[\s*"', content)

print(f"ALIAS_MAP共 {len(alias_keys)} 条")
print(f"SUBJECT_MAP共 {len(subject_keys)} 个主体词")

# 测试24道错题
test_cases = [
    ('水煮的盐水蘑菇', '2003'),
    ('盐渍海蜇', '0308'),
    ('冰鲜的挪威三文鱼片', '0304'),
    ('冷藏的大闸蟹', '0306'),
    ('盐腌后晒干的黑线鳕鱼片', '0305'),
    ('醉蟹', '0306.3391'),
    ('供食用的活珍珠鸡，重量2千克', '0105'),
    ('干的猪蹄筋', '0210'),
    ('奶粉', 'BROAD'),  # 宽泛词
    ('新鲜带皮整张牛皮', '4101'),
    ('雷达牌罐装灭蚊剂', '3808'),
    ('柴油机车发动机', '8408'),
    ('改良种用非洲鹅，2kg', '0105'),
    ('针织棉制女式紧身胸衣', '6212'),
    ('新鲜的牛肚', '0206'),
    ('不锈钢餐叉', '8215'),
    ('檀木制办公家具', '9403'),
    ('智能手机散件', '8517'),
    ('成套手工工具', '8206'),
    ('塑料肥皂盒', '3924'),
    ('带有橡皮的铅笔', '9609'),
    ('黑大豆种子', '1201'),
    ('自动上弦式的表芯散件', '9110'),
]

# 模拟_check_alias逻辑：最长key优先匹配
def check_alias(query):
    for key in sorted(alias_keys, key=len, reverse=True):
        if key in query:
            return key
    return None

passed = 0
failed = []
for query, expected in test_cases:
    if expected == 'BROAD':
        # 宽泛词检查
        if '奶粉' in query and '奶粉' in subject_keys:
            passed += 1
            print(f'  PASS: {query} -> 宽泛词多候选')
        else:
            failed.append((query, expected, 'not broad'))
            print(f'  FAIL: {query} -> 宽泛词未识别')
        continue
    
    matched_key = check_alias(query)
    if matched_key:
        # 从content中提取该key的hs_code
        pattern = rf'"{re.escape(matched_key)}":\s*\{{\s*"hs_code":\s*"([^"]+)"'
        m = re.search(pattern, content)
        if m and m.group(1).startswith(expected):
            passed += 1
            print(f'  PASS: {query} -> {m.group(1)} (匹配"{matched_key}")')
        else:
            code = m.group(1) if m else 'parse_error'
            failed.append((query, expected, code))
            print(f'  FAIL: {query} -> expected {expected}*, got {code} (匹配"{matched_key}")')
    else:
        failed.append((query, expected, 'no_match'))
        print(f'  FAIL: {query} -> 无匹配')

print(f'\n=== 结果: {passed}/{len(test_cases)} 通过 ===')
if failed:
    print(f'失败 {len(failed)} 题:')
    for q, e, g in failed:
        print(f'  - {q}: 期望{e}*, 实际{g}')
