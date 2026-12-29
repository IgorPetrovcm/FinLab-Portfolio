"""Подбор подтверждённых примеров для одной операции, без обращения к модели."""

import re
from collections import Counter

from finlab.history import merchant, winner

COMMON = {
    "rus",
    "ru",
    "russia",
    "moscow",
    "россия",
    "москва",
    "spb",
    "санкт",
    "петербург",
    "shop",
    "store",
    "market",
    "online",
    "payment",
    "bank",
    "pos",
    "card",
    "terminal",
    "express",
    "ип",
    "ооо",
    "зао",
    "пао",
    "магазин",
    "покупка",
    "покупки",
    "оплата",
    "услуги",
    "товар",
    "товары",
    "прочее",
    "прочие",
    "другие",
    "разное",
    "перевод",
    "карте",
    "операция",
    "интернет",
    "сервис",
    "купил",
    "купила",
    "для",
    "заказ",
    "платеж",
    "платёж",
    "картой",
    "остальные",
    "без",
    "категории",
}


def terms(text):
    return set(re.findall(r"[a-zа-яё]{3,}", text.casefold())) - COMMON


def clean(text):
    return re.sub(r"\d{4,}", "…", " ".join(text.split()))


def personalize(data, examples, row_id, description):
    """Считаем голоса до ограничения размера запроса. Старые заметки остаются здесь."""
    key = merchant(description)
    words = terms(key)
    note = terms(data["комментарий"])
    bank = data["категория банка"].casefold()
    specific_bank = bool(terms(bank))
    best = 0
    matches = Counter()
    for rid, (other, group, comment, category) in examples.items():
        if rid == row_id or category not in data["категории"]:
            continue
        shared = words & terms(other)
        if note and note & terms(comment):
            score = 5
        elif key == other and words:
            score = 4
        elif shared:
            score = 3 if len(shared) > 1 else 2
        elif specific_bank and bank == group.casefold():
            score = 1
        else:
            continue
        if score > best:
            best = score
            matches.clear()
        if score == best:
            matches[clean(other)[:64], clean(group)[:32], category] += 1
    if not matches or (best == 1 and matches.total() < 3):
        return data
    reason = {
        5: "комментарий",
        4: "описание",
        3: "слова описания",
        2: "слово описания",
        1: "категория банка",
    }[best]
    return with_matches(data, matches, reason)


def with_matches(data, matches, reason):
    votes = Counter()
    for (_, _, category), count in matches.items():
        votes[category] += count
    choice = winner(votes)
    ranked = sorted(matches, key=lambda x: (-votes[x[2]], -matches[x], x))
    return {
        **data,
        "совпадение": reason,
        "примеры": [
            {"описание": d, "банк": b, "выбор": c, "раз": matches[d, b, c]}
            for d, b, c in ranked[:4]
        ],
        "по истории": choice.value if choice else None,
    }
