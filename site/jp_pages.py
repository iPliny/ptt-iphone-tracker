"""日本買取頁的靜態內容：各機型中文／日文頁，以及主頁比較表的預先內容。

只讀 jp_build 產生的 payload（latest.csv），不另存資料；價格異常判斷與 jp.js 的 visiblePrices 相同。
"""
from seo import social_meta
import json
import re
from datetime import datetime
from zoneinfo import ZoneInfo
from html import escape as E
from pathlib import Path
from urllib.parse import urlsplit

SHOPS = ["mobile-mix", "イオシス", "アメモバ", "モバステ"]
STORAGES = ["256GB", "512GB", "1TB", "2TB"]
MODELS = ["iPhone Duo", "iPhone 18 Pro", "iPhone 18 Pro Max", "iPhone 17 Pro", "iPhone 17 Pro Max", "iPhone 17", "iPhone Air"]
CONDITIONS = ["未開封", "中古上限"]
SOURCE_HOSTS = {"mobile-mix.jp", "k-tai-iosys.com", "amemoba.com", "pastec.net"}
GA_ID = "G-G3GH12TQSZ"

# 介面文字與 jp.js 的 I18N 對應；改字時兩邊一起改。
TEXT = {
    "zh": {
        "lang": "zh-Hant-TW", "brand": "PTT MacShop交易觀測", "top": "日本買取價比較", "h1": "{m} 日本買取價比較",
        "title": "{m} 日本買取價比較【{y}年{mo}月】mobile-mix・イオシス・アメモバ・モバステ",
        "lead": "{m} 在日本二手店的收購價（SIMフリー），{t}（日本時間）確認。",
        "best": "未開封 {s} 最高是 {shop} {p}",
        "best_used": "中古 {s} 最高是 {shop} {p}",
        "cond": {"未開封": "未開封", "中古上限": "中古"},
        "cond_note": {"未開封": "イオシス的「未使用品」與アメモバ的「新品」列在未開封。",
                      "中古上限": "中古欄列各店的收購上限。モバステ採 A〜C 級的最高收購價。"},
        "h2": "{c}・SIMフリー買取價", "storage": "容量", "spread": "價差", "max": "最高", "none_shop": "不收中古",
        "sell": "イオシス販賣價（最低）", "sell_checked": "確認：", "condition_label": "機身狀態",
        "sell_note": "未開封列未使用品最低價。中古列 A／B／C 級最低價。",
        "stale": "舊資料（超過 48 小時未更新）",
        "empty": "目前沒有價格紀錄。", "interactive": "查看價格走勢與最近變動", "others": "其他機型",
        "by": '由 <a href="https://crawlsnek.com/">CrawlSnek</a> 提供', "switch": "日本語", "sep": "；", "end": "。",
        "desc_tail": "比較 mobile-mix、イオシス、アメモバ、モバステ 的未開封與中古買取價，每天更新。",
    },
    "ja": {
        "lang": "ja", "brand": "PTT MacShop交易觀測", "top": "iPhone 買取価格比較", "h1": "{m} 買取価格比較",
        "title": "{m} 買取価格比較【{y}年{mo}月】mobile-mix・イオシス・アメモバ・モバステ",
        "lead": "{m} の買取価格（SIMフリー）を店舗ごとに比較。{t}（日本時間）時点の価格です。",
        "best": "未開封 {s} の最高は {shop} の {p}",
        "best_used": "中古 {s} の最高は {shop} の {p}",
        "cond": {"未開封": "未開封", "中古上限": "中古"},
        "cond_note": {"未開封": "イオシスの「未使用品」とアメモバの「新品」は未開封に分類しています。",
                      "中古上限": "中古欄には各店の買取上限額を掲載しています。モバステは A〜C ランクの最高買取額です。"},
        "h2": "{c}・SIMフリーの買取価格", "storage": "容量", "spread": "価格差", "max": "最高", "none_shop": "中古買取なし",
        "sell": "イオシス販売価格（最安）", "sell_checked": "確認：", "condition_label": "状態",
        "sell_note": "未開封は未使用品の最安値、中古は A／B／C ランクの最安値です。",
        "stale": "古いデータ（48 時間を超えて更新なし）",
        "empty": "現在の価格記録はありません。", "interactive": "価格推移と最近の価格変更を見る", "others": "ほかの機種",
        "by": '提供：<a href="https://crawlsnek.com/">CrawlSnek</a>', "switch": "中文", "sep": "。", "end": "。",
        "desc_tail": "mobile-mix・イオシス・アメモバ・モバステの未開封・中古の買取価格を毎日更新。",
    },
}


