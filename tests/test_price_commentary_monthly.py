import importlib.util
import json
import unittest
from datetime import date
from pathlib import Path
from unittest import mock

PATH = Path(__file__).resolve().parent.parent / "local/price_commentary_monthly.py"
spec = importlib.util.spec_from_file_location("price_commentary_monthly", PATH)
M = importlib.util.module_from_spec(spec)
spec.loader.exec_module(M)


class TargetMonthTest(unittest.TestCase):
    def test_month_end_uses_current_month(self):
        self.assertEqual(M.target_month(date(2026, 11, 30), None), ("2026-11", "2026-11-30"))

    def test_early_month_catches_up_previous_month(self):
        self.assertEqual(M.target_month(date(2026, 12, 2), None), ("2026-11", "2026-11-30"))

    def test_force_caps_as_of_at_today(self):
        self.assertEqual(M.target_month(date(2026, 11, 25), "2026-11"), ("2026-11", "2026-11-25"))
        self.assertEqual(M.target_month(date(2026, 12, 25), "2026-11"), ("2026-11", "2026-11-30"))


class OpenAiBatchTest(unittest.TestCase):
    def test_batches_and_merges(self):
        facts = {"month": "2026-11", "as_of": "2026-11-30", "models": {f"m{i}": {} for i in range(20)}}
        seen = []

        def fake(prompt, payload):
            seen.append(list(payload["models"]))
            return {n: "x" for n in payload["models"]}

        with mock.patch.object(M, "openai_json", fake):
            out = M.write_batches(facts, "p")
        self.assertEqual(len(out), 20)
        self.assertEqual([len(b) for b in seen], [9, 9, 2])

    def test_length_rules_follow_sample_size(self):
        facts = {"models": {"thin": {"listed": 1}, "big": {"listed": 80}}}
        text = "價" * 150
        self.assertFalse(M.too_short_or_long("thin", text, facts))
        self.assertTrue(M.too_short_or_long("big", text, facts))
        self.assertTrue(M.too_short_or_long("thin", text + "多機合刊", facts))

    def test_normalize_adds_spaces_between_cjk_and_latin(self):
        self.assertEqual(M.normalize("iPhone 16 Pro共刊登245筆，中位數21,000元，近30天跌2.3%，其中11月賣15支。"),
                         "iPhone 16 Pro 共刊登 245 筆，中位數 21,000 元，近 30 天跌 2.3%，其中 11 月賣 15 支。")
        self.assertEqual(M.normalize("已有空白 11 月"), "已有空白 11 月")

    def test_disclaimer_pattern(self):
        self.assertTrue(M.DISCLAIMER.search("這個數字僅供參考"))
        self.assertFalse(M.DISCLAIMER.search("售出標價中位數 20,000 元"))


if __name__ == "__main__":
    unittest.main()
