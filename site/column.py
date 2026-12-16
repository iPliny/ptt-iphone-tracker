"""每週專欄「二手 iPhone 行情週報」：產生每期統計快照，並在建置網站時輸出靜態頁面。

一期涵蓋一週（週日～週六，台灣時間）。排程在週日晚上（日本時間 21:00）執行：
    python site/column.py                 # 為上一個完整週產生一期，已存在就跳過
    python site/column.py --date 2026-10-04 --force
每期的統計存成 data/column/<週日日期>.json，之後資料再變動也不改舊期數字；
文章內文在建置網站時由統計套範本產生（build_site.py 會呼叫 render_column）。
"""
from seo import social_meta
import argparse
import html
import json
import os
import statistics
from datetime import date, datetime, timedelta

import build_site as S

COLUMN_DIR = os.path.join(S.DATA_DIR, "column")
COLUMN_TITLE = "二手 iPhone 行情週報"
BRAND = "PTT MacShop交易觀測"
GA_ID = "G-G3GH12TQSZ"
TOP_GROUPS = 8      # 表格列出幾組型號×容量
MAX_CHARS = 1000    # 內文（導言＋各段）字數上限
FAST_MIN = 2        # 售出天數至少幾筆才列入「賣得最快」


# ---------- 統計 ----------

def week_bounds(today):
    """today 之前最近一個完整的週日～週六。週日執行時就是剛結束的那一週。"""
    back = (today.weekday() - 5) % 7 or 7   # 距離上一個週六幾天（Mon=0 … Sat=5）
    end = today - timedelta(days=back)
    return end - timedelta(days=6), end


def median_int(values):
    return int(statistics.median(values)) if values else None


def parse_price_change(detail):
    """'42000 → 39500' → (42000, 39500)；格式不對，或降幅超過一半、漲幅超過一倍（多半是價格抓錯）回傳 None。"""
    try:
        a, b = (S.to_int(x) for x in (detail or "").split("→"))
    except ValueError:
        return None
    if not (a and b) or not (S.OUTLIER_LOW * a <= b <= S.OUTLIER_HIGH * a):
        return None
    return a, b


def load_tracked(data_dir):
    raw = S.read_csv(os.path.join(data_dir, "listings.csv"))
    events = S.read_csv(os.path.join(data_dir, "events.csv"))
    events = S.attach_price_times(events, S.read_csv(os.path.join(data_dir, "price_event_times.csv")))
    events = [e for e in events if not S.implausible_price_change(e)]
    listings, _ = S.load_priced(raw, data_dir)  # 和網站用同一套異常價格判斷；週報只用單支刊登
    events = S.tracked_events(events, listings)
    first_seen = min((d for d in (S.day_of(r.get("first_seen")) for r in raw) if d), default=None)
    return listings, events, first_seen


def week_counts(listings, events, del_day, start, end):
    """一週內的新刊登、售出、刪文、改價，以及週六結束時仍在架上的篇數。"""
    def inweek(d):
        return bool(d) and start <= d <= end

    new = [r for r in listings if inweek(S.day_of(r["post_time"]))]
    sold = [r for r in listings if r["status"] == "已售出" and inweek(S.day_of(r["sold_at"]))]
    deleted = [r for r in listings if r["status"] == "已刪除" and inweek(del_day.get(r["url"]))]
    changes = [parse_price_change(e.get("detail")) for e in events
               if e.get("event") == "價格變動" and inweek(S.day_of(e.get("time")))]
    changes = [c for c in changes if c and c[0] != c[1]]
    cuts = [(a - b) / a * 100 for a, b in changes if b < a]
    on_shelf = 0
    for r in listings:
        posted = S.day_of(r["post_time"])
        if not posted or posted > end:
            continue
        gone = S.gone_day(r, del_day)
        if gone is None or gone > end:
            on_shelf += 1
    return new, sold, deleted, {
        "new": len(new), "sold": len(sold), "deleted": len(deleted),
        "brand_new": sum(1 for r in new if r["brand_new"]),
        "price_changes": len(changes), "price_cuts": len(cuts),
        "price_raises": len(changes) - len(cuts),
        "avg_cut_pct": round(statistics.mean(cuts), 1) if cuts else None,
        "on_shelf": on_shelf,
    }


