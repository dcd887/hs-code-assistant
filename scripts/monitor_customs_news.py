"""
海关公告监测脚本
功能：定时抓取海关总署/财政部税则公告，发现新公告时发邮件通知
用法：python monitor_customs_news.py
建议：每天运行1次（可配Windows任务计划程序）
"""

import json
import os
import re
import smtplib
from email.mime.text import MIMEText
from email.header import Header
from datetime import datetime
from urllib.request import urlopen, Request
from urllib.error import URLError

# ========== 配置 ==========
STATE_FILE = os.path.join(os.path.dirname(__file__), "monitor_state.json")

# 监测目标：名称 + 公告列表页URL + 提取公告条目的正则
SOURCES = [
    {
        "name": "海关总署-公告",
        "url": "http://www.customs.gov.cn/customs/302249/zfxxgk/2799825/302274/index.html",
        "pattern": r'<a[^>]*href="([^"]+)"[^>]*title="([^"]+)"',
    },
    {
        "name": "财政部-税则政策",
        "url": "https://gss.mof.gov.cn/gzdt/zhengcefabu/",
        "pattern": r'<a[^>]*href="([^"]+)"[^>]*>([^<]+)</a>',
    },
]

# 邮件配置（用你的163邮箱发通知）
SMTP_SERVER = "smtp.163.com"
SMTP_PORT = 465
SENDER_EMAIL = "hq15012670635@163.com"
SENDER_PASSWORD = ""  # 163邮箱授权码（不是登录密码），需要在163邮箱设置里开启SMTP并获取授权码
RECEIVER_EMAIL = "hq15012670635@163.com"

# 请求头（模拟浏览器，避免被反爬）
HEADERS = {
    "User-Agent": "Mozilla/5.0 (Windows NT 10.0; Win64; x64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120.0.0.0 Safari/537.36",
    "Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8",
    "Accept-Language": "zh-CN,zh;q=0.9",
}


def load_state():
    """加载上次监测状态"""
    if os.path.exists(STATE_FILE):
        with open(STATE_FILE, "r", encoding="utf-8") as f:
            return json.load(f)
    return {"last_check": "", "seen_titles": []}


def save_state(state):
    """保存监测状态"""
    with open(STATE_FILE, "w", encoding="utf-8") as f:
        json.dump(state, f, ensure_ascii=False, indent=2)


def fetch_page(url, timeout=15):
    """抓取网页内容"""
    try:
        req = Request(url, headers=HEADERS)
        with urlopen(req, timeout=timeout) as resp:
            return resp.read().decode("utf-8", errors="ignore")
    except URLError as e:
        print(f"  [WARN] 抓取失败 {url}: {e}")
        return ""
    except Exception as e:
        print(f"  [ERROR] 抓取异常 {url}: {e}")
        return ""


def extract_announcements(html, pattern):
    """从HTML中提取公告标题和链接"""
    results = []
    if not html:
        return results
    matches = re.findall(pattern, html)
    for href, title in matches:
        title = title.strip()
        if not title or len(title) < 5:
            continue
        # 过滤导航栏等非公告内容
        if any(kw in title for kw in ["首页", "登录", "注册", "更多", "下一页", "上一页"]):
            continue
        # 补全相对链接
        if href.startswith("/"):
            href = "http://www.customs.gov.cn" + href
        elif href.startswith("./"):
            href = href[2:]
        results.append({"title": title, "url": href})
    return results[:20]  # 只取最新20条


def send_email(new_items):
    """发送邮件通知"""
    if not SENDER_PASSWORD:
        print("[WARN] 未配置邮箱授权码，跳过邮件发送")
        print("       请在163邮箱设置→POP3/SMTP/IMAP中开启SMTP服务，获取授权码后填入 SENDER_PASSWORD")
        return False

    body = "检测到海关相关官网有新公告，请查看是否影响税则知识库：\n\n"
    for source_name, items in new_items:
        body += f"【{source_name}】\n"
        for item in items:
            body += f"  • {item['title']}\n    {item['url']}\n"
        body += "\n"
    body += f"监测时间：{datetime.now().strftime('%Y-%m-%d %H:%M:%S')}\n"
    body += "如公告涉及税则调整，请更新 hs_codes_full.json 后重新部署。\n"

    msg = MIMEText(body, "plain", "utf-8")
    msg["From"] = Header(f"税则通-公告监测 <{SENDER_EMAIL}>", "utf-8")
    msg["To"] = RECEIVER_EMAIL
    msg["Subject"] = Header(f"【税则通】检测到{sum(len(v) for _, v in new_items)}条新公告", "utf-8")

    try:
        with smtplib.SMTP_SSL(SMTP_SERVER, SMTP_PORT) as server:
            server.login(SENDER_EMAIL, SENDER_PASSWORD)
            server.sendmail(SENDER_EMAIL, [RECEIVER_EMAIL], msg.as_string())
        print("[OK] 邮件通知已发送")
        return True
    except Exception as e:
        print(f"[ERROR] 邮件发送失败: {e}")
        return False


def main():
    print(f"=== 海关公告监测 {datetime.now().strftime('%Y-%m-%d %H:%M:%S')} ===")

    state = load_state()
    seen_titles = set(state.get("seen_titles", []))
    new_items = []

    for source in SOURCES:
        print(f"\n监测: {source['name']}")
        html = fetch_page(source["url"])
        announcements = extract_announcements(html, source["pattern"])
        print(f"  抓取到 {len(announcements)} 条公告")

        source_new = []
        for item in announcements:
            if item["title"] not in seen_titles:
                source_new.append(item)
                seen_titles.add(item["title"])

        if source_new:
            print(f"  发现 {len(source_new)} 条新公告!")
            new_items.append((source["name"], source_new))
        else:
            print("  无新公告")

    if new_items:
        print(f"\n共发现 {sum(len(v) for _, v in new_items)} 条新公告，发送通知...")
        send_email(new_items)
    else:
        print("\n所有来源均无新公告")

    # 保存状态（只保留最近500条标题，避免文件过大）
    state["last_check"] = datetime.now().isoformat()
    state["seen_titles"] = list(seen_titles)[-500:]
    save_state(state)
    print("\n监测完成，状态已保存")


if __name__ == "__main__":
    main()
