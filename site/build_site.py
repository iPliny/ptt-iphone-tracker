"""PTT MacShop交易觀測：把 data/ 的 CSV 整理成網站用的 JSON，並複製靜態檔到輸出目錄。

首頁讀 data.json（只帶首頁用得到的欄位），每個機型頁讀 models/<slug>.json（只帶該機型）。

只用標準函式庫，不需網路。執行：
    python site/build_site.py            # 輸出到 _site/
    python site/build_site.py --out dist
預覽：
    python -m http.server -d _site 8000
"""
import argparse
import csv
import json
import os
import shutil
import statistics
from decimal import Decimal, ROUND_HALF_UP
from pathlib import Path
from xml.sax.saxutils import escape
from datetime import date, datetime, timedelta, timezone

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
SITE_DIR = os.path.join(ROOT, "site")
DATA_DIR = os.path.join(ROOT, "data")
STATIC_FILES = ["favicon.svg", "og.png", "index.html", "model.html", "common.js", "app.js", "model.js", "watchlist.js", "style.css",
                "prices.js", "prices.css", "official-prices.json"]
TAIPEI = timezone(timedelta(hours=8))
SITE_URL = "https://macshop.crawlsnek.com/"  # sitemap、robots 與 HTML 中繼資料共用的正式網址

TRACKED_STATUSES = {"在售", "交易中", "已售出", "已刪除", "逾期未售"}
EXPIRE_DAYS = 90    # 和 tracker.py 的 STALE_DAYS 相同：發文滿這麼多天沒賣掉就是「逾期未售」，當天下架
MULTI_STATUS = "多品項"  # 一篇賣多支時拆出的 iPhone：只算刊登數與刊登價
MAX_DAYS = 90       # 每日序列最多保留幾天
PUBLIC_EVENT_TYPES = {"價格變動", "狀態變更"}  # 機型改價與首頁期間清單使用


def read_csv(path):
    if not os.path.exists(path):
        return []
    with open(path, encoding="utf-8-sig", newline="") as f:
        return list(csv.DictReader(f))


def to_int(value):
    try:
        return int(float(str(value).replace(",", "").strip()))
    except (TypeError, ValueError):
        return None


def to_float(value):
    try:
        return float(value)
    except (TypeError, ValueError):
        return None


def day_of(ts):
    """'2026-03-26 18:16:25' → '2026-03-26'；格式不對回傳 None。"""
    ts = (ts or "").strip()
    try:
        return datetime.strptime(ts[:10], "%Y-%m-%d").date().isoformat()
    except ValueError:
        return None


def sold_time(r):
    """售出時間：有售出天數（觀測或推估）就用發文時間加天數，否則退回偵測到售出的時間。"""
    days = to_float(r.get("days_to_sell"))
    try:
        posted = datetime.strptime((r.get("post_time") or "").strip(), "%Y-%m-%d %H:%M:%S")
    except ValueError:
        posted = None
    if days is not None and posted is not None:
        return (posted + timedelta(days=days)).strftime("%Y-%m-%d %H:%M:%S")
    return r.get("sold_detected_at", "")


def clean_listing(r):
    sold = r.get("status") == "已售出"
    return {
        "url": r.get("source_url", ""),
        "post_time": r.get("post_time", ""),
        "title": r.get("title", ""),
        "status": r.get("status", ""),
        "model": r.get("model", ""),
        "storage": r.get("storage", ""),
        "color": r.get("color", ""),
        "brand_new": r.get("全新未拆封機", "") == "是",
        "battery": to_int(r.get("battery_health")),
        "price": to_int(r.get("price")),
        "pm_count": to_int(r.get("private_msg_count")),
        "first_price": to_int(r.get("first_price")),
        "warranty": r.get("warranty", ""),
        "notes": r.get("notes", ""),
        "sold_at": sold_time(r) if sold else "",
        "sold_detected_at": r.get("sold_detected_at", ""),
        "days_to_sell": to_float(r.get("days_to_sell")),
        "days_basis": r.get("days_to_sell_basis", ""),  # 觀測／推估／無法推估；舊資料為空
        "first_seen": r.get("first_seen", ""),
        "last_checked": r.get("last_checked", ""),
        "last_edit_at": r.get("last_edit_at", ""),
    }