def group_by(rows, key):
    out = {}
    for r in rows:
        out.setdefault(key(r), []).append(r)
    return out


def price_groups(new, sold, brand_new):
    """本週刊登的型號×容量價格（全新與二手分開，避免全新機拉高二手行情）。"""
    pick = [r for r in new if r["price"] and r["model"] and r["brand_new"] == brand_new]
    sold_by = group_by([r for r in sold if r["price"] and r["model"] and r["brand_new"] == brand_new],
                       lambda r: (r["model"], r["storage"]))
    out = []
    for (model, storage), items in group_by(pick, lambda r: (r["model"], r["storage"])).items():
        prices = [r["price"] for r in items]
        sold_prices = [r["price"] for r in sold_by.get((model, storage), [])]
        out.append({"model": model, "storage": storage, "listed": len(items),
                    "median_price": median_int(prices), "min_price": min(prices), "max_price": max(prices),
                    "sold": len(sold_prices), "median_sold_price": median_int(sold_prices)})
    out.sort(key=lambda g: (-g["listed"], -g["sold"], g["model"], g["storage"]))
    return out


def fast_models(sold):
    """本週售出、有售出天數的機型，依售出天數中位數由快到慢。"""
    timed = [r for r in sold if r["model"] and r["days_to_sell"] is not None]
    out = [{"model": m, "n": len(items), "median_days": round(statistics.median(r["days_to_sell"] for r in items), 1)}
           for m, items in group_by(timed, lambda r: r["model"]).items() if len(items) >= FAST_MIN]
    out.sort(key=lambda g: (g["median_days"], -g["n"], g["model"]))
    return out


def biggest_cut(listings, events, start, end):
    """本週降價金額最大的一次（型號、容量、原價、新價）。"""
    by_url = {r["url"]: r for r in listings}
    best = None
    for ev in events:
        if ev.get("event") != "價格變動" or not (start <= (S.day_of(ev.get("time")) or "") <= end):
            continue
        c, r = parse_price_change(ev.get("detail")), by_url.get(ev.get("source_url"))
        if c and r and r["model"] and c[1] < c[0] and (best is None or c[0] - c[1] > best["from"] - best["to"]):
            best = {"model": r["model"], "storage": r["storage"], "from": c[0], "to": c[1]}
    return best


def compute_issue(data_dir, start, end, now=None):
    """一期的統計快照。start／end 是 date（週日／週六）。"""
    listings, events, first_seen = load_tracked(data_dir)
    del_day = S.deleted_dates(events)
    s, e = start.isoformat(), end.isoformat()
    new, sold, _, counts = week_counts(listings, events, del_day, s, e)
    timed = [r["days_to_sell"] for r in sold if r["days_to_sell"] is not None]
    issue = {
        "week_start": s, "week_end": e,
        "generated_at": (now or datetime.now()).strftime("%Y-%m-%d %H:%M:%S"),
        **counts,
        "median_days": round(statistics.median(timed), 1) if timed else None,
        "days_samples": len(timed),
        "groups": price_groups(new, sold, brand_new=False)[:TOP_GROUPS],
        "new_groups": price_groups(new, sold, brand_new=True)[:3],
        "fast": fast_models(sold)[:5],
        "battery_listed": median_int([r["battery"] for r in new if not r["brand_new"] and r["battery"]]),
        "battery_sold": median_int([r["battery"] for r in sold if not r["brand_new"] and r["battery"]]),
        "biggest_cut": biggest_cut(listings, events, s, e),
        "prev": None,
    }
    # 追蹤開始前的週次資料不完整，不拿來比較
    ps, pe = start - timedelta(days=7), start - timedelta(days=1)
    if first_seen and first_seen <= ps.isoformat():
        pnew, psold, _, pcounts = week_counts(listings, events, del_day, ps.isoformat(), pe.isoformat())
        issue["prev"] = {**pcounts, "medians": {
            f"{g['model']}|{g['storage']}": g["median_price"]
            for g in price_groups(pnew, psold, brand_new=False) if g["listed"] >= 2}}
    return issue


