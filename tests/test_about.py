"""關於・資料方法頁的離線測試。"""
import re
import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import about as AB  # noqa: E402
import build_site as S  # noqa: E402

BANNED = ["僅供參考", "樣本太少", "不是成交價", "請以官網為準"]


class AboutTest(unittest.TestCase):
    def test_page_has_ga_canonical_and_no_disclaimers(self):
        html = AB.page_html()
        self.assertIn("G-G3GH12TQSZ", html.split("</head>")[0])
        self.assertIn(f'<link rel="canonical" href="{S.SITE_URL}about/">', html)
        for word in BANNED:
            self.assertNotIn(word, html)
        self.assertNotIn("林柏聿", html)

    def test_sitemap_lists_about(self):
        xml = S.sitemap_xml({"model_totals": []}, lastmods={})
        self.assertIn(S.SITE_URL + "about/", xml)


if __name__ == "__main__":
    unittest.main()
