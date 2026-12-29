import unittest

from finlab.report import NO_CATEGORY, Transfer, report


class ReportTest(unittest.TestCase):
    def test_reference(self):
        data = report(Transfer.OWN)
        self.assertEqual((data["debits"], data["credits"]), (890000, 5040000))
        self.assertEqual(data["expenses"], 350000)
        self.assertEqual(data["categories"]["Продукты"], 200000)
        self.assertEqual(data["categories"][NO_CATEGORY], 90000)
        self.assertFalse(data["pending"])

    def test_repeat_and_duplicates(self):
        self.assertEqual(report(), report())
        rows = report()["rows"]
        self.assertEqual(len(rows), 7)
        self.assertEqual([r["id"] for r in rows if r["title"] == "Кафе"], [2, 3])

    def test_payment(self):
        self.assertTrue(report()["pending"])
        self.assertEqual(report(Transfer.PAYMENT)["expenses"], 850000)

    def test_category(self):
        data = report(Transfer.OWN, "Здоровье")
        self.assertEqual(data["expenses"], 350000)
        self.assertNotIn(NO_CATEGORY, data["categories"])
        self.assertEqual(data["categories"]["Здоровье"], 90000)

    def test_ui(self):
        from streamlit.testing.v1 import AppTest

        app = AppTest.from_file("../app.py", default_timeout=30).run()
        self.assertFalse(app.exception)

        def summary():
            return next(
                m.value
                for m in app.markdown
                if '<section class="fl-summary">' in m.value
            )

        self.assertIn("Уточните перевод № 6", summary())
        app.selectbox(key="transfer").select(Transfer.PAYMENT.value).run()
        self.assertIn("8 500 ₽", summary())
        self.assertNotIn("Уточните перевод", summary())
        app.button(key="group_Услуги").click().run()
        self.assertEqual(list(app.dataframe[0].value["№"]), [6])
        app.selectbox(key="transfer").select(Transfer.OWN.value).run()
        self.assertEqual(len(app.dataframe[0].value), 7)
        app.button(key="group_Без категории").click().run()
        self.assertEqual(list(app.dataframe[0].value["№"]), [7])
        app.text_input(key="note").input("Купил лекарства").run()
        app.selectbox(key="category").select("Здоровье").run()
        self.assertIn("3 500 ₽", summary())
        table = app.dataframe[0].value
        self.assertEqual(len(table), 7)
        self.assertIn("Сумма", table.columns)
        self.assertNotIn("В расходах", table.columns)
        self.assertNotIn("По счёту", table.columns)
        self.assertEqual(table.iloc[-1]["Категория"], "Здоровье")
        self.assertEqual(table.iloc[-1]["Комментарий"], "Купил лекарства")
        app.button(key="group_Продукты").click().run()
        self.assertEqual(list(app.dataframe[0].value["№"]), [4, 5])
        app.selectbox(key="filter").select("Кафе").run()
        self.assertEqual(len(app.dataframe[0].value), 2)
        app.button[0].click().run()
        self.assertFalse(app.exception)
        self.assertIn("Уточните перевод № 6", summary())
        self.assertEqual(len(app.dataframe[0].value), 7)
        self.assertEqual(app.text_input[0].value, "")