def issue_path(week_start, column_dir=COLUMN_DIR):
    return os.path.join(column_dir, f"{week_start}.json")


def load_issues(column_dir=COLUMN_DIR):
    """所有期數，最新的在最前面。"""
    if not os.path.isdir(column_dir):
        return []
    issues = []
    for name in os.listdir(column_dir):
        if name.endswith(".json"):
            with open(os.path.join(column_dir, name), encoding="utf-8") as f:
                issues.append(json.load(f))
    return sorted(issues, key=lambda i: i["week_start"], reverse=True)


def write_issue(data_dir=S.DATA_DIR, today=None, force=False, column_dir=None):
    column_dir = column_dir or os.path.join(data_dir, "column")
    start, end = week_bounds(today or datetime.now(S.TAIPEI).date())
    path = issue_path(start.isoformat(), column_dir)
    if os.path.exists(path) and not force:
        return path, False
    issue = compute_issue(data_dir, start, end)
    os.makedirs(column_dir, exist_ok=True)
    with open(path, "w", encoding="utf-8") as f:
        json.dump(issue, f, ensure_ascii=False, indent=1)
        f.write("\n")
    return path, True


# ---------- 文字 ----------

def money(n):
    return f"${n:,}"


def short_date(d, with_year=True):
    d = date.fromisoformat(d)
    return f"{d.year}/{d.month}/{d.day}" if with_year else f"{d.month}/{d.day}"


def week_label(issue):
    s, e = issue["week_start"], issue["week_end"]
    return f"{short_date(s)}–{short_date(e, with_year=s[:4] != e[:4])}"


def name(g):
    return f"{g['model']} {g['storage']}".strip()


def pct(a, b):
    return round(a / b * 100) if b else 0


def diff_phrase(now, before, unit):
    if before is None:
        return ""
    if now == before:
        return "和上週持平"
    word = "增加" if now > before else "減少"
    tail = f"（{'+' if now > before else '−'}{pct(abs(now - before), before)}%）" if before else ""
    return f"比上週{word} {abs(now - before)} {unit}{tail}"


def heat_comment(issue):
    if not issue["new"]:
        return "本週沒有新的販售文。"
    ratio = issue["sold"] / issue["new"]
    if ratio >= 0.5:
        return "售出數超過新刊登的一半，買氣相當熱絡。"
    if ratio >= 0.3:
        return "售出約為新刊登的三到五成，買賣雙方大致平衡。"
    return "售出不到新刊登的三成，架上選擇多、賣家競爭較激烈，買方議價空間相對大。"


def trim(lead, sections):
    return len(lead) + sum(len(p) for sec in sections for p in sec["body"])


