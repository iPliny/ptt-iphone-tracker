"""機型頁的建置時內容；只使用 build_data 已排除異常值的公開資料。"""
import math
import re
import shutil
from datetime import date, timedelta
from html import escape
from urllib.parse import urlsplit


def model_path(model):
    slug = re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-") or "model"
    return "models/" + slug + ".html"


def model_url_path(model):
    """Cloudflare Pages 的公開網址不含 .html；建置檔名仍由 model_path 決定。"""
    return model_path(model)[:-len(".html")]


def model_navigation(data, root="", current=None):
    """固定顯示的機型入口；同代優先，再依世代與機型等級排序。"""
    rows = [r for r in data.get("model_totals", []) if r["model"] != current]
    generation = re.match(r"iPhone (\d+)(?:\D|$)", "iPhone 18" if current == "iPhone Duo" else current or "")

    def same_generation(name):
        match = re.match(r"iPhone (\d+)(?:\D|$)", "iPhone 18" if name == "iPhone Duo" else name)
        return bool(generation and match and generation[1] == match[1])

    from market import model_rank
    rows.sort(key=lambda r: (not same_generation(r["model"]), model_rank(r["model"])))
    if not rows:
        return ""
    title = "比較其他機型" if current else "機型行情快速查詢"
    links = "".join(f'<li><a href="{escape(root + model_url_path(r["model"]), quote=True)}">'
                    f'{escape(r["model"])} 二手行情</a></li>' for r in rows[:6])
    return (f'<nav class="card model-navigation" aria-label="{title}"><h2>{title}</h2>'
            f'<ul>{links}</ul><p class="hint"><a href="{escape(root + "market/", quote=True)}">'
            '查看全部機型與容量行情</a></p></nav>')


def money(value):
    if value is None or value == "":
        return "—"
    if isinstance(value, float) and value.is_integer():
        value = int(value)
    return "$" + format(value, ",")


def safe_link(url, label):
    """來源網址不接受 script 等可執行協定；缺連結仍保留文字。"""
    label = escape(str(label))
    if urlsplit(url or "").scheme not in ("https", "http"):
        return label
    return f'<a href="{escape(url, quote=True)}" target="_blank" rel="noopener">{label}</a>'


def storage_key(storage):
    match = re.fullmatch(r"(\d+(?:\.\d+)?)\s*(GB|TB)", storage or "", re.I)
    return (float(match[1]) * (1024 if match[2].upper() == "TB" else 1)
            if match else float("inf"), storage or "")


def summary_cards(stats):
    days = stats.get("median_days")
    samples = stats.get("days_samples")
    cards = [
        ("刊登", stats.get("listed", 0),
         f'在架 {stats.get("active", 0)} · 已售 {stats.get("sold", 0)}' +
         (f' · 多品項 {stats["multi"]}' if stats.get("multi") else "")),
        ("刊登中位數", money(stats.get("median_price")),
         money(stats.get("min_price")) + " – " + money(stats.get("max_price"))),
        ("已售最後標價中位數", money(stats.get("median_sold_price")), ""),
        ("售出天數中位數", str(days) + " 天" if days is not None else "—",
         f"{samples} 筆售出紀錄" if samples else "還沒有售出天數"),
    ]
    return "".join(f'<div class="kpi"><div class="label">{escape(label)}</div>'
                   f'<div class="value">{escape(str(value))}</div>'
                   f'<div class="note">{escape(note)}</div></div>'
                   for label, value, note in cards)


def capacity_table(rows):
    columns = [("storage", "容量"), ("listed", "刊登"), ("active", "在架"),
               ("sold", "已售"), ("median_price", "刊登中位數"),
               ("median_sold_price", "已售最後標價中位數"), ("min_price", "最低"),
               ("max_price", "最高"), ("median_days", "售出天數")]
    header = "<thead><tr>" + "".join(f"<th>{label}</th>" for _, label in columns) + "</tr></thead>"
    body = []
    for row in sorted(rows, key=lambda r: storage_key(r.get("storage"))):
        cells = []
        for key, _ in columns:
            value = row.get(key)
            if key == "storage":
                text = escape(value or "容量未提供")
            elif "price" in key:
                text = escape(money(value))
            else:
                text = "—" if value is None else escape(str(value))
            attr = ' class="num"' if key != "storage" else ""
            cells.append(f'<td{attr}>{text}</td>')
        body.append("<tr>" + "".join(cells) + "</tr>")
    return header + "<tbody>" + "".join(body) + "</tbody>"


