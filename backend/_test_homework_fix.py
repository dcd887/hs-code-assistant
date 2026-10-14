# -*- coding: utf-8 -*-
import sys, io
sys.stdout = io.TextIOWrapper(sys.stdout.buffer, encoding='utf-8')
sys.path.insert(0, r'C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend')
import main

cases = [
    ("重15公斤的新鲜带毛整张牛皮", "4101.2019"),
    ("\u201c雷达\u201d牌罐装灭蚊剂", "3808.9119"),
    ("改良种用非洲鹅，2公斤", "0105.9910"),
    ("针织棉制女式紧身胸衣", "6212.9090"),
    ("新鲜的牛肚", "0504.0029"),
    ("塑料肥皂盒，内装一块肥皂", "3401.1910"),
    ("自动上弦式的表芯散件", "9110.1100"),
]
ok = 0
for desc, expect in cases:
    p = main._check_preset(desc)
    got = p["hs_code"] if p else None
    mark = "OK " if got == expect else "FAIL"
    if got == expect: ok += 1
    print(f"[{mark}] {desc}  => {got}  (期望 {expect})")

# 邮箱检查
import re
src = open(r'C:\Users\kjds\Desktop\06-学习\hs-code-ai-assistant\backend\main.py', encoding='utf-8').read()
print("example.com 残留:", "contact@example.com" in src)
print("真实邮箱已写入:", "hq15012670635@163.com" in src)
print(f"\n命中 {ok}/{len(cases)}")