def article(issue):
    """依統計快照產生一期的標題、摘要與各段內文（1000 字以內）。"""
    label = week_label(issue)
    groups, fast, prev = issue["groups"], issue["fast"], issue["prev"]
    top = groups[0] if groups else None
    medians = (prev or {}).get("medians", {})

    title = f"【{label}】PTT MacShop 二手 iPhone 行情週報"
    if top:
        title += f"｜{name(top)} 二手價約 {money(top['median_price'])}"
    desc = (f"{label} PTT MacShop 版二手 iPhone 價格與成交整理：本週新刊登 {issue['new']} 篇、售出 {issue['sold']} 支"
            + (f"，刊登最多的 {name(top)} 二手刊登價中位數 {money(top['median_price'])}" if top else "")
            + "，並整理賣得最快的機型與降價情況。")
    lead = (f"{label} 這一週（週日到週六），PTT MacShop 版共有 {issue['new']} 篇 iPhone 販售文、"
            f"{issue['sold']} 支被標為售出。本期週報整理最多人賣的機型與二手價、賣得最快的型號，以及賣家降價的情況，"
            "想買或想賣二手 iPhone 前，可以先用這些數字抓行情。")

    points = [f"本週新刊登 {issue['new']} 篇、售出 {issue['sold']} 支、刪文 {issue['deleted']} 篇。"]
    if top:
        points.append(f"刊登最多的是 {name(top)}（{top['listed']} 篇），二手刊登價中位數 {money(top['median_price'])}。")
    if fast:
        points.append(f"賣得最快的是 {fast[0]['model']}，售出天數中位數 {fast[0]['median_days']} 天。")
    if issue["price_cuts"]:
        points.append(f"賣家降價 {issue['price_cuts']} 次，平均降幅 {issue['avg_cut_pct']}%。")

    sections = []
    optional = []  # 超過字數上限時依序拿掉的段落：(段落 id, 文字)

    # 1. 交易熱度
    p = [f"本週 MacShop 版新增 {issue['new']} 篇 iPhone 販售文，其中全新未拆封 {issue['brand_new']} 篇"
         f"（{pct(issue['brand_new'], issue['new'])}%）。同一週偵測到 {issue['sold']} 支售出、{issue['deleted']} 篇刪文，"
         f"週六結束時仍有 {issue['on_shelf']} 篇在架上。"]
    if prev:
        p.append(f"新刊登{diff_phrase(issue['new'], prev['new'], '篇')}，售出{diff_phrase(issue['sold'], prev['sold'], '支')}。")
    p.append(heat_comment(issue))
    sections.append({"id": "heat", "h": "這週 PTT MacShop 二手 iPhone 交易熱不熱？", "body": ["".join(p)]})

    # 2. 機型與二手價
    body = []
    if top:
        parts = [f"{name(g)}（{g['listed']} 篇，中位數 {money(g['median_price'])}）" for g in groups[:3]]
        s = f"只看二手（非全新）刊登，本週最多人賣的是 {parts[0]}"
        if len(parts) > 1:
            s += "，其次是 " + "、".join(parts[1:])
        s += "。"
        moves = []
        for g in groups[:3]:
            before = medians.get(f"{g['model']}|{g['storage']}")
            if before and before != g["median_price"]:
                d = g["median_price"] - before
                moves.append(f"{name(g)} 中位數{'上漲' if d > 0 else '下跌'} {money(abs(d))}")
        if moves:
            s += "和上週相比，" + "、".join(moves) + "。"
        body.append(s)
        s = f"{name(top)} 本週刊登價從 {money(top['min_price'])} 到 {money(top['max_price'])} 都有"
        if top["median_sold_price"]:
            s += f"，已售出的 {top['sold']} 支最後標價中位數是 {money(top['median_sold_price'])}"
        body.append(s + "，價差可能來自電池健康度、保固與外觀。")
        optional.append(("models", body[-1]))
        ng = issue["new_groups"]
        if ng:
            parts = [f"{name(g)}（{g['listed']} 篇，中位數 {money(g['median_price'])}）" for g in ng[:2]]
            body.append("全新未拆封機則以 " + "、".join(parts) + "最多，價格明顯高於同型號二手機，比價時要分開看。")
            optional.append(("models", body[-1]))
    else:
        body.append("本週沒有可以統計價格的二手刊登。")
    sections.append({"id": "models", "h": "哪些 iPhone 最多人賣？二手價多少？", "body": body, "table": bool(groups)})

    # 3. 售出速度
    speed = []
    if fast:
        parts = [f"{g['model']}（{g['median_days']} 天，{g['n']} 支）" for g in fast[:3]]
        speed.append("本週賣得最快的是 " + "、".join(parts) + "。")
    if issue["median_days"] is not None:
        speed.append(f"{issue['days_samples']} 筆售出紀錄的售出天數中位數是 {issue['median_days']} 天。")
    if speed:
        sections.append({"id": "speed", "h": "哪些機型賣得最快？" if fast else "本週售出天數", "body": speed})

    # 電池健康度
    bl, bs = issue.get("battery_listed"), issue.get("battery_sold")
    if bl and bs:
        s = f"有標電池健康度的二手機中，本週新刊登的中位數是 {bl}%，本週售出的是 {bs}%。"
        if bs > bl:
            s += "售出的機子電池普遍比較好，想賣得快，電池狀況值得在文章裡寫清楚。"
        elif bs < bl:
            s += "售出機的電池反而略低，價格夠便宜時，電池差一點的機子一樣有人買。"
        else:
            s += "兩者差不多，這週電池健康度不是買家挑選的主要差別。"
        sections.append({"id": "battery", "h": "電池健康度會影響好不好賣嗎？", "body": [s]})
        optional.append(("battery", s))

    # 4. 降價
    if issue["price_changes"]:
        s = (f"本週偵測到 {issue['price_changes']} 次改價，其中降價 {issue['price_cuts']} 次、漲價 {issue['price_raises']} 次。")
        if issue["price_cuts"]:
            s += f"降價的平均幅度是 {issue['avg_cut_pct']}%。"
            b = issue.get("biggest_cut")
            if b:
                s += f"降最多的是一篇 {name(b)}，從 {money(b['from'])} 降到 {money(b['to'])}。"
            s += "想撿便宜的人，可以多留意剛降價的文章。"
    else:
        s = "本週沒有偵測到改價，賣家大多維持原本的標價。"
    sections.append({"id": "price-cut", "h": "賣家有在降價嗎？", "body": [s]})

    # 5. 買賣建議
    tips = []
    if top:
        tips.append(f"想買的人可以把上表的刊登價中位數當出價基準，例如 {name(top)} 低於 {money(top['median_price'])} 的文章就算不錯的價格；")
    tips.append("想賣的人可以參考同型號、同容量的中位數訂價，標價明顯高於中位數時，可能要等比較久或需要降價。")
    sections.append({"id": "tips", "h": "想買或想賣二手 iPhone，可以怎麼參考？", "body": ["".join(tips)]})

    for sec_id, text in optional:  # 字數上限：從最不重要的段落開始拿掉
        if trim(lead, sections) <= MAX_CHARS:
            break
        sec = next(x for x in sections if x["id"] == sec_id)
        sec["body"].remove(text)
    sections = [x for x in sections if x["body"]]

    faq = []
    if top:
        faq.append({"q": f"二手 {name(top)} 現在大概多少錢？",
                    "a": f"{label} 這週 PTT MacShop 版的二手 {name(top)} 共 {top['listed']} 篇，刊登價中位數 {money(top['median_price'])}，"
                         f"價格區間 {money(top['min_price'])}～{money(top['max_price'])}。"})
    faq += [
        {"q": "週報多久更新一次？",
         "a": "每週日晚上 8 點（台灣時間）出刊，統計剛結束的週日到週六。每天的即時動態可以看網站首頁。"},
    ]
    return {"title": title, "description": desc, "lead": lead, "points": points, "sections": sections, "faq": faq}