def slug(model):
    return re.sub(r"[^a-z0-9]+", "-", model.lower()).strip("-")


def money(value):
    return "—" if value is None else "¥" + format(value, ",")


def visible_prices(values):
    """和 jp.js 相同：與其他店中位數相比低於一半或高於兩倍的價格不公開。"""
    out = []
    for i, price in enumerate(values):
        if not isinstance(price, int) or price <= 0:
            out.append(None)
            continue
        others = sorted(p for j, p in enumerate(values) if j != i and isinstance(p, int) and p > 0)
        if not others:
            out.append(price)
            continue
        m = len(others) // 2
        median = others[m] if len(others) % 2 else (others[m - 1] + others[m]) / 2
        out.append(None if price < median / 2 or price > median * 2 else price)
    return out


def main_rows(latest, condition):
    return [r for r in latest if r.get("condition") == condition and r.get("carrier") == "SIMフリー" and not r.get("color")]


def timestamp(value):
    try:
        parsed = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        return parsed.timestamp() if parsed.tzinfo else None
    except ValueError:
        return None


def reference_time(payload):
    end = timestamp(payload.get("generated_at"))
    if end is not None:
        return end
    return max((at for run in payload.get("runs", [])
                if run.get("status") == "ok" and (at := timestamp(run.get("run_at"))) is not None),
               default=None)


def stale_shops(payload):
    """與 jp.js 一致：產生時間優先，否則用最新成功時間；嚴格超過 48 小時。"""
    successes = {}
    for run in payload.get("runs", []):
        at = timestamp(run.get("run_at"))
        if run.get("status") == "ok" and at is not None:
            shop = run.get("shop")
            successes[shop] = max(at, successes.get(shop, at))
    end = reference_time(payload)
    return {shop for shop, at in successes.items() if end is not None and end - at > 48 * 3600}


def comparison(latest, model, condition, stale=frozenset()):
    rows = [r for r in main_rows(latest, condition) if r.get("model") == model]
    # 只有中古會標示「不收中古」；未開封缺價一律顯示 —。
    offered = [condition == "未開封" or any(r["shop"] == shop for r in main_rows(latest, condition)) for shop in SHOPS]
    groups = []
    for storage in STORAGES:
        found = [next((r for r in rows if r["shop"] == shop and r["storage"] == storage), None) for shop in SHOPS]
        if not any(found):
            continue
        values = visible_prices([r["price_jpy"] if r else None for r in found])
        outdated = [shop in stale for shop in SHOPS]
        present = [v for i, v in enumerate(values) if v is not None and not outdated[i]]
        groups.append({"storage": storage, "rows": found, "values": values, "outdated": outdated,
                       "highest": max(present) if present else None,
                       "spread": max(present) - min(present) if len(present) >= 2 else None})
    return groups, offered


def source(url):
    try:
        parts = urlsplit(url or "")
    except ValueError:
        return ""
    return url if parts.scheme == "https" and parts.hostname in SOURCE_HOSTS else ""