def listing_cards(listings):
    cards = []
    for row in listings[:10]:
        tags = [row.get("storage"), row.get("color"), "全新未拆" if row.get("brand_new") else "",
                "電池 " + str(row["battery"]) + "%" if row.get("battery") else "", row.get("warranty")]
        chips = "".join(f'<span class="chip">{escape(str(tag))}</span>' for tag in tags if tag)
        cards.append('<div class="item"><div>' +
                     safe_link(row.get("url"), row.get("model") or row.get("title") or "（未解析）") +
                     " " + chips + f'</div><div class="price">{escape(money(row.get("price")))}</div>' +
                     f'<div class="meta">{escape(row.get("notes") or "")}</div>' +
                     f'<div class="meta side">{escape(row.get("status") or "")} · ' +
                     escape((row.get("post_time") or "")[5:16]) + "</div></div>")
    return ('<div class="items">' + "".join(cards) + "</div>" if cards else
            '<p class="empty">這個機型目前沒有單支刊登文章；多品項只納入刊登價統計。</p>')


def apple_table(info):
    if not info:
        return ""
    on_sale = bool(info.get("buy_url"))
    link = safe_link(info.get("buy_url"), "到 Apple 官網購買 ↗") if on_sale else "官網已停售"
    missing = "官網沒有這個容量" if on_sale else "查無官方價格"
    rows = "".join(f'<tr><td>{escape(storage)}</td><td class="num">{escape(money(price) if price else missing)}</td></tr>'
                   for storage, price in sorted(info.get("prices", {}).items(), key=lambda x: storage_key(x[0])))
    note = f'Apple 台灣官網 · 查詢日期 {info["checked_at"]}' if on_sale and info.get("checked_at") else ""
    heading = "官網售價" if on_sale else "停售前官方售價"
    sources = "、".join(safe_link(url, f"來源{i + 1}") for i, url in enumerate(info.get("sources", [])))
    attribution = " · ".join(part for part in (escape(note), sources) if part)
    return (f'<div class="card-head"><h2>Apple 原廠</h2>{link}</div><div class="scroll"><table>'
            f'<thead><tr><th>容量</th><th>{heading}</th></tr></thead><tbody>{rows}</tbody></table></div>'
            + (f'<p class="hint">{attribution}</p>' if attribution else ""))


def trend_pct(values, days):
    """最新一天和 days 天前相比的漲跌百分比（四捨五入到 0.1），算不出來回傳 None。"""
    idx = [i for i, v in enumerate(values) if v is not None]
    if not idx or idx[-1] - days < 0 or values[idx[-1] - days] is None:
        return None
    last, before = values[idx[-1]], values[idx[-1] - days]
    return math.floor((last - before) / before * 100 * 10 + 0.5) / 10  # 和 JavaScript 的 Math.round 一樣，.5 往正方向進位


def pct_text(pct):
    if pct is None:
        return "—"
    return "持平" if pct == 0 else ("+" if pct > 0 else "−") + f"{abs(pct):.1f}%"


def trend_change(values, days):
    """最新一天和 days 天前的漲跌，格式與 model.js 的 changeText 相同。"""
    return pct_text(trend_pct(values, days))


def trend_summary(data, model):
    """全部容量分頁的行情摘要：每個容量的二手行情（沒有二手時用全新），JavaScript 會再重畫。"""
    series = [x for x in data.get("trends", {}).get("series", []) if x["model"] == model]
    used = [x for x in series if not x["brand_new"]]
    rows = sorted(used or series, key=lambda x: storage_key(x["storage"]))
    storages = sorted({r["storage"] for r in data["listings"] if r["model"] == model}, key=storage_key)
    out = []
    for x in rows:
        latest = next(v for v in reversed(x["values"]) if v is not None)
        label = (x["storage"] or "容量未提供") + (" 全新未拆" if x["brand_new"] else " 二手")
        cls = "s" + str((storages.index(x["storage"]) if x["storage"] in storages else 0) % 5 + 1)
        out.append(f'<div class="trend-item"><div class="label"><span class="key {cls}"></span>{escape(label)}</div>'
                   f'<div class="value">{escape(money(latest))}</div>'
                   f'<div class="note">7 天 {trend_change(x["values"], 7)} · 30 天 {trend_change(x["values"], 30)}</div></div>')
    return "".join(out)


