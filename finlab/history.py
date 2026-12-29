"""Подсказки из последних подтверждённых решений. Расчёт без вызова модели."""

import re
import unicodedata
from collections import Counter, defaultdict
from dataclasses import dataclass

from finlab.importing import BUY, REFUND, UNKNOWN


def merchant(text):
    value = " ".join(unicodedata.normalize("NFC", text).casefold().split())
    # Убираем лишь стандартный хвост. Номера магазинов и имена получателей
    # остаются частью ключа для правил и подсказок вида.
    return re.sub(
        r"(?:^|[. ]+)операция по карте(?:\s*[*•]+\d{4})?\.?$", "", value
    ).strip()


def family(key):
    # Более слабое совпадение только для подсказок категории.
    return re.sub(
        r"\s+#?\d{2,6}(?=\s+(?:moscow|russia|rus|москва|россия)\b|$)", "", key
    )


@dataclass(frozen=True)
class Vote:
    value: str
    count: int
    total: int
    similar: bool = False


@dataclass(frozen=True)
class Proposal:
    kind: Vote | None = None
    category: Vote | None = None


def winner(counts, *, similar=False):
    if not counts:
        return None
    total = counts.total()
    value, count = counts.most_common(1)[0]
    if (similar and total < 3) or count * 10 < total * 7:
        return None
    return Vote(value, count, total, similar)


class History:
    def __init__(self, db, account):
        self.examples = {}
        self.kinds = defaultdict(Counter)
        self.categories = defaultdict(Counter)
        self.families = defaultdict(Counter)
        with db.connect() as conn:
            for row in conn.execute(
                """SELECT l.id,l.description,l.bank_category,l.note,l.amount,l.account,l.kind,l.category,
                    c.archived FROM ledger l LEFT JOIN categories c ON c.id=l.category_id
                    WHERE l.kind<>? AND l.by_rule=0""",
                (UNKNOWN,),
            ):
                key = merchant(row["description"])
                if not key:
                    continue
                if row["account"] == account:
                    self.kinds[key, row["amount"] < 0][row["kind"]] += 1
                if row["kind"] in (BUY, REFUND) and row["archived"] == 0:
                    self.examples[row["id"]] = (
                        key,
                        row["bank_category"],
                        row["note"],
                        row["category"],
                    )
                    self.categories[key][row["category"]] += 1
                    self.families[family(key)][row["category"]] += 1

    def propose(self, row):
        key = merchant(row["description"])
        kind = category = None
        if row["kind"] == UNKNOWN:
            kind = winner(self.kinds.get((key, row["amount"] < 0)))
        if row["kind"] in (BUY, REFUND, UNKNOWN) and row["category_id"] is None:
            if key in self.categories:
                category = winner(self.categories[key])
            elif len(family(key)) >= 5:
                category = winner(self.families.get(family(key)), similar=True)
        return Proposal(kind, category)


class Rules:
    def rules(self):
        with self.connect() as db:
            return db.execute("""SELECT r.*,c.name,c.archived FROM category_rules r
                              JOIN categories c ON c.id=r.category_id ORDER BY r.id DESC""").fetchall()

    def change_rule(self, rule_id, *, enabled=None, category_id=None, remove=False):
        with self.connect() as db:
            if remove:
                db.execute("DELETE FROM category_rules WHERE id=?", (rule_id,))
            else:
                db.execute(
                    """UPDATE category_rules SET enabled=coalesce(?,enabled),
                            category_id=coalesce(?,category_id) WHERE id=?""",
                    (enabled, category_id, rule_id),
                )


def apply_rules(db, items):
    active = {
        (r["merchant"], r["debit"]): r["category_id"]
        for r in db.execute(
            """SELECT r.* FROM category_rules r JOIN categories c ON c.id=r.category_id
           WHERE r.enabled=1 AND c.archived=0"""
        )
    }
    for item in items:
        target = active.get((merchant(item["description"]), item["amount"] < 0))
        yield dict(item, category_id=target, by_rule=int(target is not None))
