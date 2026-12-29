import os
import sqlite3
import unittest
from contextlib import closing
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from finlab import assistant
from finlab.importing import BUY, Decision
from finlab.storage import SCHEMA, Changed, Ledger


class CatalogTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "test.sqlite3"
        self.enterContext(patch.dict(os.environ, FINLAB_DB_PATH=str(self.path)))
        with closing(sqlite3.connect(self.path)) as db:
            db.executescript(SCHEMA)
            db.execute(
                "INSERT INTO imports VALUES(1,'Основной','abc','2026-01-03',1,0,0,'')"
            )
            db.execute("""INSERT INTO operations VALUES(1,1,1,1,'2026-01-02','11:30',-20000,
                30000,'02.01.2026','000022','Столовая','Питание','Покупка','Кафе','Обед',3)""")
            db.commit()

    def test_upgrade(self):
        db = Ledger()
        row = db.rows("Основной")[0]
        self.assertEqual(
            (row["note"], row["category"], row["revision"]), ("Обед", "Кафе", 3)
        )
        db.name_category("Рестораны", row["category_id"])
        db.archive_category(row["category_id"], True)
        new = Ledger().rows("Основной")[0]
        self.assertEqual(new["category"], "Рестораны")
        self.assertEqual(new["bank_category"], "Питание")
        self.assertEqual(db.months("Основной")[0]["expenses"], 20000)
        db.edit("Основной", 1, 3, Decision(BUY, "Рестораны", "Ужин"))
        backups = list(self.path.parent.glob("*.before-v2-*.sqlite3"))
        self.assertEqual(len(backups), 1)
        with closing(sqlite3.connect(backups[0])) as backup:
            self.assertEqual(
                backup.execute("SELECT category,note FROM operations").fetchone(),
                ("Кафе", "Обед"),
            )
        self.assertTrue(db.imported("Основной", "abc"))

    def test_names(self):
        db = Ledger()
        cid = db.name_category(" Спорт ")
        for invalid in ("спорт", "  ", "Без категории", "Кафе"):
            with self.assertRaises(ValueError):
                db.name_category(invalid)
        db.archive_category(cid, True)
        with self.assertRaises(Changed):
            db.edit("Основной", 1, 3, Decision(BUY, "Спорт"))
        db.archive_category(cid, False)
        db.edit("Основной", 1, 3, Decision(BUY, "Спорт"))
        self.assertEqual(db.rows("Основной")[0]["category_id"], cid)

    def test_catalog_ui(self):
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Категории").run()
        self.assertFalse(app.exception)
        app.text_input(key="catalog_new").input("Спорт")
        app.button[0].click().run()
        self.assertIn("Спорт", app.selectbox(key="catalog_selected").options)
        app.selectbox(key="catalog_selected").select("Спорт").run()
        app.text_input[1].input("Фитнес")
        app.button[1].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Фитнес", app.selectbox(key="catalog_selected").options)
        app.selectbox(key="catalog_selected").select("Фитнес").run()
        app.button(key="catalog_archive").click().run()
        self.assertTrue(
            next(x["archived"] for x in Ledger().categories() if x["name"] == "Фитнес")
        )

    @patch("finlab.assistant.generate", return_value='{"category":"Спорт"}')
    def test_hint_ui(self, generate):
        db = Ledger()
        db.name_category("Спорт")
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        app.button(key="hint_pdf_group_1").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key="pdf_group_1").value, "Кафе")
        app.button(key="accept_pdf_group_1").click().run()
        self.assertEqual(app.selectbox(key="pdf_group_1").value, "Спорт")
        self.assertEqual(db.rows("Основной")[0]["category"], "Кафе")
        app.button(key="pdf_apply").click().run()
        self.assertEqual(db.rows("Основной")[0]["category"], "Спорт")
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        self.assertFalse(app.exception)
        self.assertEqual(generate.call_count, 1)
        app.text_input(key="pdf_note_1").input("Другое").run()
        self.assertIsNotNone(app.button(key="hint_pdf_group_1"))
        self.assertEqual(generate.call_count, 1)

    def test_bad_output(self):
        data = assistant.payload("Заказ 123456789", "Покупки", "Обед", ["Кафе"])
        self.assertNotIn("123456789", str(data))
        for response in ("нет", '{"category":"Новая"}', '{"category": 123}'):
            with (
                patch("finlab.assistant.generate", return_value=response),
                self.assertRaises(assistant.Unavailable),
            ):
                assistant.suggest(data)
        with (
            patch("finlab.assistant.generate", side_effect=TimeoutError),
            self.assertRaises(assistant.Unavailable),
        ):
            assistant.suggest(data)
        with patch("finlab.assistant.generate") as generate:
            self.assertIsNone(
                assistant.suggest(
                    assistant.payload("Маркетплейс", "Покупки", "", ["Кафе"])
                )
            )
            generate.assert_not_called()
