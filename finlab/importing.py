"""Предварительный разбор выписки до записи в SQLite."""

import logging
from dataclasses import dataclass
from io import BytesIO

import pdfplumber

from finlab.report import NO_CATEGORY
from finlab.statement import Row, lines_from_page, parse_lines, signed_amount

logging.getLogger("pdfminer").setLevel(logging.CRITICAL + 1)


@dataclass
class Preview:
    rows: list[Row]
    pages: int
    warnings: list[str]


def read_statement(content: bytes) -> Preview:
    rows = []
    warnings = []
    with pdfplumber.open(BytesIO(content)) as pdf:
        pages = len(pdf.pages)
        for number, page in enumerate(pdf.pages, 1):
            try:
                sheet = parse_lines(lines_from_page(page), number)
                rows.extend(sheet.rows)
                if sheet.error:
                    warnings.append(f"Стр. {number} · {sheet.error}")
                elif sheet.headers < 4:
                    warnings.append(
                        f"Стр. {number} · распознано заголовков {sheet.headers}/4"
                    )
            finally:
                page.close()
    return Preview(rows, pages, warnings)


UNKNOWN = "Уточнить"
BUY = "Покупка"
REFUND = "Возврат"
OWN = "Между своими счетами"
INCOME = "Доход"
OTHER = "Другое поступление"


@dataclass(frozen=True)
class Decision:
    kind: str = UNKNOWN
    category: str = NO_CATEGORY
    note: str = ""


def kinds(amount):
    return (UNKNOWN, BUY, OWN) if amount < 0 else (UNKNOWN, INCOME, REFUND, OWN, OTHER)


def breakdown(rows, unsigned_debit, decisions):
    groups = {}
    pending = 0
    for i, row in enumerate(rows):
        amount = signed_amount(row, unsigned_debit)
        decision = decisions.get(i, Decision())
        if amount is None or decision.kind == UNKNOWN:
            pending += 1
        elif decision.kind not in kinds(amount):
            raise ValueError("Вид операции не соответствует знаку суммы")
        elif decision.kind in (BUY, REFUND):
            group = decision.category
            groups[group] = groups.get(group, 0) - amount
    return groups, pending
