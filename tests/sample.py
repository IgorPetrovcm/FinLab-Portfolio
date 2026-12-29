"""Вымышленная выписка с двумя одинаковыми покупками и перемешанными датами."""

from pathlib import Path

from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.pdfgen.canvas import Canvas

pages = [
    [
        (
            "12",
            "17:32",
            "Перевод",
            "5 000,00",
            "51 400,00",
            "13",
            "006312",
            "Перевод на другой счёт",
        ),
        (
            "16",
            "10:18",
            "Покупки",
            "900,00",
            "50 500,00",
            "16",
            "107006",
            "Маркетплейс Пример. Операция по карте",
        ),
        (
            "09",
            "09:30",
            "Возврат",
            "+400,00",
            "56 400,00",
            "10",
            "016914",
            "Возврат за продукты",
        ),
    ],
    [
        ("04", "12:15", "Кафе", "300,00", "58 700,00", "05", "100007", "Кафе Луна"),
        (
            "08",
            "19:37",
            "Супермаркеты",
            "2 400,00",
            "56 000,00",
            "09",
            "230158",
            "Магазин Пример",
        ),
        ("04", "12:15", "Кафе", "300,00", "58 400,00", "05", "100008", "Кафе Луна"),
        (
            "02",
            "08:02",
            "Зачисление",
            "+50 000,00",
            "59 000,00",
            "02",
            "110029",
            "Зарплата",
        ),
    ],
]


def statement(path):
    fonts = Path("C:/Windows/Fonts")
    for name, win, linux in [
        ("Regular", "arial", "DejaVuSans"),
        ("Bold", "arialbd", "DejaVuSans-Bold"),
    ]:
        font = (
            fonts / f"{win}.ttf"
            if fonts.exists()
            else Path("/usr/share/fonts/truetype/dejavu") / f"{linux}.ttf"
        )
        pdfmetrics.registerFont(TTFont(name, str(font)))
    c = Canvas(str(path), pagesize=(740, 475))
    c.setTitle("FinLab | Учебная выписка")

    def label(x, y, t, size=11, bold=False, color="#142e42", right=False):
        c.setFillColor(color)
        c.setFont("Bold" if bold else "Regular", size)
        (c.drawRightString if right else c.drawString)(x, y, t)

    def date(day):
        return day + ".12.2026"

    expected = []
    for n, page in enumerate(pages, 1):
        label(26, 436, "Выписка по счёту", 21, True)
        label(714, 438, "FINLAB   /   ВЫМЫШЛЕННЫЕ ДАННЫЕ", 10, True, "#06756d", True)
        label(
            26,
            411,
            "Декабрь 2026     /     Рубли     /     Поступления отмечены плюсом, списания без знака",
        )
        c.setFillColor("#153d50")
        c.rect(24, 357, 692, 34, fill=1, stroke=0)
        for x, title in [
            (33, "ДАТА ОПЕРАЦИИ (МСК)"),
            (205, "КАТЕГОРИЯ"),
            (556, "СУММА В ВАЛЮТЕ СЧЕТА"),
            (706, "ОСТАТОК СРЕДСТВ"),
        ]:
            label(x, 370, title, 9, True, "#ffffff", x > 400)
        for i, (day, time, cat, amt, bal, posted, code, desc) in enumerate(page):
            y = 334 - 74 * i
            label(33, y, date(day))
            label(118, y, time)
            label(205, y, cat, 11, True)
            label(556, y, amt.replace(" ", "\xa0"), 12, True, right=True)
            label(706, y, bal, 12, right=True)
            label(33, y - 19, date(posted), 10)
            label(118, y - 19, code, 10)
            parts = desc.split(". ")
            label(205, y - 19, parts[0] + ("." if len(parts) > 1 else ""), 10)
            if len(parts) > 1:
                label(205, y - 34, parts[1], 10)
            c.setStrokeColor("#cadadd")
            c.line(24, y - 49, 716, y - 49)
            expected.append(
                [n, date(day), time, cat, amt, bal, date(posted), code, desc]
            )
        label(26, 23, "Учебный пример", 10)
        label(709, 23, f"Страница {n} из 2", 10, right=True)
        c.showPage()
    c.save()
    return expected
