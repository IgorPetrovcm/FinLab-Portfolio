"""Демонстрационный набор и расчёт отчёта. Все суммы в копейках."""

from dataclasses import dataclass
from enum import StrEnum


class Transfer(StrEnum):
    UNKNOWN = "Не проверен"
    OWN = "Между своими счетами"
    PAYMENT = "Оплата услуги переводом"


NO_CATEGORY = "Без категории"
CATEGORIES = (NO_CATEGORY, "Здоровье", "Продукты", "Кафе", "Дом", "Транспорт")


@dataclass(frozen=True)
class Entry:
    id: int
    day: int
    title: str
    amount: int
    kind: str
    category: str = ""


DEMO = (
    Entry(1, 2, "Зарплата", 5_000_000, "Доход"),
    Entry(2, 4, "Кафе", -30_000, "Покупка", "Кафе"),
    Entry(3, 4, "Кафе", -30_000, "Покупка", "Кафе"),
    Entry(4, 8, "Супермаркет", -240_000, "Покупка", "Продукты"),
    Entry(5, 9, "Возврат по покупке № 4", 40_000, "Возврат", "Продукты"),
    Entry(6, 12, "Перевод", -500_000, "Перевод"),
    Entry(7, 16, "Маркетплейс", -90_000, "Покупка"),
)


def report(transfer: Transfer = Transfer.UNKNOWN, category: str = NO_CATEGORY) -> dict:
    if category not in CATEGORIES:
        raise ValueError("Неизвестная категория")
    rows = []
    totals = {}
    for item in DEMO:
        group = item.category
        kind = item.kind
        if item.kind == "Перевод":
            kind = transfer.value
            if transfer == Transfer.PAYMENT:
                group = "Услуги"
        elif item.id == 7:
            group = category
        expense = -item.amount if group else 0
        if group:
            totals[group] = totals.get(group, 0) + expense
        rows.append(
            {
                "id": item.id,
                "day": item.day,
                "title": item.title,
                "kind": kind,
                "category": group,
                "amount": item.amount,
                "expense": expense,
            }
        )
    return {
        "rows": rows,
        "categories": totals,
        "expenses": sum(totals.values()),
        "debits": -sum(x.amount for x in DEMO if x.amount < 0),
        "credits": sum(x.amount for x in DEMO if x.amount > 0),
        "refunds": sum(x.amount for x in DEMO if x.kind == "Возврат"),
        "pending": transfer == Transfer.UNKNOWN,
    }