def load_multi_items(data_dir):
    """multi_items.csv 的每支 iPhone，轉成和 clean_listing 相同的格式（狀態固定為「多品項」）。"""
    return [clean_listing({**r, "status": MULTI_STATUS})
            for r in read_csv(os.path.join(data_dir, "multi_items.csv"))]


def load_priced(raw, data_dir):
    """單支刊登與多品項拆出的 iPhone 一起剔除異常價格；回傳 (單支刊登, 多品項)。"""
    listings = [clean_listing(r) for r in raw if r.get("status") in TRACKED_STATUSES]
    multi = load_multi_items(data_dir)
    drop_price_outliers(listings + multi)
    return listings, multi


OUTLIER_MIN_SAMPLES = 5   # 同組至少幾筆才判斷價格是否異常
OUTLIER_LOW, OUTLIER_HIGH = 0.5, 2.0  # 低於中位數一半、高於兩倍視為抓錯


def price_references(listings):
    """判斷異常價格用的參考中位數：同型號、同容量、同為全新或二手；那組不到 5 筆時改用同型號。
    回傳 ref(model, storage, brand_new) → 中位數或 None。"""
    def medians(key):
        groups = {}
        for r in listings:
            if r["price"] and r["model"]:
                groups.setdefault(key(r), []).append(r["price"])
        return {k: statistics.median(v) for k, v in groups.items() if len(v) >= OUTLIER_MIN_SAMPLES}

    fine = medians(lambda r: (r["model"], r["storage"], r["brand_new"]))
    coarse = medians(lambda r: (r["model"], r["brand_new"]))
    return lambda model, storage, brand_new: fine.get((model, storage, brand_new)) or coarse.get((model, brand_new))


def is_outlier(price, med):
    return bool(med) and not (OUTLIER_LOW * med <= price <= OUTLIER_HIGH * med)


def price_outliers(listings):
    """明顯不合理的價格（多半是把日期、保固期限抓成售價）：回傳 [(文章, 參考中位數)]。"""
    ref = price_references(listings)
    out = []
    for r in listings:
        if not (r["price"] and r["model"]):
            continue
        med = ref(r["model"], r["storage"], r["brand_new"])
        if is_outlier(r["price"], med):
            out.append((r, med))
    return out


def drop_price_outliers(listings):
    """異常價格不公開：價格改為 None，不列入統計與圖表（紀錄見 write_outlier_report）。"""
    for r, _ in price_outliers(listings):
        r["price"] = None
    return listings


def implausible_price_change(e):
    """降幅超過一半或漲幅超過一倍的改價，多半是某次價格抓錯，不公開。"""
    if e.get("event") != "價格變動":
        return False
    try:
        a, b = (to_int(x) for x in (e.get("detail") or "").split("→"))
    except ValueError:
        return False
    return bool(a and b) and not (OUTLIER_LOW * a <= b <= OUTLIER_HIGH * a)


def attach_price_times(events, times):
    """只使用該次改價保存的時間；不能以 listings 最新編輯時間改寫舊事件。"""
    def key(row):
        return (row.get("time"), row.get("source_url"), row.get("detail"))

    snapshots = {key(row): row for row in times}
    out = []
    for original in events:
        e = dict(original)
        if e.get("event") == "價格變動":
            e.update(detected_at=e.get("time", ""), time_basis="detected")
            saved = snapshots.get(key(original), {})
            try:
                occurred = datetime.fromisoformat(saved.get("occurred_at", ""))
                detected = datetime.fromisoformat(saved.get("detected_at", ""))
                if (occurred.tzinfo is not None and detected.tzinfo is not None
                        and occurred <= detected and saved.get("time_basis") in ("ptt_edit", "detected")):
                    e.update(time=occurred.astimezone(TAIPEI).strftime("%Y-%m-%d %H:%M:%S"),
                             detected_at=detected.astimezone(TAIPEI).isoformat(),
                             time_basis=saved["time_basis"])
            except (TypeError, ValueError):
                pass  # 舊檔缺少時間快照或資料無效時，保留原偵測紀錄
        out.append(e)
    return out


def tracked_events(events, listings):
    """只留還在統計內的文章的事件；改成「略過」的配件、誤判文不出現在事件列表與改價統計。"""
    urls = {r["url"] for r in listings}
    return [e for e in events if e.get("source_url") in urls]


