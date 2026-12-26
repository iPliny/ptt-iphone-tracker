"""「關於・資料方法」頁：每次建置產生 about/index.html，說明資料來源與算法。"""
import json
import os
from html import escape as E

from seo import social_meta
import build_site as S

TITLE = "關於本站・資料方法"
BRAND = "PTT MacShop交易觀測"
GA_ID = "G-G3GH12TQSZ"
DESCRIPTION = ("PTT MacShop交易觀測如何整理二手 iPhone 行情：資料來源、回訪頻率、行情中位數、"
               "售出與售出天數的判斷方式，以及日本買取價的來源。")

SECTIONS = [
    ("source", "資料從哪裡來", [
        "<p>PTT MacShop 版標題含「[販售]」且內容是 iPhone 的文章，是本站的主要資料。"
        "每篇文章依版規範本的欄位（型號、規格、保固、售價）整理成機型、容量、成色與標價。</p>",
        "<p>日本的數字另有來源：mobile-mix、イオシス、アメモバ、モバステ的買取價，以及イオシス的販賣價，"
        "整理在 <a href=\"../kaitori/cht/\">日本買取價</a> 頁。官方定價取自 Apple 台灣官網，列在 <a href=\"../prices/\">歷代官方價格</a>。</p>",
    ]),
    ("update", "多久更新一次", [
        "<p>台灣資料每 6 小時抓取新文章，並重新檢查已追蹤的文章，網站隨之重建。"
        "文章發出 45 天內每 6 小時回訪一次，之後到第 90 天約每天回訪一次。</p>",
        "<p>mobile-mix 與アメモバ由 GitHub Actions 每天抓取三次；モバステ與イオシス由站長的電腦每天抓取兩次。頁面上每家店標示最後更新時間。</p>",
    ]),
    ("price", "行情中位數怎麼算", [
        "<p>每天結束時，把在架的單支 iPhone 文章依機型、容量、全新未拆或二手分組，取標價的中位數。"
        "一組至少要有 3 篇在架文章才出數字；沒有數字的日子，走勢圖用虛線連接前後兩天。</p>",
        "<p>選中位數而不是平均，是因為單篇的極端標價不會拉動整組的數字。</p>",
    ]),
    ("sold", "售出與售出天數", [
        "<p>本站查看標題、本文的型號與售價等欄位，也看原發文者是否在推文開頭宣告售出。"
        "只賣掉其中一支、寫著「售出不退」或其他網友說已售出，都不算整篇售出。"
        "賣家後來又推文說重新販售，或在宣告後超過 10 分鐘才編輯本文，就不採用那則售出推文。</p>",
        "<p>售出天數從發文算起。兩次檢查相隔不超過 3 天，期間發現售出，記為「觀測」。"
        "第一次看到就已售出、回訪間隔太長或事後才認出舊標記，則依售出推文或本文最後編輯時間「推估」。"
        "兩者都有可靠時間時取較早的一筆，無法推估就不計天數。"
        "已售文章的價格採偵測到售出時的最後標價。</p>",
        "<p>發文滿 90 天仍未售出的文章標為「逾期未售」：仍計入刊登數與刊登價，但不算在架，也不算售出。"
        "售出率是已售文章占該組全部刊登的比例。</p>",
    ]),
    ("clean", "哪些資料不列入", [
        "<p>配件、整盒周邊及只賣其他商品的文章不列入 iPhone 統計。"
        "一篇文章賣多支 iPhone 時，拆開後各支只計入刊登數與刊登價，不計售出。</p>",
        "<p>同組至少 5 筆時，標價低於中位數一半或高於兩倍的文章，視為標錯或抓錯，不顯示在網站與週報，"
        "紀錄另外保存。</p>",
    ]),
    ("color", "顏色與官方價格", [
        "<p>顏色表的相對值，是每篇標價與同機型、同容量、同為全新或二手的中位數相比，再依顏色取中位數；"
        "每色至少 3 篇可比較的文章才顯示。官方價格由人工對照 Apple 台灣官網更新，已下架機型保留下架前最後一次的官方價。</p>",
    ]),
    ("more", "相關頁面", [
        "<p><a href=\"../market/\">二手 iPhone 行情總覽</a>列出降價、最便宜與賣得最快的排行，"
        "<a href=\"../market/#faq\">常見問題</a>有簡短答案；"
        "<a href=\"../weekly/\">iPhone 二手週報</a>每週整理一次市場變化。</p>",
        "<p>本站由 iPliny 維護，原始資料不公開下載，網站只呈現整理後的統計。</p>",
    ]),
]


def page_html(root="../"):
    url = S.SITE_URL + "about/"
    ld = json.dumps([
        {"@context": "https://schema.org", "@type": "AboutPage", "name": TITLE, "description": DESCRIPTION,
         "url": url, "inLanguage": "zh-Hant"},
        {"@context": "https://schema.org", "@type": "BreadcrumbList", "itemListElement": [
            {"@type": "ListItem", "position": 1, "name": BRAND, "item": S.SITE_URL},
            {"@type": "ListItem", "position": 2, "name": TITLE, "item": url}]},
    ], ensure_ascii=False).replace("</", "<\\/")
    toc = "".join(f'<li><a href="#{sid}">{E(h)}</a></li>' for sid, h, _ in SECTIONS)
    body = "".join(f'      <section id="{sid}">\n        <h2>{E(h)}</h2>\n        {"".join(ps)}\n      </section>\n'
                   for sid, h, ps in SECTIONS)
    return f"""<!doctype html>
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
  <title>{E(TITLE)}｜{BRAND}</title>
  <meta name="description" content="{E(DESCRIPTION)}">
  <link rel="canonical" href="{E(url)}">
{social_meta(TITLE, DESCRIPTION, url, S.SITE_URL)}
  <link rel="stylesheet" href="{root}style.css">
  <script type="application/ld+json">{ld}</script>
</head>
<body class="column">
  <header class="top">
    <div class="wrap">
      <nav class="crumbs" aria-label="breadcrumb"><a href="{root}">{BRAND}</a> › <span>{E(TITLE)}</span></nav>
    </div>
  </header>
  <main class="wrap">
    <article class="card col-article">
      <h1>{E(TITLE)}</h1>
      <p>{BRAND}每天整理 PTT MacShop 版的二手 iPhone 販售文，提供各機型與容量的行情、售出天數和日本買取價。以下說明數字怎麼來。</p>
      <nav class="toc" aria-label="目次">
        <p class="toc-title">目次</p>
        <ol>{toc}</ol>
      </nav>
{body}    </article>
  </main>
  <footer class="wrap foot">
    <p>資料來源：PTT MacShop 版標題含「[販售]」與 iPhone 的文章，由 <a href="{root}">{BRAND}</a> 每 6 小時回訪整理。</p>
    <p class="by-crawlsnek">由 <a href="https://crawlsnek.com/">CrawlSnek</a> 提供</p>
  </footer>
</body>
</html>
"""


def render_about(out_dir):
    os.makedirs(os.path.join(out_dir, "about"), exist_ok=True)
    with open(os.path.join(out_dir, "about", "index.html"), "w", encoding="utf-8") as f:
        f.write(page_html())
    return S.SITE_URL + "about/"