# ---------- 頁面 ----------

E = html.escape


def issue_url(issue):
    return f"{S.SITE_URL}column/{issue['week_start']}/"


def price_table(issue, model_link):
    rows = "".join(
        f'<tr><th scope="row"><a href="{E(model_link(g["model"]))}">{E(g["model"])}</a> {E(g["storage"])}</th>'
        f'<td class="num">{g["listed"]}</td><td class="num">{money(g["median_price"])}</td>'
        f'<td class="num">{money(g["min_price"])}～{money(g["max_price"])}</td><td class="num">{g["sold"]}</td></tr>'
        for g in issue["groups"])
    return ('<div class="scroll"><table><caption>本週二手 iPhone 刊登價（不含全新未拆）</caption>'
            '<thead><tr><th scope="col">型號／容量</th><th scope="col" class="num">刊登</th>'
            '<th scope="col" class="num">刊登價中位數</th><th scope="col" class="num">價格區間</th>'
            f'<th scope="col" class="num">本週售出</th></tr></thead><tbody>{rows}</tbody></table></div>')


def issue_for_weekly(issues, weekly_id):
    """週報出刊日（週日）對應的統計：出刊日前一週（週日～週六）那一期，即 week_start ＝ 出刊日 − 7 天。"""
    try:
        want = (date.fromisoformat(weekly_id) - timedelta(days=7)).isoformat()
    except ValueError:
        return None
    return next((i for i in issues if i["week_start"] == want), None)


