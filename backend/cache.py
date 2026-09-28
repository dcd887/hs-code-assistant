"""
税则通 - 语义缓存模块
精确缓存 + bigram Jaccard 语义相似度缓存
减少重复查询的API调用，降低成本和延迟
"""
import re
import time
from collections import OrderedDict

# 缓存配置
MAX_CACHE_SIZE = 500          # 最多缓存500条
SEMANTIC_THRESHOLD = 0.55     # 语义相似度阈值（bigram Jaccard）
CACHE_TTL = 86400 * 7         # 缓存7天

# 内存缓存（OrderedDict实现LRU）
_exact_cache = OrderedDict()   # 精确匹配: query -> result
_semantic_cache = OrderedDict()  # 语义缓存: query -> result


def _normalize(text: str) -> str:
    """标准化文本：去标点、去空格、小写"""
    if not text:
        return ""
    text = text.lower().strip()
    text = re.sub(r'[^\w\u4e00-\u9fff]', '', text)
    return text


def _bigrams(text: str) -> set:
    """提取bigram集合"""
    text = _normalize(text)
    if len(text) < 2:
        return {text} if text else set()
    return {text[i:i+2] for i in range(len(text) - 1)}


def _jaccard(set1: set, set2: set) -> float:
    """Jaccard相似度"""
    if not set1 or not set2:
        return 0.0
    intersection = len(set1 & set2)
    union = len(set1 | set2)
    return intersection / union if union > 0 else 0.0


def _is_expired(timestamp: float) -> bool:
    """检查是否过期"""
    return (time.time() - timestamp) > CACHE_TTL


def get_exact(query: str) -> dict | None:
    """精确匹配查询"""
    key = _normalize(query)
    if key in _exact_cache:
        entry = _exact_cache[key]
        if not _is_expired(entry["time"]):
            _exact_cache.move_to_end(key)
            return entry["result"]
        else:
            del _exact_cache[key]
    return None


def get_semantic(query: str) -> tuple[dict | None, str | None]:
    """语义匹配查询，返回(结果, 匹配的缓存key)"""
    query_bigrams = _bigrams(query)
    if not query_bigrams:
        return None, None

    best_match = None
    best_score = 0.0
    best_key = None

    for key, entry in list(_semantic_cache.items()):
        if _is_expired(entry["time"]):
            del _semantic_cache[key]
            continue
        score = _jaccard(query_bigrams, entry["bigrams"])
        if score > best_score:
            best_score = score
            best_match = entry["result"]
            best_key = key

    if best_score >= SEMANTIC_THRESHOLD and best_match:
        _semantic_cache.move_to_end(best_key)
        return best_match, best_key
    return None, None


def put(query: str, result: dict):
    """写入缓存（同时写精确和语义缓存）"""
    key = _normalize(query)
    if not key:
        return

    entry = {"result": result, "time": time.time()}
    _exact_cache[key] = entry
    _exact_cache.move_to_end(key)

    semantic_entry = {"result": result, "time": time.time(), "bigrams": _bigrams(query)}
    _semantic_cache[key] = semantic_entry
    _semantic_cache.move_to_end(key)

    # LRU淘汰
    while len(_exact_cache) > MAX_CACHE_SIZE:
        _exact_cache.popitem(last=False)
    while len(_semantic_cache) > MAX_CACHE_SIZE:
        _semantic_cache.popitem(last=False)


def get_stats() -> dict:
    """获取缓存统计"""
    return {
        "exact_count": len(_exact_cache),
        "semantic_count": len(_semantic_cache),
        "max_size": MAX_CACHE_SIZE,
        "semantic_threshold": SEMANTIC_THRESHOLD,
    }


def clear():
    """清空缓存"""
    _exact_cache.clear()
    _semantic_cache.clear()