def answer_text(data, model, stats):
    """頁首的一段當日行情：各容量二手價、近 30 天漲跌、已售數字，全部由當天資料組成。

    只用最後一天有行情的二手容量；沒有就回傳空字串，不放這一段。
    """
    trends = data.get("trends") or {}
    rows = sorted((x for x in trends.get("series", [])
                   if x["model"] == model and not x["brand_new"] and x["storage"]
                   and x["values"] and x["values"][-1] is not None), key=lambda x: storage_key(x["storage"]))
    if not rows:
        return ""
    # 日期跟著行情序列走；data["days"] 只到最後一次有事件的那天，可能比較早。
    day = date.fromisoformat(trends["start"]) + timedelta(days=len(rows[0]["values"]) - 1)
    text = (f"{day.year} 年 {day.month} 月 {day.day} 日，{model} 在 PTT MacShop 的二手行情是 "
            + "、".join(f'{x["storage"]} {money(x["values"][-1])}' for x in rows) + "。")
    listed = {r["storage"]: r.get("listed", 0) for r in data["models"] if r["model"] == model}
    main = max(rows, key=lambda x: listed.get(x["storage"], 0))
    pct = trend_pct(main["values"], 30)
    if pct is not None:
        text += ((f'刊登最多的 {main["storage"]} ' if len(rows) > 1 else "") + "近 30 天" +
                 ("持平" if pct == 0 else f'{"漲" if pct > 0 else "跌"} {abs(pct):.1f}%') + "。")
    if stats.get("sold", 0) >= 3 and stats.get("days_samples", 0) >= 3 and stats.get("median_days") is not None:
        # 已售最後標價混了各容量與全新機，和上面的二手價並列會誤導，所以這裡只寫支數與天數。
        text += f'已售出 {stats["sold"]} 支，售出天數中位數 {stats["median_days"]:g} 天。'
    return text


def price_commentary_card(commentary, model):
    """只在該機型有短評時產生卡片，稿件一律當純文字。"""
    if commentary is None:
        return ""
    body = commentary["models"].get(model)
    if not isinstance(body, str) or not body.strip():
        return ""
    return (
        '\n\n    <section class="card price-commentary" id="price-commentary">'
        '<div class="card-head"><h2>價格短評</h2></div>'
        f'<p class="commentary-text">{escape(body.strip())}</p>'
        f'<p class="hint">資料更新至 {escape(commentary["as_of"])}。</p></section>'
    )


MODEL_INDEX_MIN_LISTED = 10  # 全容量刊登數達此值的機型頁才開放索引、列入 sitemap


def model_indexable(stats):
    """建置時依資料判斷：樣本變多會自動回到索引與 sitemap。"""
    return (stats or {}).get("listed", 0) >= MODEL_INDEX_MIN_LISTED