def table(groups, offered, t):
    head = "".join(f'<th scope="col">{E(s)}</th>' for s in SHOPS)
    body = []
    for g in groups:
        cells = []
        for i, shop in enumerate(SHOPS):
            if not offered[i]:
                cells.append(f'<td data-label="{E(shop)}"><div><span class="jp-none">{t["none_shop"]}</span></div></td>')
                continue
            price, row = g["values"][i], g["rows"][i]
            best = not g["outdated"][i] and price is not None and price == g["highest"]
            label = f'<span class="jp-price">{money(price)}</span>'
            url = source(row["source_url"]) if row else ""
            if url:
                label = f'<a href="{E(url, quote=True)}" rel="noopener">{label}</a>'
            badge = f'<span class="jp-badge">{t["max"]}</span>' if best else ""
            if row and g["outdated"][i]:
                badge += f'<span class="jp-stale">{t["stale"]}</span>'
            cls = ' class="jp-best"' if best else ""
            cells.append(f'<td data-label="{E(shop)}"{cls}><div>{label}{badge}</div></td>')
        body.append(f'<tr><th scope="row">{E(g["storage"])}</th>{"".join(cells)}'
                    f'<td data-label="{t["spread"]}"><span class="jp-spread">{money(g["spread"])}</span></td></tr>')
    return (f'<table class="jp-table"><thead><tr><th scope="col">{t["storage"]}</th>{head}'
            f'<th scope="col">{t["spread"]}</th></tr></thead><tbody>{"".join(body)}</tbody></table>')


def sell_minima(rows, model, condition):
    """各容量最低刊登價；同價依等級、商品連結排序，與前端一致。"""
    grades = ("未使用品", "中古A", "中古B", "中古C")
    allowed = ("未使用品",) if condition == "未開封" else ("中古A", "中古B", "中古C")
    found = [r for r in rows if r.get("shop") == "イオシス" and r.get("model") == model
             and r.get("carrier") == "SIMフリー" and r.get("condition") in allowed
             and isinstance(r.get("price_jpy"), int) and r["price_jpy"] > 0]
    return [min((r for r in found if r.get("storage") == storage),
                key=lambda r: (r["price_jpy"], grades.index(r["condition"]), r.get("source_url", "")))
            for storage in STORAGES if any(r.get("storage") == storage for r in found)]


def sell_block(payload, model, condition, t):
    rows = sell_minima(payload.get("sell", []), model, condition)
    if not rows:
        return ""
    end = reference_time(payload)
    cells = []
    for row in rows:
        at = timestamp(row.get("last_checked"))
        stale = end is not None and at is not None and end - at > 48 * 3600
        label = f'<span class="jp-price">{money(row["price_jpy"])}</span>'
        url = row.get("source_url", "")
        try:
            parts = urlsplit(url)
            safe = parts.scheme == "https" and parts.hostname == "iosys.co.jp"
        except ValueError:
            safe = False
        if safe:
            label = f'<a href="{E(url, quote=True)}" rel="noopener">{label}</a>'
        badge = f'<span class="jp-stale">{t["stale"]}</span>' if stale else ""
        cells.append(f'<li class="jp-sell-item"><strong>{E(row["storage"])}</strong> '
                     f'<span class="{"jp-outdated" if stale else ""}">{label} · {E(row["condition"])}</span>{badge}'
                     f'<small>{E(t["sell_checked"])}{E(checked_at([row]) or "—")}（日本時間）</small></li>')
    return (f'<div class="jp-sell"><h3>{t["sell"]}</h3><p class="hint">{t["sell_note"]}</p>'
            f'<ul>{"".join(cells)}</ul></div>')


def best_line(groups, t, key):
    for g in groups:
        if g["highest"] is not None:
            shop = next(SHOPS[i] for i, v in enumerate(g["values"]) if v == g["highest"] and not g["outdated"][i])
            return t[key].format(s=g["storage"], shop=shop, p=money(g["highest"]))
    return ""


def checked_at(latest):
    """依真正時間排序並轉日本時間；沒有時區或格式錯誤的來源不猜測。"""
    times = []
    for row in latest:
        try:
            value = datetime.fromisoformat(str(row.get("last_checked", "")).replace("Z", "+00:00"))
            if value.tzinfo:
                times.append(value.astimezone(ZoneInfo("Asia/Tokyo")))
        except ValueError:
            continue
    return max(times).strftime("%Y-%m-%d %H:%M") if times else ""


def model_url(site_url, lang, model):
    return site_url + "kaitori/" + slug(model) + "/" + ("" if lang == "ja" else "cht/")