def deleted_dates(events):
    """從 events 找出每篇文章第一次被記為已刪除的日期。"""
    out = {}
    for e in events:
        if e.get("event") == "狀態變更" and (e.get("detail") or "").endswith("已刪除"):
            d = day_of(e.get("time"))
            url = e.get("source_url", "")
            if d and url not in out:
                out[url] = d
    return out


def gone_day(r, del_day):
    """文章離開架上的日子：售出日、刪文日或逾期日；還在架上，或不知道哪天刪的，回傳 None。"""
    if r["status"] == "已售出":
        return day_of(r["sold_at"])
    if r["status"] == "已刪除":
        return del_day.get(r["url"])
    if r["status"] == "逾期未售" and day_of(r["post_time"]):
        return (date.fromisoformat(day_of(r["post_time"])) + timedelta(days=EXPIRE_DAYS)).isoformat()
    return None


def model_change_dates(events):
    """沿用舊文改賣另一支（「型號變更」事件）：每篇最後一次換機的日期，行情從這天起才算這支。"""
    out = {}
    for e in events:
        if e.get("event") == "型號變更" and day_of(e.get("time")):
            out[e.get("source_url", "")] = max(out.get(e.get("source_url", ""), ""), day_of(e.get("time")))
    return out


def daily_series(listings, events, max_days=MAX_DAYS):
    """每天的新刊登、售出、刪文、改價數，以及當天結束時仍在架上的數量。"""
    del_day = deleted_dates(events)
    per = {}

    def bump(d, key):
        if d:
            per.setdefault(d, {"new": 0, "sold": 0, "deleted": 0, "price_changes": 0})[key] += 1

    spans = []  # (上架日, 下架日或 None)
    for r in listings:
        posted = day_of(r["post_time"])
        bump(posted, "new")
        gone = gone_day(r, del_day)
        if r["status"] == "已售出":
            bump(gone, "sold")
        elif r["status"] == "已刪除":
            bump(gone, "deleted")
        if posted:
            spans.append((posted, gone))
    for e in events:
        if e.get("event") == "價格變動":
            bump(day_of(e.get("time")), "price_changes")

    if not per:
        return []
    first, last = min(per), max(per)
    start = max(date.fromisoformat(first), date.fromisoformat(last) - timedelta(days=max_days - 1))
    end = date.fromisoformat(last)
    out = []
    d = start
    while d <= end:
        key = d.isoformat()
        row = {"date": key, **per.get(key, {"new": 0, "sold": 0, "deleted": 0, "price_changes": 0})}
        row["on_shelf"] = sum(1 for p, g in spans if p <= key and (g is None or g > key))
        out.append(row)
        d += timedelta(days=1)
    return out


TREND_START = "2026-09-27"  # 現行排程開始回訪的日子；之前只看得到撐到這天還沒賣掉的文章，行情會偏高
TREND_MIN_ON_SHELF = 3      # 當天在架少於幾篇就不算行情（線上留空）


def price_on(changes, current, day):
    """某篇文章在 day 結束時的標價：之後第一次改價前的價格，沒有之後的改價就是目前價格。"""
    for changed, old in changes:
        if changed > day:
            return old
    return current


def price_trends(listings, events, start=TREND_START, max_days=MAX_DAYS):
    """每日行情：型號×容量×全新與否，當天結束時仍在架文章的標價中位數。

    在架的認定和 daily_series 相同（發文日起，到售出、刪文或逾期前一天）；價格用改價事件倒推當天的標價。
    沿用舊文改賣另一支的文章，從換機那天起才算。
    """
    del_day = deleted_dates(events)
    switched = model_change_dates(events)
    changes = {}
    for e in sorted(events, key=lambda e: e.get("time", "")):
        if e.get("event") != "價格變動":
            continue
        parts = (e.get("detail") or "").split("→")
        old, d = (to_int(parts[0]) if len(parts) == 2 else None), day_of(e.get("time"))
        if old and d:
            changes.setdefault(e.get("source_url", ""), []).append((d, old))
    ends = [day_of(r["last_checked"]) or day_of(r["post_time"]) for r in listings]
    ends = [d for d in ends if d]
    if not ends:
        return {"start": None, "series": []}
    end = date.fromisoformat(max(ends))
    first = max(date.fromisoformat(start), end - timedelta(days=max_days - 1))
    if first > end:
        return {"start": None, "series": []}
    days = [(first + timedelta(days=i)).isoformat() for i in range((end - first).days + 1)]
    groups = {}
    ref = price_references(listings)
    for r in listings:
        posted = max(day_of(r["post_time"]) or "", switched.get(r["url"], ""))
        if not (r["price"] and r["model"] and posted):
            continue
        gone = gone_day(r, del_day)
        if r["status"] == "已刪除" and gone is None:
            continue  # 不知道哪天刪的，不猜
        per_day = groups.setdefault((r["model"], r["storage"], r["brand_new"]), [[] for _ in days])
        med = ref(r["model"], r["storage"], r["brand_new"])
        for i, d in enumerate(days):
            if posted <= d and (gone is None or gone > d):
                price = price_on(changes.get(r["url"], []), r["price"], d)
                if not is_outlier(price, med):  # 倒推出來的舊價格也套用異常價格規則
                    per_day[i].append(price)
    series = []
    for (model, storage, brand_new), per_day in sorted(groups.items()):
        values = [int(statistics.median(v)) if len(v) >= TREND_MIN_ON_SHELF else None for v in per_day]
        if any(v is not None for v in values):
            series.append({"model": model, "storage": storage, "brand_new": brand_new, "values": values})
    return {"start": days[0], "series": series}