def render_model_html(template, data, model, canonical_url, asset_prefix=""):
    """保留互動元件 ID 與腳本，預先填入可直接閱讀的機型內容。"""
    from seo import metadata, strip_social_meta
    stats = next(row for row in data["model_totals"] if row["model"] == model)
    listings = [row for row in data["listings"] if row["model"] == model]
    capacities = [row for row in data["models"] if row["model"] == model]
    title = model + " 二手行情、各容量價格 · PTT MacShop交易觀測"
    description = (f'{model} 的 PTT MacShop 刊登行情：{stats.get("listed", 0)} 筆刊登，'
                   f'刊登價中位數 {money(stats.get("median_price"))}。')
    if model == "iPhone Duo":
        title = "iPhone Duo 二手行情與全新未拆價格｜PTT MacShop交易觀測"
        description = ("整理 PTT MacShop 的 iPhone Duo 刊登資料，查看各容量統計、全新未拆與二手價格走勢，"
                       "以及售出時最後標價。")
    answer = answer_text(data, model, stats)
    if answer and model != "iPhone Duo":
        description = answer
    html = re.sub(r"<title>.*?</title>", lambda _: f"<title>{escape(title)}</title>", strip_social_meta(template), count=1)
    html = re.sub(r'<meta name="description" content="[^"]*">',
                  lambda _: f'<meta name="description" content="{escape(description, quote=True)}">', html, count=1)
    html = html.replace("</head>", f'<link rel="canonical" href="{escape(canonical_url, quote=True)}">\n</head>', 1)
    root_url = canonical_url.split("/models/")[0] + "/" if "/models/" in canonical_url else canonical_url.split("model.html")[0]
    html = html.replace("</head>", metadata(title, description, canonical_url,
                        [("PTT MacShop交易觀測", root_url), (model, canonical_url)], site_url=root_url) + "</head>", 1)
    if not model_indexable(stats):
        html = html.replace("</head>", '<meta name="robots" content="noindex,follow">\n</head>', 1)
    html = html.replace("<body>", f'<body data-model="{escape(model, quote=True)}">', 1)
    html = html.replace('<h1 id="model-name">載入中…</h1>', f'<h1 id="model-name">{escape(model)}</h1>')
    if model == "iPhone Duo":
        html = html.replace('<p class="sub"><span id="updated">',
                            '<p class="sub">查看 iPhone Duo 全新未拆與二手刊登行情、各容量統計及價格走勢。</p>\n'
                            '      <p class="sub"><span id="updated">', 1)
    if answer:
        html = html.replace('<p class="sub"><span id="updated">',
                            f'<p class="model-answer">{escape(answer)}</p>\n      <p class="sub"><span id="updated">', 1)
    updated = f'最後回訪 {data.get("last_checked") or "—"} · 這個機型共追蹤 {len(listings)} 篇'
    html = html.replace('<span id="updated">載入中…</span>', f'<span id="updated">{escape(updated)}</span>')
    html = html.replace('<main class="wrap" id="model-main" hidden>', '<main class="wrap" id="model-main">')
    html = html.replace('<table id="compare"></table>', '<table id="compare">' + capacity_table(capacities) + '</table>')
    html = html.replace('<h2 id="list-title">文章</h2>', f'<h2 id="list-title">全部容量的文章（{len(listings)}）</h2>')
    html = html.replace('<div id="list"></div>', '<div id="list">' + listing_cards(listings) + '</div>')
    html = html.replace('<div id="chart" class="chart"></div>',
                        '<div id="chart" class="chart"><p class="hint">啟用 JavaScript 可查看價格分布圖及篩選文章。</p></div>')
    trend = trend_summary(data, model)
    if trend:
        html = html.replace('<section class="card" id="trend-card" hidden>', '<section class="card" id="trend-card">', 1)
        html = html.replace('<div id="trend-summary" class="trend-summary"></div>',
                            '<div id="trend-summary" class="trend-summary">' + trend + '</div>', 1)
    apple = apple_table(data.get("apple", {}).get(model))
    if apple:
        html = html.replace('<section class="card apple" id="apple" hidden></section>',
                            '<section class="card apple" id="apple">' + apple + '</section>')
    if asset_prefix:
        for value in ["favicon.svg", "style.css", "./", "market/", "market/#faq", "prices/", "common.js", "watchlist.js", "model.js"]:
            for attr in ["src", "href"]:
                html = html.replace(f'{attr}="{value}"', f'{attr}="{asset_prefix}{value}"')
    html = html.replace('</main>', model_navigation(data, asset_prefix, model) + '\n</main>', 1)
    return html.replace(
        '<section class="kpis" id="kpis"></section>',
        '<section class="kpis" id="kpis">' + summary_cards(stats) + '</section>'
        + price_commentary_card(data.get("commentary"), model), 1,
    )


def build_model_pages(out_dir, data, site_url):
    """每次重建自有的 models/ 目錄，避免消失機型留下過期公開頁。"""
    from pathlib import Path
    out = Path(out_dir)
    paths = [model_path(row["model"]) for row in data["model_totals"]]
    if len(set(paths)) != len(paths):
        raise ValueError("機型靜態網址重複；請先處理機型名稱，不能覆蓋其他機型頁。")
    directory = out / "models"
    if directory.exists():
        shutil.rmtree(directory)
    directory.mkdir()
    if not paths:
        return []
    template = (out / "model.html").read_text(encoding="utf-8")
    for row, path in zip(data["model_totals"], paths):
        html = render_model_html(template, data, row["model"], site_url + model_url_path(row["model"]), asset_prefix="../")
        (out / path).write_text(html, encoding="utf-8")
    return paths


def link_duo_markets(out_dir, model_paths, jp_urls, site_url):
    """只互連本輪實際建出的台灣與中文日本 Duo 頁（jp_urls 是日文頁網址，有日文頁才有中文頁），不新增頁面。"""
    from pathlib import Path
    tw_path = model_path("iPhone Duo")
    jp_path = "kaitori/iphone-duo/cht/index.html"
    if tw_path not in model_paths or site_url + "kaitori/iphone-duo/" not in jp_urls:
        return
    out = Path(out_dir)
    if not (out / tw_path).is_file() or not (out / jp_path).is_file():
        return
    for path, href, label in (
        (tw_path, "../kaitori/iphone-duo/cht/", "iPhone Duo 日本店家買取價（日圓）"),
        (jp_path, "../../../models/iphone-duo", "iPhone Duo 台灣 PTT 刊登行情"),
    ):
        page = out / path
        html = page.read_text(encoding="utf-8")
        link = f'<p class="hint"><a href="{href}">{label}</a></p>\n'
        page.write_text(html.replace('</main>', link + '</main>', 1), encoding="utf-8")
