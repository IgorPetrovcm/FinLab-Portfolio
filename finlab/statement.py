"""Read-only inspection of a two-line statement layout. No transaction storage."""

import re
from collections import Counter
from dataclasses import dataclass
from datetime import datetime
from decimal import Decimal

DATE = r"\d{2}\.\d{2}\.\d{4}"
CLOCK = r"\d{2}:\d{2}(?::\d{2})?"
MONEY = r"[+-]?\s*(?:\d{1,3}(?: \d{3})+|\d+)[,.]\d{2}"
START = re.compile(rf"^({DATE})\s*({CLOCK})\s*(.*)$")
SECOND = re.compile(rf"^({DATE})\s+(\d{{6}})(?!\d)\s*(.*)$")
FIELDS = re.compile(rf"(.+?)\s+({MONEY})\s+({MONEY})")
FOOT = re.compile(
    r"^(?:Учебный пример |Страница\s+\d|Продолжение на |\d+ из \d+\b)", re.IGNORECASE
)
HEADERS = ("ДАТА ОПЕРАЦИИ", "КАТЕГОРИЯ", "СУММА В ВАЛЮТЕ", "ОСТАТОК")


def clean(text):
    return " ".join(text.translate(str.maketrans("−–—", "---")).split())


def minor(text):
    text = clean(text)
    if not re.fullmatch(MONEY, text):
        raise ValueError("Ожидается сумма с двумя цифрами после запятой")
    return int(Decimal(text.replace(" ", "").replace(",", ".")) * 100)


@dataclass
class Line:
    top: float
    bottom: float
    text: str


@dataclass
class Row:
    page: int
    top: float
    bottom: float
    date: str = ""
    time: str = ""
    category: str = ""
    amount: str = ""
    balance: str = ""
    second_date: str = ""
    code: str = ""
    description: str = ""
    issue: str = ""

    @property
    def unsigned(self):
        return bool(self.amount) and self.amount[0] not in "+-"

    def status(self, unsigned_debit):
        if self.issue:
            return self.issue
        if self.unsigned and not unsigned_debit:
            return "Проверьте знак"
        return "Разобрано"


@dataclass
class Sheet:
    lines: list[Line]
    headers: int
    rows: list[Row]
    error: str = ""


def lines_from_page(page):
    # Соседние столбцы могут иметь разные шрифты. Собираем по центру строки.
    words = page.extract_words(x_tolerance=1.6, y_tolerance=2)
    groups = []
    for w in sorted(words, key=lambda x: x["top"] + x["bottom"]):
        center = (w["top"] + w["bottom"]) / 2
        if not groups or center - groups[-1][0] > 3.2:
            groups.append((center, []))
        groups[-1][1].append(w)
    return [
        Line(
            min(w["top"] for w in group),
            max(w["bottom"] for w in group),
            clean(" ".join(w["text"] for w in sorted(group, key=lambda x: x["x0"]))),
        )
        for _, group in groups
    ]


def parse_lines(lines, page_number):
    text = " ".join(x.text.upper() for x in lines)
    sheet = Sheet(lines, sum(label in text for label in HEADERS), [])
    if not lines:
        sheet.error = "Нет текстового слоя"
        return sheet
    active = None
    for line in lines:
        s = line.text
        if (
            FOOT.match(s)
            or any(label in s.upper() for label in HEADERS[:2])
            and not re.match(DATE, s)
        ):
            active = None
            continue
        start = START.match(s)
        if start:
            day, clock, body = start.groups()
            active = Row(page_number, line.top, line.bottom, day, clock)
            sheet.rows.append(active)
            fields = FIELDS.fullmatch(body)
            if fields:
                active.category, active.amount, active.balance = (
                    x.strip() for x in fields.groups()
                )
                if re.search(r"\d[,.]\d{2}", active.category):
                    active.issue = "Лишняя сумма"
            else:
                active.issue = "Проверьте столбцы"
            try:
                fmt = "%d.%m.%Y %H:%M" + (":%S" if len(clock) == 8 else "")
                datetime.strptime(f"{day} {clock}", fmt)
            except ValueError:
                active.issue = "Дата или время"
            continue
        detail = SECOND.match(s)
        if (
            detail
            and active
            and not active.second_date
            and line.top - active.bottom < 28
        ):
            active.second_date, active.code, active.description = detail.groups()
            active.bottom = line.bottom
            try:
                datetime.strptime(active.second_date, "%d.%m.%Y")
            except ValueError:
                active.issue = "Вторая дата"
            continue
        if re.search(DATE, s) or re.search(CLOCK, s) or re.search(r"\d[,.]\d{2}\b", s):
            # Заголовок с периодом и контрольными суммами тоже может попасть
            # на ручную проверку. Он не должен стать операцией.
            sheet.rows.append(
                Row(
                    page_number,
                    line.top,
                    line.bottom,
                    issue="Отдельная строка",
                    description=s,
                )
            )
            active = None
        elif active and active.second_date and line.top - active.bottom < 10:
            active.description = clean(active.description + " " + s)
            active.bottom = line.bottom
        else:
            active = None
    for row in sheet.rows:
        if not row.issue and not row.second_date:
            row.issue = "Нет второй строки"
        if not row.issue and not row.description:
            row.issue = "Нет описания"
    if not any(row.date for row in sheet.rows):
        sheet.error = "Операции не найдены"
    return sheet


def signed_amount(row, unsigned_debit):
    if row.issue or not row.amount or (row.unsigned and not unsigned_debit):
        return None
    amount = minor(row.amount)
    return -amount if row.unsigned else amount


def totals(rows, unsigned_debit):
    debits = credits = included = 0
    for row in rows:
        amount = signed_amount(row, unsigned_debit)
        if amount is None:
            continue
        debits += max(-amount, 0)
        credits += max(amount, 0)
        included += 1
    return debits, credits, included


def diagnostics(sheets):
    """Only predefined labels and counts. No PDF text, values or file metadata."""
    rows = [r for s in sheets for r in s.rows]
    issues = Counter(r.issue for r in rows if r.issue)
    info = [
        "FinLab · Проверка PDF v1",
        f"Страниц: {len(sheets)}",
        f"Все четыре заголовка: {sum(s.headers == 4 for s in sheets)} стр.",
        f"Страниц без найденных операций: {sum(not any(r.date for r in s.rows) for s in sheets)}",
        f"Страниц без текста: {sum(not s.lines and s.error == 'Нет текстового слоя' for s in sheets)}",
        f"Ошибок чтения страниц: {sum(s.error == 'Ошибка чтения' for s in sheets)}",
        f"Начал операций: {sum(bool(r.date) for r in rows)}",
        f"Полных строк: {sum(not r.issue for r in rows)}",
        f"Сумм без знака: {sum(r.unsigned for r in rows)}",
        f"С плюсом: {sum(r.amount.startswith('+') for r in rows)}",
        f"С минусом: {sum(r.amount.startswith('-') for r in rows)}",
    ]
    return "\n".join(info + [f"{k}: {v}" for k, v in sorted(issues.items())])
