"""税则通检索层优化测试——9道真实错题验证"""
import sys
import os
sys.path.insert(0, os.path.dirname(__file__))

from main import app, ClassifyRequest
from fastapi.testclient import TestClient

client = TestClient(app)

TEST_CASES = [
    {"query": "水煮的盐水蘑菇", "expected_prefix": "2003", "desc": "EXT-001 工艺词缺失"},
    {"query": "盐渍海蜇", "expected_prefix": "0308", "desc": "EXT-002 工艺词缺失"},
    {"query": "冰鲜的挪威三文鱼片", "expected_prefix": "0304", "desc": "EXT-003 形态词被忽略"},
    {"query": "冷藏的大闸蟹", "expected_prefix": "0306", "desc": "EXT-004 主体词被忽略"},
    {"query": "盐腌后晒干的黑线鳕鱼片", "expected_prefix": "0305", "desc": "EXT-005 工艺词缺失"},
    {"query": "醉蟹", "expected_prefix": "0306", "desc": "EXT-006 俗称缺失"},
    {"query": "供食用的活珍珠鸡，重量2千克", "expected_prefix": "0105", "desc": "EXT-007 状态词被忽略"},
    {"query": "干的猪蹄筋", "expected_prefix": "0210", "desc": "EXT-008 状态词误导"},
    {"query": "奶粉", "expected_prefix": "BROAD", "desc": "EXT-009 宽泛词需多候选"},
]

def run_tests():
    passed = 0
    failed = 0
    print("=" * 70)
    print("税则通检索层优化测试（9道真实错题）")
    print("=" * 70)

    for i, tc in enumerate(TEST_CASES, 1):
        try:
            resp = client.post("/api/classify", json={"description": tc["query"]})
            data = resp.json()
            status = data.get("status", "")
            mode = data.get("mode", "")
            recs = data.get("recommendations", [])

            if tc["expected_prefix"] == "BROAD":
                # 宽泛词测试：检查是否返回need_clarification且有多个候选
                if status == "need_clarification" and len(recs) >= 2:
                    codes = [r["hs_code"] for r in recs]
                    has_0402 = any(c.startswith("0402") for c in codes)
                    has_1901 = any(c.startswith("1901") for c in codes)
                    if has_0402 and has_1901:
                        result = "PASS"
                        passed += 1
                        detail = f"多候选({len(recs)}个): {', '.join(codes[:3])}"
                    else:
                        result = "FAIL"
                        failed += 1
                        detail = f"候选不全: {codes}"
                else:
                    result = "FAIL"
                    failed += 1
                    detail = f"未返回多候选, status={status}, recs={len(recs)}"
            else:
                if recs:
                    top_code = recs[0]["hs_code"]
                    if top_code.startswith(tc["expected_prefix"]):
                        result = "PASS"
                        passed += 1
                        detail = f"→ {top_code} ({recs[0]['name'][:20]})"
                    else:
                        result = "FAIL"
                        failed += 1
                        top3 = [r["hs_code"] for r in recs[:3]]
                        detail = f"首条={top_code}, 期望前缀={tc['expected_prefix']}, top3={top3}"
                else:
                    result = "FAIL"
                    failed += 1
                    detail = f"无结果, status={status}, suggestions={data.get('suggestions', [])}"
        except Exception as e:
            result = "ERROR"
            failed += 1
            detail = f"异常: {e}"

        print(f"\n[{i}/9] {tc['desc']}")
        print(f"    输入: {tc['query']}")
        print(f"    结果: {result} — {detail}")

    print("\n" + "=" * 70)
    print(f"测试完成: {passed}/9 通过, {failed}/9 失败")
    print("=" * 70)
    return failed == 0

if __name__ == "__main__":
    success = run_tests()
    sys.exit(0 if success else 1)
