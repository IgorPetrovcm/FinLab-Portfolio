import os
import unittest
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from finlab.importing import BUY, REFUND, Decision, Preview
from finlab.statement import Row
from finlab.storage import Changed, Ledger, find_matches, prepare


class StorageTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.enterContext(
            patch.dict(os.environ, FINLAB_DB_PATH=str(Path(temp) / "test.sqlite3"))
        )
        self.db = Ledger()
        self.buy = Row(
            1,
            1,
            2,
            "31.12.2025",
            "10:10",
            "Кафе",
            "300,00",
            "800,00",
            "01.01.2026",
            "000001",
            "Кофе",
        )
        self.refund = replace(
            self.buy, date="01.01.2026", amount="+100,00", balance="900,00"
        )

    def save(self, rows, digest="test", account="Основной"):
        matches = find_matches(self.db.rows(account), prepare(rows, True))
        return self.db.save(
            account, digest, Preview(rows, 1, []), True, matches, set(matches.identical)
        )

    def test_duplicates(self):
        self.assertEqual(self.save([self.buy, self.buy]), 2)
        self.db.edit("Основной", 1, 0, Decision(BUY, "Кафе", "Проверено"))
        self.assertIsNone(self.save([self.buy, self.buy]))
        self.assertEqual(self.save([self.buy, self.refund], "other"), 1)
        self.assertEqual(self.save([self.buy, self.buy, self.buy], "another"), 1)
        self.assertEqual(self.save([self.buy], account="Другой"), 1)
        self.assertEqual(len(self.db.rows("Основной")), 4)
        self.assertEqual(Ledger().rows("Основной", "2025-12")[0]["note"], "Проверено")
        with self.assertRaises(Changed):
            self.db.edit("Основной", 1, 0, Decision(BUY, "Кафе", "Старая правка"))

    def test_partial_match(self):
        self.save([self.buy])
        rows = [replace(self.buy, code="000002")]
        match = find_matches(self.db.rows("Основной"), prepare(rows, True))
        self.assertEqual(match.possible, {1: [1]})
        self.assertEqual(match.identical, {})
        self.assertEqual(self.save(rows, "b"), 1)

    def test_rollback(self):
        with self.assertRaises(OverflowError):
            self.save([self.buy, replace(self.buy, amount="99999999999999999999,00")])
        self.assertFalse(self.db.accounts())
        self.assertFalse(self.db.rows("Основной"))

    def test_import_from_stale_preview(self):
        preview = Preview([self.buy], 1, [])
        before = find_matches([], prepare(preview.rows, True))
        self.save(preview.rows)
        with self.assertRaises(Changed):
            self.db.save("Основной", "another-file", preview, True, before, set())
        self.assertEqual(len(self.db.history("Основной")), 1)

    def test_months(self):
        self.save([self.buy, self.refund, replace(self.buy, date="02.12.2026")])
        self.db.edit("Основной", 1, 0, Decision(BUY, "Кафе"))
        self.db.edit("Основной", 2, 0, Decision(REFUND, "Кафе"))
        self.assertEqual(
            [
                (r["month"], r["expenses"], r["pending"])
                for r in self.db.months("Основной")
            ],
            [("2026-12", 0, 1), ("2026-01", -10000, 0), ("2025-12", 30000, 0)],
        )
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        app.radio(key="pdf_compare").set_value("Расходы по разбору").run()
        app.button(key="pdf_open_2026-01").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[2].value, "−100 ₽")
        self.assertEqual(app.selectbox(key="pdf_selected").value, 2)
        app.button(key="pdf_open_2025-12").click().run()
        self.assertEqual(app.metric[2].value, "300 ₽")
        self.assertEqual(app.selectbox(key="pdf_selected").value, 1)
