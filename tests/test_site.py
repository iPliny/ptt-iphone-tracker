"""網站建置腳本的離線測試。執行：python -m unittest"""
import csv
import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from html.parser import HTMLParser
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0, os.path.join(os.path.dirname(__file__), "..", "site"))
import build_site as S  # noqa: E402


class HeadLinks(HTMLParser):
    def __init__(self, html):
        super().__init__()
        self.links = []
        self.feed(html)

    def handle_starttag(self, tag, attrs):
        if tag == "link":
            self.links.append(dict(attrs))

LISTING_HEADER = ["source_url", "post_time", "title", "status", "sold_detected_at", "days_to_sell",
                  "model", "storage", "全新未拆封機", "battery_health", "price", "first_price",
                  "warranty", "notes", "model_raw", "first_seen", "last_checked", "body_hash", "days_to_sell_basis"]


def write_csv(path, header, rows):
    with open(path, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.DictWriter(f, fieldnames=header)
        w.writeheader()
        w.writerows(rows)


def listing(url, post, status="在售", price="10000", sold_at="", days="", model="iPhone 15", storage="128GB"):
    return {"source_url": url, "post_time": post, "status": status, "sold_detected_at": sold_at,
            "days_to_sell": days, "model": model, "storage": storage, "全新未拆封機": "否",
            "price": price, "first_price": price, "last_checked": "2026-09-03 12:00:00"}


class BuildSiteTest(unittest.TestCase):
    def test_clean_listing_private_messages(self):
        for raw, expected in (("2", 2), ("0", 0), ("", None), (None, None)):
            with self.subTest(raw=raw):
                actual = S.clean_listing({"private_msg_count": raw})["pm_count"]
                self.assertEqual(actual, expected)
                if expected is not None:
                    self.assertIsInstance(actual, int)
        self.assertIsNone(S.clean_listing({})["pm_count"])

    def test_build_private_messages_from_csv(self):
        row = listing("pm", "2026-09-03 08:00:00")
        row["private_msg_count"] = "2"
        write_csv(os.path.join(self.dir, "listings.csv"), LISTING_HEADER + ["private_msg_count"], [row])
        out = os.path.join(self.dir, "pm-site")
        S.build(out, self.dir)
        with open(os.path.join(out, "data.json"), encoding="utf-8") as f:
            self.assertEqual(json.load(f)["listings"][0]["pm_count"], 2)

    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.dir = self.tmp.name
        write_csv(os.path.join(self.dir, "listings.csv"), LISTING_HEADER, [
            listing("u1", "2026-09-01 10:00:00", status="已售出", price="20000",
                    sold_at="2026-09-02 09:00:00", days="0.9"),
            listing("u2", "2026-09-01 11:00:00", status="已刪除"),
            listing("u3", "2026-09-03 08:00:00", price="12000"),
            listing("u4", "2026-09-03 09:00:00", status="略過", model=""),
        ])
        write_csv(os.path.join(self.dir, "events.csv"), S_EVENT_HEADER, [
            {"time": "2026-09-02 09:00:00", "source_url": "u1", "event": "狀態變更", "detail": "在售 → 已售出"},
            {"time": "2026-09-03 07:00:00", "source_url": "u2", "event": "狀態變更", "detail": "在售 → 已刪除"},
            {"time": "2026-09-03 08:30:00", "source_url": "u3", "event": "價格變動", "detail": "13000 → 12000"},
        ])

    def tearDown(self):
        self.tmp.cleanup()

    def test_daily_series(self):
        data = S.build_data(self.dir, now=datetime(2026, 9, 3, 12))
        days = {d["date"]: d for d in data["days"]}
        self.assertEqual(sorted(days), ["2026-09-01", "2026-09-02", "2026-09-03"])  # 中間沒動靜的日子也要補
        self.assertEqual((days["2026-09-01"]["new"], days["2026-09-01"]["on_shelf"]), (2, 2))
        self.assertEqual((days["2026-09-02"]["sold"], days["2026-09-02"]["on_shelf"]), (1, 1))
        d3 = days["2026-09-03"]
        self.assertEqual((d3["new"], d3["deleted"], d3["price_changes"], d3["on_shelf"]), (1, 1, 1, 1))

    def test_skipped_rows_excluded(self):
        data = S.build_data(self.dir)
        self.assertEqual(data["counts"]["total"], 3)
        self.assertNotIn("u4", [r["url"] for r in data["listings"]])
        self.assertEqual(data["counts"]["已售出"], 1)

    def test_events_keep_entire_daily_window_without_count_limit(self):
        path = os.path.join(self.dir, "events.csv")
        # 最新一天的 1,200 筆事件不能擠掉更早、仍在每日統計範圍內的刪文。
        events = S.read_csv(path) + [
            {"time": "2026-09-03 09:00:00", "source_url": "u3", "event": "價格變動",
             "detail": "13000 → 12000"} for _ in range(1200)]
        events += [{"time": "2026-09-01 09:00:00", "source_url": "u2", "event": "狀態變更",
                    "detail": "在售 → 已刪除"}]
        write_csv(path, S_EVENT_HEADER, events)
        data = S.build_data(self.dir)
        self.assertEqual(len(data["events"]), 1204)
        self.assertEqual(data["events"][-1]["time"], "2026-09-01 09:00:00")

    def test_public_events_match_daily_dates_and_only_include_used_types(self):
        path = os.path.join(self.dir, "events.csv")
        events = S.read_csv(path) + [
            {"time": "2026-09-03 09:00:00", "source_url": "u3", "event": "新刊登", "detail": "iPhone 15"},
            {"time": "2026-09-03 10:00:00", "source_url": "u3", "event": "型號變更",
             "detail": "iPhone 14 → iPhone 15"},
            {"time": "2026-01-01 00:00:00", "source_url": "u3", "event": "價格變動", "detail": "13000 → 12000"},
            {"time": "2026-09-03 11:00:00", "source_url": "u3", "event": "價格變動", "detail": "13000 → 1000"}]
        write_csv(path, S_EVENT_HEADER, events)
        with patch.object(S, "price_trends", wraps=S.price_trends) as trends:
            data = S.build_data(self.dir)
        self.assertEqual(len(data["events"]), 3)
        self.assertEqual({e["event"] for e in data["events"]}, {"價格變動", "狀態變更"})
        self.assertTrue(all(data["days"][0]["date"] <= e["time"][:10] <= data["days"][-1]["date"]
                            for e in data["events"]))
        # 型號變更與日期範圍外的改價仍提供給行情計算；異常改價則繼續排除。
        internal = trends.call_args.args[1]
        self.assertTrue(any(e["event"] == "型號變更" for e in internal))
        self.assertTrue(any(e["time"] == "2026-01-01 00:00:00" for e in internal))
        self.assertFalse(any(e["detail"] == "13000 → 1000" for e in internal))

    def test_skipped_rows_events_excluded(self):
        # 改成「略過」的配件文，原本的新刊登／改價事件不再出現在網站
        path = os.path.join(self.dir, "events.csv")
        rows = S.read_csv(path) + [
            {"time": "2026-09-03 09:00:00", "source_url": "u4", "event": "新刊登", "detail": "iPhone 17 Pro Max 未知 $1200"},
            {"time": "2026-09-03 10:00:00", "source_url": "u4", "event": "價格變動", "detail": "1200 → 1000"}]
        write_csv(path, S_EVENT_HEADER, rows)
        data = S.build_data(self.dir)
        self.assertNotIn("u4", [e["url"] for e in data["events"]])
        self.assertEqual({d["date"]: d["price_changes"] for d in data["days"]}["2026-09-03"], 1)

    def test_model_stats(self):
        (m,) = S.build_data(self.dir)["models"]
        self.assertEqual((m["listed"], m["active"], m["sold"]), (3, 1, 1))
        self.assertEqual((m["median_price"], m["median_sold_price"], m["median_days"]), (12000, 20000, 0.9))

    def test_multi_items_only_in_price_stats(self):
        write_csv(os.path.join(self.dir, "multi_items.csv"),
                  ["source_url", "item_no", "post_time", "title", "model", "storage", "全新未拆封機", "price"],
                  [{"source_url": "u9", "item_no": 1, "post_time": "2026-09-03 10:00:00", "title": "x",
                    "model": "iPhone 15", "storage": "128GB", "全新未拆封機": "否", "price": "14000"},
                   {"source_url": "u9", "item_no": 2, "post_time": "2026-09-03 10:00:00", "title": "x",
                    "model": "iPhone 16", "storage": "128GB", "全新未拆封機": "否", "price": "18000"}])
        data = S.build_data(self.dir)
        m = next(m for m in data["models"] if m["model"] == "iPhone 15")
        self.assertEqual((m["listed"], m["multi"], m["active"], m["sold"]), (4, 1, 1, 1))
        self.assertEqual(m["median_price"], 13000)
        self.assertIn("iPhone 16", [t["model"] for t in data["model_totals"]])
        self.assertNotIn("u9", [r["url"] for r in data["listings"]])
        self.assertEqual(data["counts"]["total"], 3)
        self.assertEqual(sum(d["new"] for d in data["days"]), 3)

    def test_model_totals_merge_storages(self):
        """機型頁的「全部容量」要把同機型不同容量合在一起，不同機型分開。"""
        path = os.path.join(self.dir, "listings.csv")
        with open(path, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LISTING_HEADER)
            w.writerow(listing("u6", "2026-09-03 10:00:00", price="30000", storage="256GB"))
            w.writerow(listing("u7", "2026-09-03 11:00:00", price="50000", model="iPhone 15 Pro"))
        data = S.build_data(self.dir)
        self.assertEqual(len(data["models"]), 3)
        totals = {m["model"]: m for m in data["model_totals"]}
        self.assertEqual(sorted(totals), ["iPhone 15", "iPhone 15 Pro"])
        t = totals["iPhone 15"]
        self.assertEqual((t["listed"], t["active"], t["sold"]), (4, 2, 1))
        self.assertEqual((t["median_price"], t["min_price"], t["max_price"]), (16000, 10000, 30000))
        self.assertNotIn("storage", t)

    def test_missing_events_file(self):
        os.remove(os.path.join(self.dir, "events.csv"))
        data = S.build_data(self.dir)
        self.assertEqual(data["events"], [])
        self.assertEqual(sum(d["deleted"] for d in data["days"]), 0)  # 沒有事件就不知道刪文日

    def test_split_json_home_and_model(self):
        out = os.path.join(self.dir, "split")
        data = S.build(out, self.dir)
        with open(os.path.join(out, "data.json"), encoding="utf-8") as f:
            home = json.load(f)
        self.assertNotIn("trends", home)
        self.assertNotIn("first_price", home["listings"][0])
        self.assertEqual(len(home["listings"]), len(data["listings"]))
        with open(os.path.join(out, "models", "iphone-15.json"), encoding="utf-8") as f:
            page = json.load(f)
        self.assertEqual({r["model"] for r in page["listings"]}, {"iPhone 15"})
        self.assertEqual([m["model"] for m in page["model_totals"]], ["iPhone 15"])

    def test_public_listing_omits_only_empty_values(self):
        r = S.public_listing({"url": "u", "model": "", "storage": "", "price": None, "brand_new": False,
                              "days_to_sell": 0, "pm_count": 0, "notes": "", "first_price": 1})
        self.assertEqual(r["days_to_sell"], 0)
        self.assertEqual(r["pm_count"], 0)
        self.assertEqual(r["storage"], "")
        self.assertIs(r["brand_new"], False)
        for k in ("price", "notes", "first_price"):
            self.assertNotIn(k, r)

    def test_build_writes_site(self):
        out = os.path.join(self.dir, "out")
        S.build(out, self.dir)
        for name in S.STATIC_FILES + ["data.json", "sitemap.xml", "robots.txt", "404.html"]:
            self.assertTrue(os.path.exists(os.path.join(out, name)), name)
        with open(os.path.join(out, "data.json"), encoding="utf-8") as f:
            self.assertIn("days", json.load(f))

    def test_site_url_drives_robots_and_html_metadata(self):
        # 換一個正式網址重建，驗證各頁真的共用 SITE_URL，而非剛好寫死相同字串。
        for base in (S.SITE_URL, "https://preview.example.test/"):
            with self.subTest(base=base), patch.object(S, "SITE_URL", base):
                out = Path(self.dir) / "seo-site"
                S.build(out, self.dir)
                self.assertEqual((out / "robots.txt").read_text(),
                                 f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n")
                for name, suffix in (("index.html", ""), ("prices/index.html", "prices/"),
                                     ("kaitori/cht/index.html", "kaitori/cht/"), ("kaitori/index.html", "kaitori/")):
                    html = (out / name).read_text()
                    links = HeadLinks(html).links
                    self.assertEqual([l["href"] for l in links if l.get("rel") == "canonical"],
                                     [base + suffix], name)
                    for link in links:
                        if "hreflang" in link:
                            self.assertTrue(link["href"].startswith(base), (name, link))
                model = (out / "model.html").read_text()
                self.assertIn(f'<meta name="site-url" content="{base}">', model)
                self.assertFalse(any(l.get("rel") == "canonical" for l in HeadLinks(model).links))
                for path in out.rglob("*.html"):
                    self.assertNotIn("{{SITE_URL}}", path.read_text(), path)
                    self.assertNotIn("ipliny.github.io", path.read_text().lower(), path)
                from xml.etree import ElementTree
                root = ElementTree.parse(out / "sitemap.xml")
                locs = root.findall("{*}url/{*}loc")
                self.assertTrue(locs)
                self.assertTrue(all(loc.text.startswith(base) for loc in locs))

    def test_static_sources_have_no_old_host_or_hardcoded_site_url(self):
        for path in Path(S.SITE_DIR).rglob("*"):
            if path.suffix in (".html", ".js"):
                text = path.read_text()
                self.assertNotIn("ipliny.github.io", text.lower(), path)
                self.assertNotIn(S.SITE_URL, text, path)

    def test_sitemap_lists_home_and_model_pages(self):
        from datetime import date
        from xml.etree import ElementTree
        data = {"model_totals": [{"model": "iPhone 15 Pro", "listed": 10}, {"model": "iPhone 16e", "listed": 10}, {"model": "iPhone 5", "listed": 9}]}
        root = ElementTree.fromstring(S.sitemap_xml(data, today=date(2026, 10, 4)))
        ns = {"s": "http://www.sitemaps.org/schemas/sitemap/0.9"}
        locs = [e.text for e in root.findall("s:url/s:loc", ns)]
        self.assertEqual(locs, [S.SITE_URL, S.SITE_URL + "market/", S.SITE_URL + "about/", S.SITE_URL + "prices/", S.SITE_URL + "kaitori/", S.SITE_URL + "models/iphone-15-pro",
                                S.SITE_URL + "models/iphone-16e"])
        self.assertFalse(any("?" in url for url in locs if url.startswith(S.SITE_URL + "models/")))
        self.assertEqual(root.findall("s:url/s:lastmod", ns), [])  # 沒有內容日期，不回填建置日。

    def test_estimated_sold_date(self):
        """推估的售出天數要把售出算回發文日＋天數那天，而不是偵測到的那天。"""
        path = os.path.join(self.dir, "listings.csv")
        row = listing("u5", "2026-09-01 12:00:00", status="已售出", sold_at="2026-09-03 10:00:00", days="0.5")
        row["days_to_sell_basis"] = "推估"
        with open(path, "a", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=LISTING_HEADER).writerow(row)
        data = S.build_data(self.dir)
        days = {d["date"]: d for d in data["days"]}
        self.assertEqual((days["2026-09-02"]["sold"], days["2026-09-03"]["sold"]), (2, 0))
        (m,) = data["models"]
        self.assertEqual((m["days_estimated"], m["days_samples"]), (1, 2))
        u5 = next(r for r in data["listings"] if r["url"] == "u5")
        self.assertEqual((u5["sold_at"], u5["days_basis"]), ("2026-09-02 00:00:00", "推估"))

    def test_price_outliers_hidden(self):
        """和同組中位數差太多的價格（如把 2028/1/22 抓成 $2028）不公開，也不列入統計。"""
        rows = [{"url": f"u{i}", "model": "iPhone 17 Pro", "storage": "256GB", "brand_new": False, "price": p}
                for i, p in enumerate([29000, 29500, 30000, 28500, 31000, 2028, 70000])]
        rows.append({"url": "x", "model": "iPhone 8", "storage": "64GB", "brand_new": False, "price": 2000})  # 樣本太少不判斷
        S.drop_price_outliers(rows)
        self.assertEqual([r["price"] for r in rows], [29000, 29500, 30000, 28500, 31000, None, None, 2000])

    def test_implausible_price_change_hidden(self):
        bad = {"event": "價格變動", "detail": "25000 → 10000"}
        self.assertTrue(S.implausible_price_change(bad))
        self.assertFalse(S.implausible_price_change({"event": "價格變動", "detail": "25000 → 20000"}))
        self.assertFalse(S.implausible_price_change({"event": "狀態變更", "detail": "在售 → 已售出"}))
        with open(os.path.join(self.dir, "events.csv"), "a", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=S_EVENT_HEADER).writerow(
                {"time": "2026-09-03 09:00:00", "source_url": "u3", **bad})
        data = S.build_data(self.dir)
        self.assertEqual([e["detail"] for e in data["events"] if e["event"] == "價格變動"], ["13000 → 12000"])

    def test_outlier_report(self):
        """異常價格不公開，但寫進 data/price_outliers.csv 留紀錄，網站輸出不含這個檔。"""
        path = os.path.join(self.dir, "listings.csv")
        with open(path, "a", encoding="utf-8", newline="") as f:
            w = csv.DictWriter(f, fieldnames=LISTING_HEADER)
            for i, p in enumerate(["10000", "10500", "11000", "9500", "2028"]):
                w.writerow(listing(f"o{i}", "2026-09-03 10:00:00", price=p))
        with open(os.path.join(self.dir, "events.csv"), "a", encoding="utf-8", newline="") as f:
            csv.DictWriter(f, fieldnames=S_EVENT_HEADER).writerow(
                {"time": "2026-09-03 09:00:00", "source_url": "u3", "event": "價格變動", "detail": "25000 → 10000"})
        self.assertEqual(S.write_outlier_report(self.dir), 2)
        rows = S.read_csv(os.path.join(self.dir, S.OUTLIER_REPORT))
        self.assertEqual([(r["kind"], r["source_url"], r["price"], r["detail"]) for r in rows],
                         [("刊登價", "o4", "2028", ""), ("改價", "u3", "", "25000 → 10000")])
        out = os.path.join(self.dir, "out")
        S.build(out, self.dir)
        self.assertFalse(os.path.exists(os.path.join(out, "data", S.OUTLIER_REPORT)))

    def test_apple_prices(self):
        """機型頁的原廠資訊：在售給連結與現行價，停售給最終官方價，沒追蹤到的機型與空白價格不帶。"""
        path = os.path.join(self.dir, "apple.json")
        with open(path, "w", encoding="utf-8") as f:
            json.dump({"checked_at": "2026-10-05", "on_sale": {
                "iPhone 17": {"url": "https://www.apple.com/tw/shop/buy-iphone/iphone-17", "prices": {"256GB": 32900}},
                "iPhone 19": {"url": "https://www.apple.com/tw/shop/buy-iphone/iphone-19", "prices": {"256GB": 1}}},
                "discontinued": {
                "iPhone 15": {"discontinued": "2025-09", "prices": {"128GB": 22900, "256GB": None},
                              "sources": ["https://example.com/a"]},
                "iPhone 13": {"discontinued": "2025-02", "prices": {"128GB": None}}}}, f)
        got = S.apple_prices(["iPhone 17", "iPhone 15", "iPhone 13", "iPhone 12"], path)
        self.assertEqual(sorted(got), ["iPhone 15", "iPhone 17"])
        self.assertEqual(got["iPhone 17"], {"buy_url": "https://www.apple.com/tw/shop/buy-iphone/iphone-17",
                                            "prices": {"256GB": 32900}, "checked_at": "2026-10-05"})
        self.assertEqual(got["iPhone 15"], {"prices": {"128GB": 22900}, "discontinued": "2025-09",
                                            "sources": ["https://example.com/a"]})

    def test_apple_prices_file(self):
        """repo 內的價格檔：在售連結都在 Apple 台灣商店，價格是正整數或 null，來源是 https。"""
        with open(S.APPLE_PRICES, encoding="utf-8") as f:
            src = json.load(f)
        self.assertRegex(src["checked_at"], r"^\d{4}-\d{2}-\d{2}$")
        self.assertFalse(set(src["on_sale"]) & set(src["discontinued"]))
        for model, info in list(src["on_sale"].items()) + list(src["discontinued"].items()):
            if "url" in info:
                self.assertTrue(info["url"].startswith("https://www.apple.com/tw/shop/buy-iphone/"), model)
            for u in info.get("sources", []):
                self.assertTrue(u.startswith("https://"), model)
            for cap, price in info["prices"].items():
                self.assertRegex(cap, r"^\d+(GB|TB)$")
                if price is not None:
                    self.assertIs(type(price), int)
                    self.assertGreater(price, 5000)

    def test_fixture_data_builds(self):
        """不依賴私人資料，使用 setUp 建立的合成資料。"""
        data = S.build_data(self.dir)
        self.assertGreater(data["counts"]["total"], 0)


class PriceTrendsTest(unittest.TestCase):
    def row(self, url, post, price, status="在售", sold_at="", brand_new=False, storage="256GB"):
        return {"url": url, "post_time": post, "price": price, "status": status, "sold_at": sold_at,
                "model": "iPhone 17 Pro", "storage": storage, "brand_new": brand_new,
                "last_checked": "2026-10-05 12:00:00"}

    def test_on_shelf_median_with_price_history(self):
        listings = [
            self.row("a", "2026-10-01 10:00:00", 30000),
            self.row("b", "2026-10-01 11:00:00", 32000),
            # 10/03 從 36000 降到 34000
            self.row("c", "2026-10-01 12:00:00", 34000),
            # 10/03 售出：10/03 起不在架
            self.row("d", "2026-10-02 09:00:00", 20000, status="已售出", sold_at="2026-10-03 08:00:00"),
            # 10/04 刪文
            self.row("e", "2026-10-02 09:00:00", 40000, status="已刪除"),
            # 不知道刪文日的已刪除文章不列入
            self.row("f", "2026-10-02 09:00:00", 99000, status="已刪除"),
            # 全新另外一組，只有兩篇，不夠算行情
            self.row("n1", "2026-10-01 09:00:00", 40000, brand_new=True),
            self.row("n2", "2026-10-01 09:00:00", 41000, brand_new=True),
        ]
        events = [
            {"time": "2026-10-03 15:00:00", "source_url": "c", "event": "價格變動", "detail": "36000 → 34000"},
            {"time": "2026-10-04 07:00:00", "source_url": "e", "event": "狀態變更", "detail": "在售 → 已刪除"},
        ]
        t = S.price_trends(listings, events, start="2026-10-02")
        self.assertEqual(t["start"], "2026-10-02")  # 開始日之前不算
        (used,) = t["series"]
        self.assertFalse(used["brand_new"])
        # 10/02：30000 32000 36000 20000 40000；10/03：30000 32000 34000 40000；10/04 起：30000 32000 34000
        self.assertEqual(used["values"], [32000, 33000, 32000, 32000])

    def test_reconstructed_outlier_price_dropped(self):
        listings = [self.row(u, "2026-10-01 10:00:00", 30000) for u in "abcd"] + [self.row("x", "2026-10-01 10:00:00", 31000)]
        events = [{"time": "2026-10-03 15:00:00", "source_url": "x", "event": "價格變動", "detail": "70000 → 31000"}]
        (s,) = S.price_trends(listings, events, start="2026-10-02")["series"]
        self.assertEqual(s["values"][0], 30000)  # 10/02 的 70000 不列入

    def test_too_few_on_shelf_left_blank(self):
        listings = [self.row("a", "2026-10-04 10:00:00", 30000), self.row("b", "2026-10-04 10:00:00", 31000),
                    self.row("c", "2026-10-05 10:00:00", 32000)]
        (s,) = S.price_trends(listings, [], start="2026-10-01")["series"]
        self.assertEqual(s["values"], [None, None, None, None, 31000])

    def test_model_change_starts_on_switch_day(self):
        # 沿用舊文改賣另一支：換機前的價格是另一支手機的，行情從換機那天起才算
        listings = [self.row(u, "2026-10-01 10:00:00", 30000) for u in "abc"] + [self.row("x", "2026-10-01 10:00:00", 30000)]
        events = [{"time": "2026-10-04 09:00:00", "source_url": "x", "event": "型號變更",
                   "detail": "iPhone 16 128GB $9000 → iPhone 17 Pro 256GB $30000"}]
        listings[0]["price"] = 20000
        (s,) = S.price_trends(listings, events, start="2026-10-02")["series"]
        self.assertEqual(s["values"], [30000, 30000, 30000, 30000])
        listings[1]["price"] = 20000  # 10/02、10/03 只剩 a b c 三篇（x 還沒換機）
        (s,) = S.price_trends(listings, events, start="2026-10-02")["series"]
        self.assertEqual(s["values"], [20000, 20000, 25000, 25000])

    def test_expired_leaves_shelf_after_90_days(self):
        rows = [{"url": "a", "post_time": "2026-07-01 10:00:00", "status": "逾期未售", "sold_at": ""},
                {"url": "b", "post_time": "2026-09-30 10:00:00", "status": "在售", "sold_at": ""}]
        self.assertEqual(S.gone_day(rows[0], {}), "2026-09-29")
        days = {d["date"]: d for d in S.daily_series(rows, [], max_days=200)}
        self.assertEqual((days["2026-09-28"]["on_shelf"], days["2026-09-29"]["on_shelf"]), (1, 0))
        self.assertEqual(sum(d["sold"] + d["deleted"] for d in days.values()), 0)

    def test_build_data_has_trends(self):
        self.assertIn("series", S.build_data()["trends"])


S_EVENT_HEADER = ["time", "source_url", "event", "detail"]

if __name__ == "__main__":
    unittest.main()


class ColorStatsTest(unittest.TestCase):
    def row(self, price, color="黑色", storage="256GB", new=False, status="在售"):
        return {"model": "iPhone 17", "storage": storage, "brand_new": new,
                "color": color, "price": price, "status": status}

    def test_threshold_and_relative(self):
        rows = [self.row(p) for p in (27000, 28500, 30000)] + [self.row(p, "白色") for p in (30000, 31500, 33000)]
        black = next(r for r in S.color_stats(rows) if r["color"] == "黑色" and r["storage"] is None)
        self.assertEqual(black["relative"], -0.05)
        self.assertEqual(black["median_price"], 28500)
        self.assertEqual(black["samples"], 3)
        rows.pop(0)
        black = next(r for r in S.color_stats(rows) if r["color"] == "黑色" and r["storage"] is None)
        self.assertIsNone(black["relative"])
        self.assertIsNone(black["median_price"])
        self.assertEqual(black["listed"], 2)

    def test_capacity_condition_and_unknown_color_baseline(self):
        rows = []
        for storage, new, base in [("256GB", False, 30000), ("512GB", False, 40000), ("512GB", True, 50000)]:
            rows.extend([self.row(base * .9, "黑色", storage, new), self.row(base, "", storage, new), self.row(base * 1.1, "", storage, new)])
        all_caps = next(r for r in S.color_stats(rows) if r["storage"] is None)
        self.assertEqual(all_caps["relative"], -.1)
        self.assertEqual(all_caps["samples"], 3)
        self.assertTrue(all(r["relative"] is None for r in S.color_stats(rows) if r["storage"] is not None))

    def test_small_baseline_no_ratios(self):
        rows = [self.row(30000, storage=s) for s in ("128GB", "256GB", "512GB")]
        row = next(r for r in S.color_stats(rows) if r["storage"] is None)
        self.assertEqual(row["listed"], 3)
        self.assertEqual(row["samples"], 0)
        self.assertIsNone(row["median_price"])

    def test_outliers_excluded_from_build(self):
        with tempfile.TemporaryDirectory() as d:
            rows = [{**listing(str(i), "2026-10-06 12:00:00", model="iPhone 17", price=str(p)), "color": "黑色"}
                    for i, p in enumerate([30000, 30000, 30000, 30000, 30000, 1000])]
            write_csv(os.path.join(d, "listings.csv"), LISTING_HEADER + ["color"], rows)
            result = S.build_data(d)
            self.assertTrue(result["colors"])
            for row in result["colors"]:
                self.assertEqual(row["listed"], 5)
                self.assertEqual(row["samples"], 5)
                self.assertEqual(row["median_price"], 30000)
                self.assertEqual(row["relative"], 0)
            self.assertIsNone(next(r for r in result["listings"] if r["url"] == "5")["price"])

    def test_round_half_up_and_sold_counts(self):
        rows = [self.row(30150, status="已售出") for _ in range(3)] + [self.row(30000, "") for _ in range(4)]
        row = next(r for r in S.color_stats(rows) if r["storage"] is None)
        self.assertEqual(row["relative"], .01)
        self.assertEqual(row["sold"], 3)
        for r in rows[:3]:
            r["price"] = 29850
        row = next(r for r in S.color_stats(rows) if r["storage"] is None)
        self.assertEqual(row["relative"], -.01)

    def test_price_column_counts_used_only(self):
        # 全新機價格高：價格欄只看二手，相對值仍分開全新與二手各自比較
        rows = [self.row(p) for p in (30000, 30000, 30000)] + [self.row(p, new=True) for p in (40000, 40000, 40000)]
        row = next(r for r in S.color_stats(rows) if r["storage"] is None)
        self.assertEqual((row["median_price"], row["used"], row["relative"]), (30000, 3, 0.0))
        only_new = [self.row(p, new=True) for p in (40000, 40000, 40000)] + [self.row(30000)]
        row = next(r for r in S.color_stats(only_new) if r["storage"] is None)
        self.assertIsNone(row["median_price"])
        self.assertEqual(row["relative"], 0.0)

    def test_missing_color_compatibility(self):
        self.assertEqual(S.clean_listing({})["color"], "")
        self.assertEqual(S.color_stats([self.row(None), self.row(30000, "")]), [])