def weekly_section(issue, root):
    """併入週報頁的統計區塊（原 /column/ 該期的重點、各段與表格、常見問題）；回傳 (HTML, FAQ 清單)。"""
    from model_pages import model_url_path
    a = article(issue)
    model_link = lambda m: root + model_url_path(m)  # noqa: E731
    out = [f'<section id="weekly-data"><h2>{E(week_label(issue))} 的統計數據</h2>',
           f'<ul>{"".join(f"<li>{E(x)}</li>" for x in a["points"])}</ul>']
    for sec in a["sections"]:
        out.append(f'<h3>{E(sec["h"])}</h3>')
        out += [f"<p>{E(p)}</p>" for p in sec["body"]]
        if sec.get("table"):
            out.append(price_table(issue, model_link))
    out.append("<h3>常見問題</h3><dl class=\"faq\">" + "".join(
        f"<dt>Q. {E(f['q'])}</dt><dd>A. {E(f['a'])}</dd>" for f in a["faq"]) + "</dl>")
    out.append(f'<p class="hint"><a href="{root}market/#faq">算法說明</a></p></section>')
    return "".join(out), a["faq"]


def page_html(issue, issues, root):
    """一期的完整頁面。root 是回到網站根目錄的相對路徑（'../' 或 '../../'）。"""
    a = article(issue)
    url = issue_url(issue)
    published = issue["generated_at"][:10]
    label = week_label(issue)
    from model_pages import model_url_path
    model_link = lambda m: root + model_url_path(m)  # noqa: E731

    json_ld = [
        {"@context": "https://schema.org", "@type": "Article", "headline": a["title"],
         "description": a["description"], "inLanguage": "zh-Hant-TW",
         "datePublished": published, "dateModified": published, "mainEntityOfPage": url,
         "author": {"@type": "Organization", "name": BRAND, "url": S.SITE_URL},
         "publisher": {"@type": "Organization", "name": BRAND, "url": S.SITE_URL}},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": i + 1, "name": n, "item": u} for i, (n, u) in enumerate(
                [(BRAND, S.SITE_URL), (COLUMN_TITLE, S.SITE_URL + "column/"), (label, url)])]},
        {"@context": "https://schema.org", "@type": "FAQPage", "mainEntity": [
            {"@type": "Question", "name": f["q"], "acceptedAnswer": {"@type": "Answer", "text": f["a"]}}
            for f in a["faq"]]},
    ]
    ld = json.dumps(json_ld, ensure_ascii=False).replace("</", "<\\/")

    out = [f"""<!doctype html>
<html lang="zh-Hant-TW">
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
  <title>{E(a['title'])}｜{BRAND}</title>
  <meta name="description" content="{E(a['description'])}">
  <link rel="canonical" href="{E(url)}">
{social_meta(a['title'], a['description'], url, S.SITE_URL, og_type='article')}
  <link rel="stylesheet" href="{root}style.css">
  <script type="application/ld+json">{ld}</script>
</head>
<body class="column">
  <header class="top">
    <div class="wrap">
      <nav class="crumbs" aria-label="breadcrumb"><a href="{root}">{BRAND}</a> › <a href="{root}column/">{COLUMN_TITLE}</a> › <span>{E(label)}</span></nav>
    </div>
  </header>
  <main class="wrap">
    <article class="card col-article">
      <p class="issue">{E(label)}</p>
      <h1>{E(a['title'])}</h1>
      <p class="hint"><time datetime="{published}">{short_date(published)} 出刊</time></p>
      <p>{E(a['lead'])}</p>
      <section class="points">
        <h2>本期重點</h2>
        <ul>{''.join(f'<li>{E(x)}</li>' for x in a['points'])}</ul>
      </section>
      <nav class="toc" aria-label="目次">
        <p class="toc-title">目次</p>
        <ol>{''.join(f'<li><a href="#{s["id"]}">{E(s["h"])}</a></li>' for s in a['sections'])}<li><a href="#faq">常見問題</a></li></ol>
      </nav>
"""]
    for sec in a["sections"]:
        out.append(f'      <section id="{sec["id"]}">\n        <h2>{E(sec["h"])}</h2>\n')
        out += [f"        <p>{E(p)}</p>\n" for p in sec["body"]]
        if sec.get("table"):
            out.append("        " + price_table(issue, model_link) + "\n")
        out.append("      </section>\n")
    faq = "".join(f"<dt>Q. {E(f['q'])}</dt><dd>A. {E(f['a'])}</dd>" for f in a["faq"])
    out.append(f"""      <section id="faq">
        <h2>常見問題</h2>
        <dl class="faq">{faq}</dl>
      </section>
      <p class="hint"><a href="{root}market/#faq">算法說明</a></p>
    </article>
""")
    if len(issues) > 1:
        current = ' aria-current="page"'
        items = "".join(
            f'<li><a href="{root}column/{i["week_start"]}/"{current if i is issue else ""}>{E(article(i)["title"])}</a></li>'
            for i in issues)
        out.append(f'    <section class="card back-issues"><h2>歷期週報</h2><ul>{items}</ul></section>\n')
    out.append(f"""  </main>
  <footer class="wrap foot">
    <p>{COLUMN_TITLE}由 <a href="{root}">{BRAND}</a> 依 PTT MacShop 版公開文章自動整理，每週日晚上 8 點（台灣時間）更新。另有每週觀察專文 <a href="{root}weekly/">iPhone 二手週報</a>。</p>
    <p class="by-crawlsnek">由 <a href="https://crawlsnek.com/">CrawlSnek</a> 提供</p>
  </footer>
</body>
</html>
""")
    return "".join(out)


