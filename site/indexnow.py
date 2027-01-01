"""部署後把內容有變的網址通知 IndexNow（Bing 等搜尋引擎）。

建置後先跑 diff：把 sitemap 內每頁的內容雜湊寫成 _site/indexnow-state.json，
和線上那一份比對，列出這次有變的網址；部署完成再跑 submit 送出。
線上狀態檔就是上次部署的紀錄，不用另外存檔。
"""
import argparse
import hashlib
import json
import re
import sys
import urllib.error
import urllib.request
from html import unescape
from pathlib import Path
from xml.etree import ElementTree as ET

# IndexNow 的金鑰依規格要公開放在網站根目錄，只用來證明送件者管理這個網站，不是機密。
KEY = "8f3c1d5e7a9b4c26b0e4d7f1a35c6892"
ENDPOINT = "https://api.indexnow.org/indexnow"
STATE_FILE = "indexnow-state.json"
USER_AGENT = "macshop-indexnow/1.0"  # Cloudflare 會擋 Python-urllib 的預設 User-Agent
SITEMAP_NS = "{http://www.sitemaps.org/schemas/sitemap/0.9}"


def sitemap_urls(site_dir):
    root = ET.parse(Path(site_dir) / "sitemap.xml").getroot()
    return [loc.text for loc in root.iter(SITEMAP_NS + "loc")]


def page_file(site_dir, url, site_url):
    """公開網址對應的建置檔：目錄網址是 index.html，機型頁網址不含 .html。"""
    path = url[len(site_url):]
    return Path(site_dir) / (path + "index.html" if not path or path.endswith("/") else path + ".html")


def content_hash(html):
    """只看標題、摘要與可見文字；每次回訪都會變的檢查時間不算內容變動。"""
    description = re.search(r'<meta name="description" content="([^"]*)"', html)
    text = re.sub(r"<(script|style)\b.*?</\1>", " ", html, flags=re.S | re.I)
    text = unescape(re.sub(r"<[^>]+>", " ", text) + " " + (description[1] if description else ""))
    text = re.sub(r"\d{4}-\d{2}-\d{2} \d{2}:\d{2}(:\d{2})?", "", text)
    return hashlib.sha256(" ".join(text.split()).encode("utf-8")).hexdigest()[:16]


def site_state(site_dir):
    urls = sitemap_urls(site_dir)
    site_url = urls[0]  # sitemap 第一筆固定是首頁
    return {url: content_hash(page_file(site_dir, url, site_url).read_text(encoding="utf-8")) for url in urls}


def changed_urls(current, previous):
    """新增或內容有變的網址，加上從 sitemap 移除的網址（讓搜尋引擎重新確認）。"""
    return [u for u in current if previous.get(u) != current[u]] + [u for u in previous if u not in current]


def live_state(site_url, opener=urllib.request.urlopen):
    """讀線上狀態檔；404 代表第一次使用，回傳空的。其他錯誤往外丟，避免誤把全站重送。"""
    request = urllib.request.Request(site_url + STATE_FILE, headers={"User-Agent": USER_AGENT, "Cache-Control": "no-cache"})
    try:
        with opener(request, timeout=30) as response:
            return json.loads(response.read().decode("utf-8"))
    except urllib.error.HTTPError as error:
        if error.code == 404:
            return {}
        raise


def prepare(site_dir, out_file, opener=urllib.request.urlopen):
    """寫出金鑰檔、狀態檔與這次要送的網址。讀不到線上狀態時不送，但照常部署。"""
    site = Path(site_dir)
    current = site_state(site)
    (site / f"{KEY}.txt").write_text(KEY, encoding="utf-8")
    (site / STATE_FILE).write_text(json.dumps(current, indent=0), encoding="utf-8")
    try:
        urls = changed_urls(current, live_state(next(iter(current)), opener))
    except (OSError, ValueError) as error:
        print(f"::warning::IndexNow 讀不到線上狀態，這次不送：{error}")
        urls = []
    Path(out_file).write_text("\n".join(urls), encoding="utf-8")
    print(f"[INDEXNOW] {len(current)} 頁中有 {len(urls)} 頁要通知")
    return urls


def submit(out_file, opener=urllib.request.urlopen):
    urls = Path(out_file).read_text(encoding="utf-8").split()
    if not urls:
        print("[INDEXNOW] 沒有變動，不送")
        return None
    host = urls[0].split("/")[2]
    payload = {"host": host, "key": KEY, "keyLocation": f"https://{host}/{KEY}.txt", "urlList": urls}
    request = urllib.request.Request(ENDPOINT, data=json.dumps(payload).encode("utf-8"), method="POST",
                                     headers={"Content-Type": "application/json; charset=utf-8", "User-Agent": USER_AGENT})
    with opener(request, timeout=30) as response:
        print(f"[INDEXNOW] 送出 {len(urls)} 個網址，HTTP {response.status}")
        return response.status


def main():
    ap = argparse.ArgumentParser(description="通知 IndexNow 內容有變的網址")
    ap.add_argument("action", choices=["diff", "submit"])
    ap.add_argument("--site", default="_site")
    ap.add_argument("--urls", required=True, help="要通知的網址清單檔")
    args = ap.parse_args()
    if args.action == "diff":
        prepare(args.site, args.urls)
    else:
        submit(args.urls)


if __name__ == "__main__":
    sys.exit(main())