def group_stats(items):
    """一組刊登（已確定有價格）的價格與售出統計。"""
    prices = [r["price"] for r in items]
    sold = [r for r in items if r["status"] == "已售出"]
    timed = [r for r in sold if r["days_to_sell"] is not None]
    days = [r["days_to_sell"] for r in timed]
    return {
        "listed": len(items),
        "multi": sum(1 for r in items if r["status"] == MULTI_STATUS),
        "active": sum(1 for r in items if r["status"] in ("在售", "交易中")),
        "sold": len(sold),
        "median_price": int(statistics.median(prices)),
        "median_sold_price": int(statistics.median([r["price"] for r in sold])) if sold else None,
        "min_price": min(prices), "max_price": max(prices),
        "median_days": round(statistics.median(days), 1) if days else None,
        "days_estimated": sum(1 for r in timed if r["days_basis"] == "推估"),
        "days_samples": len(timed),
    }


def model_stats(listings):
    """各型號×容量（不分全新與否）在售／已售的價格統計，供網頁的型號篩選使用。"""
    groups = {}
    for r in listings:
        if r["price"] and r["model"]:
            groups.setdefault((r["model"], r["storage"]), []).append(r)
    return [{"model": model, "storage": storage, **group_stats(items)}
            for (model, storage), items in sorted(groups.items())]


def model_totals(listings):
    """各型號不分容量的合計統計，給機型頁的「全部容量」分頁使用。"""
    groups = {}
    for r in listings:
        if r["price"] and r["model"]:
            groups.setdefault(r["model"], []).append(r)
    return [{"model": model, **group_stats(items)} for model, items in sorted(groups.items())]


COLOR_MIN_SAMPLES = 3


def color_stats(listings):
    """接收已隱藏異常價格的單支文章；先依容量與新舊校正，再合併顏色。"""
    priced = [r for r in listings if r.get("price") and r["price"] > 0 and r.get("model")]
    groups = {}
    key = lambda r: (r["model"], r.get("storage", ""), r.get("brand_new", False))
    for r in priced:
        groups.setdefault(key(r), []).append(r["price"])
    medians = {k: statistics.median(v) for k, v in groups.items() if len(v) >= COLOR_MIN_SAMPLES}
    colors = {}
    for r in priced:
        if not r.get("color"):
            continue
        for storage in (r.get("storage", ""), None):
            colors.setdefault((r["model"], storage, r["color"]), []).append(r)
    out = []
    for (model, storage, color), rows in colors.items():
        ratios = [Decimal(str(r["price"])) / Decimal(str(medians[key(r)])) for r in rows if key(r) in medians]
        enough = len(ratios) >= COLOR_MIN_SAMPLES
        used = [r["price"] for r in rows if not r.get("brand_new")]
        relative = None
        if enough:
            relative = float((statistics.median(ratios) - 1).quantize(
                Decimal("0.01"), rounding=ROUND_HALF_UP))
        out.append({"model": model, "storage": storage, "color": color,
                    "listed": len(rows), "sold": sum(r.get("status") == "已售出" for r in rows),
                    # 價格欄只看二手：全新機價格高，混在一起會讓全新比例高的顏色看起來比較貴
                    "median_price": int(statistics.median(used)) if enough and len(used) >= COLOR_MIN_SAMPLES else None,
                    "used": len(used),
                    "relative": (relative or 0.0) if enough else None, "samples": len(ratios)})
    return sorted(out, key=lambda r: (r["model"], r["storage"] or "", r["color"]))


