"""回归测试：确保原有常见商品查询正常"""
import sys, os
sys.path.insert(0, os.path.dirname(__file__))
from main import app
from fastapi.testclient import TestClient

client = TestClient(app)

regression = ['手机', '笔记本电脑', '口红', '咖啡', '红酒', '保温杯', '蓝牙耳机', '充电宝', 't恤', '运动鞋']
print('=== 回归测试（原有常见商品）===')
for q in regression:
    r = client.post('/api/classify', json={'description': q})
    d = r.json()
    if d.get('recommendations'):
        top = d['recommendations'][0]
        name = top['name'][:18]
        print(f'  {q}: {top["hs_code"]} ({name}) mode={d.get("mode")}')
    else:
        print(f'  {q}: 无结果 mode={d.get("mode")} status={d.get("status")}')