def render_column(out_dir, data_dir=S.DATA_DIR):
    """輸出 column/index.html（最新一期全文）與每期的 column/<週日>/index.html；回傳各期網址。"""
    issues = load_issues(os.path.join(data_dir, "column"))
    if not issues:
        return []
    col = os.path.join(out_dir, "column")
    for issue in issues:
        os.makedirs(os.path.join(col, issue["week_start"]), exist_ok=True)
        with open(os.path.join(col, issue["week_start"], "index.html"), "w", encoding="utf-8") as f:
            f.write(page_html(issue, issues, "../../"))
    # 入口頁顯示最新一期全文，canonical 指向該期網址（和好市多專案的本月話題相同）
    with open(os.path.join(col, "index.html"), "w", encoding="utf-8") as f:
        f.write(page_html(issues[0], issues, "../"))
    return [issue_url(i) for i in issues]


def main():
    ap = argparse.ArgumentParser(description="產生每週專欄的統計快照")
    ap.add_argument("--date", help="以這天（台灣時間）為準找上一個完整週，預設今天")
    ap.add_argument("--data", default=S.DATA_DIR, help="CSV 所在目錄（預設 data/）")
    ap.add_argument("--force", action="store_true", help="這期已存在也重新產生")
    args = ap.parse_args()
    today = date.fromisoformat(args.date) if args.date else None
    path, written = write_issue(args.data, today, args.force)
    print(f"[COLUMN] {'已寫入' if written else '已存在，略過'} {path}")


if __name__ == "__main__":
    main()