def page_html(payload, model, lang, site_url, models=MODELS):
    """models 是本次實際產生頁面的機型，「其他機型」只連到這些頁。"""
    t = TEXT[lang]
    latest = payload.get("latest") or []
    when = checked_at([r for r in latest if r.get("model") == model])
    year, month = (when[:4], str(int(when[5:7]))) if when else ("", "")
    title = t["title"].format(m=model, y=year, mo=month)
    if not when:
        title = title.replace("【年月】", "")
    new_groups, new_offered = comparison(latest, model, "未開封", stale_shops(payload))
    used_groups, used_offered = comparison(latest, model, "中古上限", stale_shops(payload))
    bests = [b for b in (best_line(new_groups, t, "best"), best_line(used_groups, t, "best_used")) if b]
    lead = t["lead"].format(m=model, t=when or "—") + (t["sep"].join(bests) + t["end"] if bests else "")
    description = lead + t["desc_tail"] if len(lead + t["desc_tail"]) <= 160 else lead
    url = model_url(site_url, lang, model)
    other_lang = "zh" if lang == "ja" else "ja"
    up = "../../" if lang == "ja" else "../../../"
    root = up                                          # 網站根目錄
    jp_root = up + "jp/"                               # jp/（jp.css 所在，兩個語言共用）
    home = "../" if lang == "ja" else "../../cht/"      # 同語言的日本買取主頁
    ld = json.dumps({"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
        {"@type": "ListItem", "position": 1, "name": t["brand"], "item": site_url},
        {"@type": "ListItem", "position": 2, "name": t["top"], "item": site_url + ("kaitori/" if lang == "ja" else "kaitori/cht/")},
        {"@type": "ListItem", "position": 3, "name": model, "item": url}]}, ensure_ascii=False).replace("</", "<\\/")
    sections = []
    for cond, sid, groups, offered in (("未開封", "new", new_groups, new_offered),
                                       ("中古上限", "used", used_groups, used_offered)):
        content = table(groups, offered, t) if groups else f'<p class="empty">{t["empty"]}</p>'
        sections.append(f'<section class="card" data-model-cond="{cond}" aria-labelledby="{sid}-title">'
                        f'<div class="card-head"><h2 id="{sid}-title">'
                        f'{E(t["h2"].format(c=t["cond"][cond]))}</h2></div>'
                        f'<p class="intro">{E(t["cond_note"][cond])}</p>{content}{sell_block(payload, model, cond, t)}'
                        f'<p class="hint"><a href="{home}?m={E(model.replace(" ", "+"))}'
                        f'{"&amp;c=used" if cond != "未開封" else ""}">{t["interactive"]}</a></p></section>')
    nxt = "" if lang == "ja" else "cht/"
    others = "".join(f'<li><a href="{'../' if lang == 'ja' else '../../'}{slug(m)}/{nxt}">{E(m)}</a></li>' for m in models if m != model)
    switch = "cht/" if lang == "ja" else "../"
    hreflang = "".join(f'  <link rel="alternate" hreflang="{TEXT[l]["lang"]}" href="{E(model_url(site_url, l, model))}">\n'
                       for l in ("zh", "ja"))
    robots = '  <meta name="robots" content="noindex,follow">\n' if lang == "zh" else ""
    return f"""<!doctype html>
<html lang="{t['lang']}">
<head>
  <!-- Google tag (gtag.js)：Google Analytics 4，Search Console 也靠這段驗證擁有權 -->
  <script async src="https://www.googletagmanager.com/gtag/js?id={GA_ID}"></script>
  <script>
    window.dataLayer = window.dataLayer || [];
    function gtag(){{dataLayer.push(arguments);}}
    gtag('js', new Date());

    gtag('config', '{GA_ID}');
    if (location.hostname === 'macshop.crawlsnek.com') {{
      gtag('config', 'G-ZCY3R6PPNS', {{content_group: 'PTT MacShop'}});
    }}
  </script>
  <meta charset="utf-8">
  <meta name="viewport" content="width=device-width, initial-scale=1">
  <link rel="icon" type="image/svg+xml" href="{root}favicon.svg">
  <title>{E(title)}</title>
{robots}  <meta name="description" content="{E(description)}">
  <link rel="canonical" href="{E(url)}">
{hreflang}{social_meta(title, description, url, site_url, locale='ja_JP' if lang == 'ja' else 'zh_TW')}
  <link rel="stylesheet" href="{root}style.css">
  <link rel="stylesheet" href="{jp_root}jp.css">
  <script defer src="{jp_root}jp.js"></script>
  <script type="application/ld+json">{ld}</script>
</head>
<body data-model-page="true">
  <header class="top">
    <div class="wrap">
      <a class="back" href="{home}">← {E(t['top'])}</a>
      <a class="jp-lang" href="{switch}" hreflang="{TEXT[other_lang]['lang']}" lang="{TEXT[other_lang]['lang']}">{t['switch']}</a>
      <h1>{E(t['h1'].format(m=model))}</h1>
      <p class="sub">{E(lead)}</p>
      <div class="jp-cond" role="group" aria-label="{t['condition_label']}"><button type="button" data-cond="未開封" aria-pressed="true">{t['cond']['未開封']}</button><button type="button" data-cond="中古上限" aria-pressed="false">{t['cond']['中古上限']}</button></div>
    </div>
  </header>
  <main class="wrap">
    {''.join(sections)}
    <nav class="card" aria-labelledby="others-title"><div class="card-head"><h2 id="others-title">{t['others']}</h2></div><ul class="jp-models">{others}</ul></nav>
    <footer class="jp-footer">
      <p class="by-crawlsnek">{t['by']}</p>
    </footer>
  </main>
</body>
</html>
"""


