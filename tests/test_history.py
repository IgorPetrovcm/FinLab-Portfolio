import json
import os
import sqlite3
import unittest
from contextlib import closing
from dataclasses import replace
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from streamlit.testing.v1 import AppTest

from finlab import assistant
from finlab.categories import migrate_v2
from finlab.context import personalize
from finlab.history import History, merchant
from finlab.importing import BUY, OWN, UNKNOWN, Decision, Preview
from finlab.statement import Row
from finlab.storage import SCHEMA, Changed, Ledger, find_matches, prepare


class HistoryTest(unittest.TestCase):
    def setUp(self):
        self.path = Path(self.enterContext(TemporaryDirectory())) / "demo.sqlite3"
        self.enterContext(patch.dict(os.environ, FINLAB_DB_PATH=str(self.path)))
        with closing(sqlite3.connect(self.path)) as conn:
            conn.executescript(SCHEMA)
            migrate_v2(conn)
            conn.execute(
                "INSERT INTO imports VALUES(1,'A','old','2026-01-03',1,0,0,'')"
            )
            conn.execute("""INSERT INTO operations(import_id,position,page,day,clock,amount,balance,
                second_date,code,description,bank_category,kind,category_id,note,revision)
                VALUES(1,1,1,'2026-01-02','11:30',-20000,30000,'02.01.2026','000022',
                'Кафе Луна 001. Операция по карте','Питание','Покупка',
                (SELECT id FROM categories WHERE name='Кафе'),'Обед',3)""")
            conn.commit()
        self.db = Ledger()
        self.row = Row(
            1,
            1,
            2,
            "10.02.2026",
            "12:45",
            "Питание",
            "400,00",
            "800,00",
            "11.02.2026",
            "000111",
            "КАФЕ   Луна 001",
        )

    def add(self, account="A", **kwargs):
        row = replace(self.row, **kwargs)
        matches = find_matches(self.db.rows(account), prepare([row], True))
        self.db.save(
            account,
            str(len(self.db.history(account))),
            Preview([row], 1, []),
            True,
            matches,
            set(),
        )
        return max(self.db.rows(account), key=lambda r: r["id"])

    def test_existing_decisions_and_separate_accounts(self):
        self.assertEqual(len(list(self.path.parent.glob("*.before-v3-*.sqlite3"))), 1)
        a = self.add()
        b = self.add("B")
        for row in (a, b):
            self.assertEqual(row["kind"], UNKNOWN)
            self.assertIsNone(row["category_id"])
            self.assertEqual(
                History(self.db, row["account"]).propose(row).category.value, "Кафе"
            )
        self.assertIsNone(History(self.db, "B").propose(b).kind)
        self.db.edit("B", b["id"], 0, Decision(OWN))
        self.assertEqual(History(self.db, "A").propose(a).kind.value, BUY)
        self.assertEqual(History(self.db, "B").propose(self.add("B")).kind.value, OWN)
        self.assertIsNone(
            History(self.db, "A").propose(self.add(amount="+400,00")).kind
        )
        self.db.edit("A", 1, 3, Decision(BUY, "Продукты", "Исправлено"))
        vote = History(self.db, "A").propose(a).category
        self.assertEqual((vote.value, vote.count, vote.total), ("Продукты", 1, 1))
        self.assertEqual(self.db.rows("A", "2026-01")[0]["note"], "Исправлено")

    def test_rules(self):
        prior = self.add()
        self.db.edit("A", 1, 3, Decision(BUY, "Кафе"), create_rule=True)
        rule = self.db.rules()[0]
        self.assertIsNone(self.db.rows("A", "2026-02")[0]["category_id"])
        self.assertIsNone(self.add(description="Кафе Луна 002")["category_id"])
        self.assertIsNone(self.add(amount="+40,00")["category_id"])
        new = self.add("B")
        self.assertEqual(
            (new["category"], new["kind"], new["by_rule"]), ("Кафе", UNKNOWN, 1)
        )
        self.assertEqual(History(self.db, "A").propose(prior).category.total, 1)
        self.db.change_rule(rule["id"], enabled=False)
        self.assertIsNone(self.add()["category_id"])
        self.db.change_rule(rule["id"], enabled=True)
        self.db.archive_category(rule["category_id"], True)
        self.assertIsNone(self.add()["category_id"])
        self.assertIsNone(History(self.db, "A").propose(prior).category)
        self.db.change_rule(rule["id"], remove=True)
        self.assertFalse(self.db.rules())

    def test_conflict_and_similar(self):
        another = self.add()
        self.db.edit("A", another["id"], 0, Decision(BUY, "Продукты"))
        self.assertIsNone(History(self.db, "A").propose(self.add()).category)
        for _ in range(2):
            item = self.add()
            self.db.edit("A", item["id"], 0, Decision(BUY, "Кафе"))
        similar = self.add(description="Кафе Луна 002. Операция по карте")
        suggestion = History(self.db, "A").propose(similar)
        self.assertTrue(suggestion.category.similar)
        self.assertIsNone(suggestion.kind)
        self.assertEqual(merchant("Операция по карте"), "")

    def test_model_context_across_accounts(self):
        desc = "Луна Вокзал 123456"
        data = assistant.payload(desc, "Другое", "", ["Кафе", "Дом"])

        def context(row_id):
            return personalize(data, History(self.db, "B").examples, row_id, desc)

        self.assertEqual(context(1), data)
        first = context(2)
        self.assertEqual(first["по истории"], "Кафе")
        self.assertNotIn("Обед", str(first))
        self.assertNotIn("123456", str(first))
        self.db.edit("A", 1, 3, Decision(BUY, "Дом"))
        self.assertNotEqual(
            assistant.fingerprint(first), assistant.fingerprint(context(2))
        )
        self.db.archive_category(self.db.rows("A")[0]["category_id"], True)
        self.assertEqual(context(2), data)

    def test_conflicting_model_examples(self):
        desc = "Луна Вокзал"
        data = assistant.payload(desc, "Другое", "", ["Кафе", "Дом"])
        examples = {
            i: (f"луна {i}", "", "", "Дом" if i < 4 else "Кафе") for i in range(6)
        }
        result = personalize(data, examples, -1, desc)
        self.assertEqual(len(result["примеры"]), 4)
        with patch("finlab.assistant.generate") as generate:
            self.assertIsNone(assistant.suggest(result))
            generate.assert_not_called()

    def test_context_priorities(self):
        desc = "POS MOSCOW RUS"
        examples = {1: ("shop moscow rus", "Прочее", "краска для стен", "Дом")}
        data = assistant.payload(desc, "Прочее", "", ["Дом", "Кафе"])
        self.assertEqual(personalize(data, examples, 2, desc), data)
        data["комментарий"] = "Краска"
        result = personalize(data, examples, 2, desc)
        self.assertEqual(result["по истории"], "Дом")
        self.assertNotIn("стен", str(result))
        with patch("finlab.assistant.generate", return_value='{"category":"Кафе"}'):
            self.assertEqual(assistant.suggest(result), "Кафе")
            result["комментарий"] = ""
            self.assertIsNone(assistant.suggest(result))

    @patch("finlab.assistant.generate", return_value='{"category":"Кафе"}')
    def test_personal_hint_ui(self, generate):
        self.add(description="Луна Вокзал")
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        app.selectbox(key="pdf_kind_2").set_value(BUY).run()
        app.button(key="hint_pdf_group_2").click().run()
        self.assertFalse(app.exception)
        sent = json.loads(generate.call_args.args[0]["messages"][-1]["content"])
        self.assertEqual(sent["примеры"][0]["выбор"], "Кафе")
        self.assertEqual(self.db.rows("A")[0]["kind"], UNKNOWN)

    @patch("finlab.semantic.available", return_value=True)
    @patch("finlab.semantic.search", return_value=[(1, 0.83)])
    @patch("finlab.assistant.generate", return_value='{"category":"Кафе"}')
    def test_semantic_review(self, generate, search, available):
        self.add(description="Новая столовая")
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        app.selectbox(key="pdf_kind_2").set_value(BUY).run()
        app.text_input(key="pdf_note_2").input("Завтрак").run()
        app.button(key="find_ledger").click().run()
        app.button(key="hint_pdf_group_2").click().run()
        sent = json.loads(generate.call_args.args[0]["messages"][-1]["content"])
        self.assertEqual(sent["совпадение"], "смысл покупки")
        self.assertNotIn("Обед", str(sent))
        app.button(key="semantic_pick").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key="pdf_group_2").value, "Кафе")
        self.assertEqual(self.db.rows("A")[0]["kind"], UNKNOWN)
        search.assert_called_once()

    def test_bulk_rollback(self):
        item = self.add()
        with self.assertRaises(Changed):
            self.db.edit_many(
                "A", [(item["id"], 0, Decision(BUY, "Кафе")), (1, 0, Decision(OWN))]
            )
        self.assertEqual(self.db.rows("A")[0]["kind"], UNKNOWN)

    def test_ui(self):
        self.add()
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.radio(key="source").set_value("Моя выписка").run()
        self.assertFalse(app.exception)
        self.assertEqual(app.selectbox(key="pdf_kind_2").value, UNKNOWN)
        app.button(key="use_kind").click().run()
        app.button(key="use_category").click().run()
        self.assertEqual(self.db.rows("A")[0]["kind"], UNKNOWN)
        app.checkbox[0].check().run()
        app.button(key="pdf_apply").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.db.rows("A")[0]["category"], "Кафе")
        self.assertEqual(len(self.db.rules()), 1)
        item = self.add()
        app.run()
        app.multiselect[0].select(item["id"]).run()
        app.button(key="pdf_bulk_confirm").click().run()
        self.assertFalse(app.exception)
        self.assertEqual(self.db.months("A")[0]["expenses"], 80000)
        app.radio(key="source").set_value("Категории").run()
        app.button(key="toggle_rule_1").click().run()
        self.assertFalse(self.db.rules()[0]["enabled"])