APPLE_PRICES = os.path.join(SITE_DIR, "apple_prices.json")  # Apple 台灣官網價格（人工查詢）


def apple_prices(models, path=APPLE_PRICES):
    """機型頁的原廠資訊：官網還在賣的給購買連結與現行售價，停售的給停售前最後的官方售價。

    只回傳 models 裡有的機型；檔案裡沒有的機型不列。"""
    models = set(models)
    if not os.path.exists(path):
        return {}
    with open(path, encoding="utf-8") as f:
        src = json.load(f)
    out = {}
    for model, info in src["on_sale"].items():
        out[model] = {"buy_url": info["url"], "prices": info["prices"], "checked_at": src["checked_at"]}
    for model, info in src["discontinued"].items():
        prices = {k: v for k, v in info["prices"].items() if v}
        if prices and model not in out:
            out[model] = {"prices": prices, "discontinued": info.get("discontinued", ""),
                          "sources": info.get("sources", [])}
    return {m: v for m, v in out.items() if m in models}


def build_data(data_dir=DATA_DIR, now=None):
    from price_commentary import load_commentary

    raw = read_csv(os.path.join(data_dir, "listings.csv"))
    events = read_csv(os.path.join(data_dir, "events.csv"))
    events = attach_price_times(events, read_csv(os.path.join(data_dir, "price_event_times.csv")))
    events = [e for e in events if not implausible_price_change(e)]
    listings, multi = load_priced(raw, data_dir)
    events = tracked_events(events, listings)
    listings.sort(key=lambda r: r["post_time"], reverse=True)

    counts = {s: 0 for s in ("在售", "交易中", "已售出", "已刪除", "逾期未售")}
    for r in listings:
        counts[r["status"]] += 1
    checked = [r["last_checked"] for r in listings if r["last_checked"]]
    days = daily_series(listings, events)
    events_out = sorted(
        ({"time": e.get("time", ""), "url": e.get("source_url", ""),
          "event": e.get("event", ""), "detail": e.get("detail", ""),
          "detected_at": e.get("detected_at", ""), "time_basis": e.get("time_basis", "")} for e in events
         if e.get("event") in PUBLIC_EVENT_TYPES and days and
         days[0]["date"] <= day_of(e.get("time")) <= days[-1]["date"]),
        key=lambda e: e["time"], reverse=True)

    return {
        "generated_at": (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
        "last_checked": max(checked) if checked else "",
        "counts": {"total": len(listings), **counts},
        "days": days,
        "trends": price_trends(listings, events),
        # 型號統計另外納入多品項文章拆出的 iPhone（只影響刊登數與刊登價）
        "models": model_stats(listings + multi),
        "model_totals": model_totals(listings + multi),
        "colors": color_stats(listings),
        "summary": read_csv(os.path.join(data_dir, "market_summary.csv")),
        "listings": listings,
        "events": events_out,
        "apple": apple_prices(r["model"] for r in listings + multi),
        "commentary": load_commentary(data_dir),
    }


# 前端用到的文章欄位；OMIT_EMPTY_FIELDS 的值為 null／空字串時省略，前端都把缺值當成空值（0 不省略；brand_new 有嚴格比較，不省略）。
PUBLIC_LISTING_FIELDS = ["url", "post_time", "title", "status", "model", "storage", "color", "brand_new", "battery",
                         "price", "pm_count", "warranty", "notes", "sold_at", "sold_detected_at", "days_to_sell",
                         "days_basis"]
OMIT_EMPTY_FIELDS = {"color", "battery", "price", "pm_count", "warranty", "notes", "sold_at",
                     "sold_detected_at", "days_to_sell", "days_basis"}


def public_listing(r):
    return {k: r.get(k) for k in PUBLIC_LISTING_FIELDS
            if not (k in OMIT_EMPTY_FIELDS and r.get(k) in (None, ""))}


def home_payload(data):
    """首頁 data.json：期間清單只用改價與刪文事件；趨勢、顏色、原廠價只在機型頁用。"""
    return {
        "generated_at": data["generated_at"],
        "last_checked": data["last_checked"],
        "counts": data["counts"],
        "days": data["days"],
        "models": data["models"],
        "listings": [public_listing(r) for r in data["listings"]],
        "events": [e for e in data["events"]
                   if e["event"] == "價格變動" or e["detail"].endswith("已刪除")],
    }


def model_payload(data, model):
    """機型頁 models/<slug>.json：只帶這個機型的文章、改價、統計、顏色、原廠價與走勢。"""
    listings = [r for r in data["listings"] if r["model"] == model]
    urls = {r["url"] for r in listings}
    trends = data.get("trends") or {}
    return {
        "generated_at": data["generated_at"],
        "last_checked": data["last_checked"],
        "listings": [public_listing(r) for r in listings],
        "events": [e for e in data["events"] if e["event"] == "價格變動" and e["url"] in urls],
        "models": [m for m in data["models"] if m["model"] == model],
        "model_totals": [m for m in data["model_totals"] if m["model"] == model],
        "colors": [c for c in data["colors"] if c["model"] == model],
        "apple": {model: data["apple"][model]} if model in data["apple"] else {},
        "trends": {**trends, "series": [x for x in trends.get("series", []) if x["model"] == model]},
    }


def write_json(path, payload):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(payload, f, ensure_ascii=False, separators=(",", ":"))


OUTLIER_REPORT = "price_outliers.csv"
OUTLIER_FIELDS = ["kind", "source_url", "title", "model", "storage", "brand_new", "price", "reference", "detail", "time"]


def write_outlier_report(data_dir=DATA_DIR):
    """把目前不公開的異常價格與改價寫成 data/price_outliers.csv（只留紀錄，不放上網站）。回傳筆數。"""
    raw = read_csv(os.path.join(data_dir, "listings.csv"))
    listings = [clean_listing(r) for r in raw if r.get("status") in TRACKED_STATUSES] + load_multi_items(data_dir)
    by_url = {r["url"]: r for r in listings}
    rows = [{"kind": "刊登價", "source_url": r["url"], "title": r["title"], "model": r["model"],
             "storage": r["storage"], "brand_new": "是" if r["brand_new"] else "否", "price": r["price"],
             "reference": int(med), "detail": "", "time": r["post_time"]}
            for r, med in price_outliers(listings)]
    for e in read_csv(os.path.join(data_dir, "events.csv")):
        if implausible_price_change(e):
            r = by_url.get(e.get("source_url"), {})
            rows.append({"kind": "改價", "source_url": e.get("source_url", ""), "title": r.get("title", ""),
                         "model": r.get("model", ""), "storage": r.get("storage", ""),
                         "brand_new": "是" if r.get("brand_new") else "否", "price": "",
                         "reference": "", "detail": e.get("detail", ""), "time": e.get("time", "")})
    with open(os.path.join(data_dir, OUTLIER_REPORT), "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=OUTLIER_FIELDS)
        w.writeheader()
        w.writerows(rows)
    return len(rows)


def sitemap_day(value):
    """內容時間轉成台灣日期；未知或無效值不猜建置日。"""
    try:
        dt = datetime.fromisoformat(str(value).strip().replace("Z", "+00:00"))
        return (dt.astimezone(TAIPEI) if dt.tzinfo else dt).date().isoformat()
    except (TypeError, ValueError):
        return ""


def sitemap_lastmods(data, data_dir=None, jp_latest=()):
    """只採資料中的觀測、查核及發布時間；不採檔案 mtime 或建置時鐘。"""
    from model_pages import model_url_path
    lastmods = {}

    def newest(url, values):
        days = [day for value in values if (day := sitemap_day(value))]
        if days:
            lastmods[url] = max(days)

    newest(SITE_URL, [data.get("last_checked")] + [d.get("date") for d in data.get("days", [])])
    if SITE_URL in lastmods:
        lastmods[SITE_URL + "market/"] = lastmods[SITE_URL]
    rows = list(data.get("listings", []))
    if data_dir is not None:
        # 多品項專屬的機型頁也使用其公開刊登時間。
        rows += load_priced(read_csv(os.path.join(data_dir, "listings.csv")), data_dir)[1]
    by_url = {r.get("url") or r.get("source_url"): r.get("model") for r in rows}
    per_model = {}
    for row in rows:
        per_model.setdefault(row.get("model"), []).extend([row.get("post_time"), row.get("last_checked")])
    for event in data.get("events", []):
        model = by_url.get(event.get("url") or event.get("source_url"))
        if model:
            per_model.setdefault(model, []).append(event.get("time"))
    for model, values in per_model.items():
        if model:
            newest(SITE_URL + model_url_path(model), values)
    if data_dir is not None:
        prices = Path(SITE_DIR) / "official-prices.json"
        if prices.exists():
            newest(SITE_URL + "prices/", [json.loads(prices.read_text(encoding="utf-8")).get("updated_at")])
        from blog import load_posts, archived_original, canonical_url
        posts = load_posts(os.path.join(data_dir, "blog"), os.path.join(data_dir, "weekly"))
        newest(SITE_URL + "weekly/", [p.get(key) for p in posts for key in ("published", "updated")])
        for post in posts:
            if post["origin"] == "site" or archived_original(post):
                newest(canonical_url(post), [post.get("published"), post.get("updated")])
    jp_day = max((day for row in jp_latest if (day := sitemap_day(row.get("last_checked")))), default="")
    if jp_day:
        lastmods[SITE_URL + "kaitori/"] = jp_day
    from jp_pages import MODELS, model_url
    for model in MODELS:
        values = [r.get("last_checked") for r in jp_latest if r.get("model") == model]
        newest(model_url(SITE_URL, "ja", model), values)
    return lastmods


def sitemap_xml(data, today=None, column_urls=(), extra_urls=(), lastmods=None):
    """只列標準網址；today 留作舊呼叫端相容參數，不作為 lastmod。"""
    from model_pages import model_url_path, model_indexable
    lastmods = sitemap_lastmods(data) if lastmods is None else lastmods
    urls = [SITE_URL, SITE_URL + "market/", SITE_URL + "about/", SITE_URL + "prices/", SITE_URL + "kaitori/"] + [SITE_URL + model_url_path(m["model"]) for m in data["model_totals"] if model_indexable(m)]
    urls += list(column_urls)
    urls += list(extra_urls)
    items = ""
    for url in dict.fromkeys(urls):
        day = sitemap_day(lastmods.get(url))
        modified = f"<lastmod>{day}</lastmod>" if day else ""
        items += f"  <url><loc>{escape(url)}</loc>{modified}</url>\n"
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n' + items + "</urlset>\n")


def build(out_dir, data_dir=DATA_DIR):
    # 清掉舊版建置留下的原始 CSV；data_dir 原檔不變。
    private_output = Path(out_dir) / "data"
    source = Path(data_dir).resolve()
    if Path(out_dir).resolve() == source or private_output.resolve() == source or private_output.resolve() in source.parents:
        raise ValueError("網站輸出不得覆蓋原始資料目錄")
    os.makedirs(out_dir, exist_ok=True)
    for name in STATIC_FILES:
        shutil.copy(os.path.join(SITE_DIR, name), os.path.join(out_dir, name))
    Path(out_dir, "prices").mkdir(exist_ok=True)
    shutil.copy(os.path.join(SITE_DIR, "prices", "index.html"), os.path.join(out_dir, "prices", "index.html"))
    if private_output.exists():
        shutil.rmtree(private_output)
    data = build_data(data_dir)
    from seo import render_home
    home_path = Path(out_dir) / "index.html"
    home_path.write_text(render_home(home_path.read_text(encoding="utf-8"), data, SITE_URL), encoding="utf-8")
    write_json(os.path.join(out_dir, "data.json"), home_payload(data))
    from flash import public_flash
    write_json(os.path.join(out_dir, "flash.json"), public_flash(
        read_csv(os.path.join(data_dir, "events.csv")), read_csv(os.path.join(data_dir, "listings.csv"))))
    from model_pages import build_model_pages
    paths = build_model_pages(out_dir, data, SITE_URL)
    # 舊入口 model.html?m=… 只留給既有連結，不進索引；正式機型頁是 models/<機型>。
    legacy = Path(out_dir) / "model.html"
    if legacy.exists():
        legacy.write_text(legacy.read_text(encoding="utf-8").replace("</head>", '<meta name="robots" content="noindex,follow">\n</head>', 1), encoding="utf-8")
    for row, path in zip(data["model_totals"], paths):
        write_json(os.path.join(out_dir, path[:-len(".html")] + ".json"), model_payload(data, row["model"]))
    column_urls = []  # /column/ 頁面 2026-12-16 停止輸出（POYU）；統計快照 data/column/*.json 仍由 column.yml 產生，供週報寫稿用
    from blog import render_blog
    blog_urls = render_blog(out_dir, data_dir)
    from market import render_market
    render_market(out_dir, data)
    from about import render_about
    render_about(out_dir)
    from jp_build import build_jp
    from jp_pages import render_jp_pages
    jp_payload = build_jp(out_dir, data_dir)
    jp_urls = render_jp_pages(out_dir, jp_payload, SITE_URL)
    from model_pages import link_duo_markets
    link_duo_markets(out_dir, paths, jp_urls, SITE_URL)
    lastmods = sitemap_lastmods(data, data_dir, jp_payload["latest"])
    # 含日本頁的 HTML 統一代換正式網址；不改站內相對連結或 GA 官方碼。
    for path in Path(out_dir).rglob("*.html"):
        html = path.read_text(encoding="utf-8")
        if "{{SITE_URL}}" in html:
            path.write_text(html.replace("{{SITE_URL}}", SITE_URL), encoding="utf-8")
    with open(os.path.join(out_dir, "robots.txt"), "w", encoding="utf-8") as f:
        f.write(f"User-agent: *\nAllow: /\nSitemap: {SITE_URL}sitemap.xml\n")
    with open(os.path.join(out_dir, "sitemap.xml"), "w", encoding="utf-8") as f:
        f.write(sitemap_xml(data, column_urls=column_urls, extra_urls=jp_urls + blog_urls, lastmods=lastmods))
    # Cloudflare Pages 有 404.html 才不會把不存在的 CSV 路徑當成 SPA 首頁。
    Path(out_dir, "404.html").write_text(
        '<!doctype html><html lang="zh-Hant"><meta charset="utf-8">'
        '<meta name="robots" content="noindex"><title>找不到頁面</title>'
        '<h1>找不到頁面</h1><p><a href="/">回到行情首頁</a></p></html>', encoding="utf-8")
    Path(out_dir, "_headers").write_text(
        '/*\n  X-Content-Type-Options: nosniff\n  Referrer-Policy: strict-origin-when-cross-origin\n'
        '/data/*\n  Cache-Control: no-store\n', encoding="utf-8")
    # 日文買取頁改到 kaitori/、中文版在 kaitori/<機型>/cht/；舊網址（jp/ja/、jp/<機型>/）永久轉址。
    # jp/ 底下還有 jp.css、jp.js、data.json，所以舊中文頁逐一列出，不用萬用字元。
    from jp_pages import MODELS, slug as jp_slug
    rules = ["/column /weekly/ 301", "/column/* /weekly/ 301", "/prices.html /prices/ 301", "/prices /prices/ 301", "/jp/ja /kaitori/ 301", "/jp/ja/* /kaitori/:splat 301", "/jp /kaitori/cht/ 301", "/jp/ /kaitori/cht/ 301"]
    for model in MODELS:
        s = jp_slug(model)
        rules += [f"/jp/{s} /kaitori/{s}/cht/ 301", f"/jp/{s}/ /kaitori/{s}/cht/ 301"]
    Path(out_dir, "_redirects").write_text("\n".join(rules) + "\n", encoding="utf-8")
    return data


def main():
    ap = argparse.ArgumentParser(description="建置 PTT MacShop交易觀測網站")
    ap.add_argument("--out", default=os.path.join(ROOT, "_site"), help="輸出目錄（預設 _site/）")
    ap.add_argument("--data", default=DATA_DIR, help="CSV 所在目錄（預設 data/）")
    ap.add_argument("--outlier-report", action="store_true",
                    help="只把不公開的異常價格寫成 data/price_outliers.csv，不建置網站")
    args = ap.parse_args()
    if args.outlier_report:
        print(f"[SITE] 異常價格 {write_outlier_report(args.data)} 筆 → {OUTLIER_REPORT}")
        return
    data = build(args.out, args.data)
    print(f"[SITE] 已輸出到 {args.out}：{data['counts']['total']} 篇、{len(data['days'])} 天、{len(data['events'])} 筆事件")


if __name__ == "__main__":
    main()