def render_jp_pages(out_dir, payload, site_url):
    """輸出 kaitori/<slug>/（日文，主版本）與 jp/<slug>/（中文，noindex），並把主頁的機型連結與預設比較表寫進 HTML。

    中文版在日文頁底下的 cht/（kaitori/<slug>/cht/、kaitori/cht/）。回傳要列入 sitemap 的網址（只有日文版）。
    jp.css、jp.js、data.json 仍在 jp/，兩個語言共用。
    """
    out = Path(out_dir)
    latest = payload.get("latest") or []
    models = [m for m in MODELS if any(r.get("model") == m for r in latest)]
    urls = []
    for model in models:
        for lang in ("zh", "ja"):
            path = out / "kaitori" / slug(model) / ("" if lang == "ja" else "cht") / "index.html"
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(page_html(payload, model, lang, site_url, models), encoding="utf-8")
            if lang == "ja":
                urls.append(model_url(site_url, lang, model))
    for lang, rel in (("zh", Path("cht") / "index.html"), ("ja", Path("index.html"))):
        (out / "kaitori" / rel).parent.mkdir(parents=True, exist_ok=True)
        (out / "kaitori" / rel).write_text((Path(__file__).parent / "kaitori" / rel).read_text(encoding="utf-8"), encoding="utf-8")
    for lang, index in (("zh", out / "kaitori" / "cht" / "index.html"), ("ja", out / "kaitori" / "index.html")):
        html = index.read_text(encoding="utf-8")
        tail = "/cht/" if lang == "zh" else "/"
        head = "../" if lang == "zh" else ""
        links = '<ul class="jp-models">' + "".join(f'<li><a href="{head}{slug(m)}{tail}">{E(m)}</a></li>' for m in models) + "</ul>"
        html = html.replace("<!--JP_MODEL_LINKS-->", links)
        when = checked_at(latest)
        if when:
            label = "最終確認：" if lang == "ja" else "最近確認："
            html = re.sub(r'<p class="sub" id="updated">.*?</p>',
                          lambda _: f'<p class="sub" id="updated" data-snapshot="true">{label}{E(when)}（日本時間）</p>',
                          html, count=1)
        # 預設機型（18 Pro）的未開封比較表先寫進 HTML，JavaScript 載入後再接手。
        groups, offered = comparison(latest, "iPhone 18 Pro", "未開封", stale_shops(payload))
        if groups:
            html = re.sub(r'(<div id="comparison" aria-live="polite">).*?(</div>)',
                          lambda m: m[1] + table(groups, offered, TEXT[lang]) + m[2], html, count=1, flags=re.S)
        html = html.replace("<!--JP_SELL-->", sell_block(payload, "iPhone 18 Pro", "未開封", TEXT[lang]))
        index.write_text(html, encoding="utf-8")
    return urls
