"""IndexNow 通知的離線測試；網路以替身取代。"""
import io
import json
import sys
import tempfile
import unittest
import urllib.error
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "site"))
import indexnow as I

BASE = "https://macshop.crawlsnek.com/"


class Response(io.BytesIO):
    status = 202


def make_site(root, pages):
    for name, html in pages.items():
        path = Path(root) / name
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
    urls = [BASE, BASE + "market/", BASE + "models/iphone-17"]
    Path(root, "sitemap.xml").write_text(
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
        + "".join(f"<url><loc>{u}</loc></url>" for u in urls) + "</urlset>", encoding="utf-8")
    return urls


PAGES = {"index.html": "<p>最後回訪 2026-12-23 21:38:03</p><p>$100</p>", "market/index.html": "<p>行情</p>",
         "models/iphone-17.html": "<p>$23,500</p>"}


class IndexNowTests(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root = Path(tmp.name) / "site"
        self.root.mkdir()
        self.out = Path(tmp.name) / "urls.txt"
        self.urls = make_site(self.root, PAGES)

    def test_hash_ignores_check_time_and_scripts_but_not_prices(self):
        a = I.content_hash("<p>最後回訪 2026-12-23 21:38:03</p><script>1</script><p>$100</p>")
        self.assertEqual(a, I.content_hash("<p>最後回訪 2026-12-24 03:10:00</p><script>2</script><p>$100</p>"))
        self.assertNotEqual(a, I.content_hash("<p>最後回訪 2026-12-23 21:38:03</p><p>$90</p>"))
        self.assertNotEqual(I.content_hash('<meta name="description" content="a">'),
                            I.content_hash('<meta name="description" content="b">'))

    def test_first_run_sends_every_page_and_writes_key_file(self):
        def missing(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 404, "", {}, None)
        self.assertEqual(I.prepare(self.root, self.out, missing), self.urls)
        self.assertEqual((self.root / f"{I.KEY}.txt").read_text(), I.KEY)

    def test_only_changed_and_removed_pages_are_sent(self):
        live = I.site_state(self.root)
        live[self.urls[2]] = "old"
        live[BASE + "gone/"] = "x"
        sent = I.prepare(self.root, self.out, lambda r, timeout: Response(json.dumps(live).encode()))
        self.assertEqual(sent, [self.urls[2], BASE + "gone/"])

    def test_unreadable_live_state_sends_nothing(self):
        def blocked(request, timeout):
            raise urllib.error.HTTPError(request.full_url, 403, "", {}, None)
        self.assertEqual(I.prepare(self.root, self.out, blocked), [])
        self.assertTrue((self.root / I.STATE_FILE).exists())

    def test_submit_payload(self):
        self.out.write_text("\n".join(self.urls[:2]))
        seen = []

        def opener(request, timeout):
            seen.append(json.loads(request.data))
            return Response()
        self.assertEqual(I.submit(self.out, opener), 202)
        self.assertEqual(seen[0]["host"], "macshop.crawlsnek.com")
        self.assertEqual(seen[0]["keyLocation"], BASE + I.KEY + ".txt")
        self.assertEqual(seen[0]["urlList"], self.urls[:2])
        self.out.write_text("")
        self.assertIsNone(I.submit(self.out, opener))
        self.assertEqual(len(seen), 1)


if __name__ == "__main__":
    unittest.main()
