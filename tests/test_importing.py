import os
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from finlab.importing import BUY, REFUND, Decision, breakdown, read_statement
from finlab.statement import totals
from finlab.storage import Ledger
from tests.sample import statement


class ImportTest(unittest.TestCase):
    def setUp(self):
        temp = self.enterContext(TemporaryDirectory())
        self.pdf = Path(temp) / "sample.pdf"
        statement(self.pdf)
        self.enterContext(
            patch.dict(os.environ, FINLAB_DB_PATH=str(Path(temp) / "test.sqlite"))
        )

    def open_pdf(self, content):
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        app.file_uploader[0].set_value(("sample.pdf", content, "application/pdf"))
        app.button[0].click().run()
        self.assertFalse(app.exception)
        return app

    def test_bad_file(self):
        app = self.open_pdf(b"invalid file")
        self.assertTrue(app.error)
        self.assertFalse(Ledger().accounts())

    def test_breakdown(self):
        preview = read_statement(self.pdf.read_bytes())
        self.assertEqual(preview.warnings, [])
        self.assertEqual(totals(preview.rows, True), (890000, 5040000, 7))
        groups, pending = breakdown(
            preview.rows,
            True,
            {
                1: Decision(BUY),
                2: Decision(REFUND, "Продукты"),
                3: Decision(BUY, "Кафе"),
                4: Decision(BUY, "Продукты"),
                5: Decision(BUY, "Кафе"),
            },
        )
        self.assertEqual(pending, 2)
        self.assertEqual(sum(groups.values()), 350000)

    def test_import(self):
        app = self.open_pdf(self.pdf.read_bytes())
        self.assertFalse(Ledger().accounts())
        self.assertTrue(app.button(key="pdf_confirm").disabled)
        app.checkbox(key="pdf_sign").check().run()
        app.button(key="pdf_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(len(Ledger().rows("Основной")), 7)
        self.assertEqual(app.metric[0].value, "8 900 ₽")
        app.selectbox(key="pdf_selected").select(2).run()
        app.selectbox(key="pdf_kind_2").select(BUY).run()
        app.selectbox(key="pdf_group_2").select("Здоровье").run()
        app.text_input(key="pdf_note_2").input("Лекарства")
        app.button(key="pdf_apply").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.metric[2].value, "900 ₽")
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        self.assertEqual(app.metric[2].value, "900 ₽")
        self.assertEqual(app.text_input(key="pdf_note_2").value, "Лекарства")
        self.assertEqual(app.selectbox(key="pdf_group_2").value, "Здоровье")
        app.file_uploader[0].set_value(
            ("renamed.pdf", self.pdf.read_bytes(), "application/pdf")
        )
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertNotIn("pdf_preview", app.session_state)
        self.assertIn("уже загружена", app.info[0].value)
        self.assertEqual(len(Ledger().rows("Основной")), 7)
        self.assertEqual(app.metric[2].value, "900 ₽")
        app.file_uploader[0].set_value(
            ("copy.pdf", self.pdf.read_bytes() + b"\n", "application/pdf")
        )
        app.button[0].click().run()
        app.checkbox(key="pdf_sign").check().run()
        self.assertFalse(app.exception)
        self.assertTrue(app.button(key="pdf_confirm").disabled)
        app.checkbox(key="pdf_checked").check().run()
        app.button(key="pdf_confirm").click().run()
        self.assertEqual(len(Ledger().rows("Основной")), 7)
        self.assertEqual(app.metric[2].value, "900 ₽")
