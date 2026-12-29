import unittest
from unittest.mock import patch

import numpy as np
from streamlit.testing.v1 import AppTest

from finlab import semantic
from finlab.search_ui import DEMO


class SearchTest(unittest.TestCase):
    def test_limit_and_exclusions(self):
        examples = {
            1: ("аптека", "", "", "Здоровье"),
            2: ("кафе", "", "", "Архив"),
            3: ("кафетерий", "", "завтрак", "Кафе"),
            4: ("метро", "", "", "Транспорт"),
        }
        with patch("finlab.semantic.embed") as embed:
            embed.return_value = np.array([[1, 0], [0.85, 0], [0.82, 0], [0.6, 0]])
            hits = semantic.search(
                "обед", examples, 1, ["Здоровье", "Кафе", "Транспорт"]
            )
            embed.assert_called_once_with(["обед", "завтрак", "кафетерий", "метро"])
            self.assertEqual(hits, [(3, 0.85)])
            embed.return_value = np.array([[1, 0], [0.3, 0], [0.4, 0], [0.54, 0]])
            self.assertFalse(
                semantic.search("обед", examples, 1, ["Кафе", "Транспорт"])
            )
            self.assertFalse(
                semantic.search("POS 123456 MOSCOW", examples, 1, ["Кафе"])
            )

    def test_conflict(self):
        data = semantic.enrich({}, DEMO, [(1, 0.85), (2, 0.84)])
        self.assertIsNone(data["по истории"])

    @unittest.skipUnless(semantic.available(), "Optional MiniLM model missing")
    def test_local_model(self):
        for query, expected in [
            ("Купил медикаменты", 1),
            ("проезд на автобусе", 2),
            ("обед в кафе", 3),
        ]:
            hits = semantic.search(
                query, DEMO, None, [item[3] for item in DEMO.values()]
            )
            self.assertEqual(hits[0][0], expected)
        self.assertFalse(
            semantic.search(
                "ремонт машины", DEMO, None, [item[3] for item in DEMO.values()]
            )
        )

    @unittest.skipUnless(semantic.available(), "Optional MiniLM model missing")
    def test_demo(self):
        app = AppTest.from_file("../app.py", default_timeout=30).run()
        app.button(key="find_demo").click().run()
        self.assertFalse(app.exception)
        self.assertTrue(any("Здоровье" in item.value for item in app.text))
        app.text_input(key="semantic_query").input("ремонт машины").run()
        self.assertFalse(any("Здоровье" in item.value for item in app.text))
