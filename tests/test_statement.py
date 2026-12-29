import sys
import time
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest.mock import patch

from finlab.statement import Line, clean, diagnostics, parse_lines, totals
from tests.sample import statement


def parse(*texts):
    return parse_lines(
        [Line(i * 16, i * 16 + 10, clean(t)) for i, t in enumerate(texts)], 1
    )


class StatementTest(unittest.TestCase):
    def test_sign_and_multiline(self):
        sheet = parse(
            "01.11.2026 22:16 Кафе 1 200,34 5 000,00",
            "02.11.2026 000041 Чай",
            "с молоком",
            "02.11.2026 07:10 Зачисление + 10,34 5 010,34",
            "02.11.2026 010011 Возврат",
            "01.11.2026 12:34 Транспорт −220,00 4 790,34",
            "02.11.2026 000051 Проезд",
        )
        self.assertEqual(totals(sheet.rows, False), (22000, 1034, 2))
        self.assertEqual(totals(sheet.rows, True), (142034, 1034, 3))
        self.assertEqual(sheet.rows[0].description, "Чай с молоком")
        self.assertEqual(sheet.rows[0].code, "000041")
        for secret in ("Кафе", "молоком", "000041", "2026", "220,00", "22:16"):
            self.assertNotIn(secret, diagnostics([sheet]))

    def test_suspicious_lines(self):
        sheet = parse(
            "31.02.2026 12:10 Кафе 100,00 1 200,00",
            "01.01.2026 12:10 Кафе ?? 1 200,00",
            "01.01.2026 12:10 Кафе 100,00 1 200,00",
            "Потерянная строка 20,00",
        )
        self.assertEqual(len(sheet.rows), 4)
        self.assertTrue(all(r.issue for r in sheet.rows))
        self.assertEqual(totals(sheet.rows, True), (0, 0, 0))
        self.assertTrue(parse().error)
        self.assertTrue(parse("Неизвестный документ").error)

    @unittest.skipUnless(sys.platform == "win32", "Инспектор для Windows")
    def test_demo_window(self):
        from tools.inspect_pdf import Inspector, money

        path = Path(self.enterContext(TemporaryDirectory())) / "sample.pdf"
        expected = statement(path)
        app = Inspector()
        app.withdraw()
        self.addCleanup(app.quit_app)
        errors = []
        app.report_callback_exception = lambda t, e, tb: errors.append(e)
        with patch(
            "tools.inspect_pdf.filedialog.askopenfilename", return_value=str(path)
        ):
            app.choose()
        limit = time.monotonic() + 15
        while app.job and time.monotonic() < limit:
            app.update()
        self.assertIsNone(app.job)
        self.assertFalse(errors)
        self.assertIsNotNone(app.image)
        self.assertEqual(
            [
                [
                    r.page,
                    r.date,
                    r.time,
                    r.category,
                    r.amount,
                    r.balance,
                    r.second_date,
                    r.code,
                    r.description,
                ]
                for r in app.rows
            ],
            expected,
        )
        self.assertEqual(totals(app.rows, True), (890000, 5040000, 7))
        app.only_issues.set(True)
        app.refresh()
        self.assertEqual(len(app.tree.get_children()), 5)
        app.tree.selection_set("3")
        app.update()
        self.assertEqual(app.page, 1)
        self.assertTrue(app.canvas.find_withtag("highlight"))
        self.assertIn("100007", app.details.get("1.0", "end"))
        app.sign.set(True)
        app.refresh()
        self.assertFalse(app.tree.get_children())
        with (
            patch(
                "tools.inspect_pdf.simpledialog.askstring",
                side_effect=["8900,00", "50400,00"],
            ),
            patch("tools.inspect_pdf.messagebox.showinfo") as info,
        ):
            app.compare()
            self.assertEqual(info.call_args.args[1].count("разница с PDF: 0,00 ₽"), 2)
        self.assertEqual(money(-120034), "−1 200,34 ₽")
        app.clear()
        self.assertFalse(app.rows)
        self.assertIsNone(app.pdf)
        self.assertFalse(app.raw.get("1.0", "end").strip())
        self.assertFalse(errors)
