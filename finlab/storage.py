"""Локальный журнал операций. Один импорт записывается одной транзакцией."""

import os
import sqlite3
from collections import defaultdict, deque
from contextlib import closing, contextmanager
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path

from finlab.categories import Catalog, Changed, migrate
from finlab.history import Rules, apply_rules, merchant
from finlab.importing import BUY, REFUND, UNKNOWN, Decision, kinds
from finlab.report import NO_CATEGORY
from finlab.statement import minor, signed_amount


def database_path():
    if "FINLAB_DB_PATH" in os.environ:
        return Path(os.environ["FINLAB_DB_PATH"]).expanduser()
    home = Path(os.environ.get("LOCALAPPDATA") or Path.home() / ".local" / "share")
    return home / "FinLab" / "finlab.sqlite3"


SCHEMA = """
CREATE TABLE imports (
    id INTEGER PRIMARY KEY,
    account TEXT NOT NULL,
    digest TEXT NOT NULL,
    created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
    pages INTEGER NOT NULL,
    skipped INTEGER NOT NULL,
    excluded INTEGER NOT NULL,
    warnings TEXT NOT NULL,
    UNIQUE(account, digest)
);
CREATE TABLE operations (
    id INTEGER PRIMARY KEY,
    import_id INTEGER NOT NULL REFERENCES imports(id),
    position INTEGER NOT NULL,
    page INTEGER NOT NULL,
    day TEXT NOT NULL,
    clock TEXT NOT NULL,
    amount INTEGER NOT NULL,
    balance INTEGER NOT NULL,
    second_date TEXT NOT NULL,
    code TEXT NOT NULL,
    description TEXT NOT NULL,
    bank_category TEXT NOT NULL,
    kind TEXT NOT NULL,
    category TEXT NOT NULL,
    note TEXT NOT NULL DEFAULT '',
    revision INTEGER NOT NULL DEFAULT 0,
    UNIQUE(import_id, position)
);
CREATE INDEX operations_date ON operations(day, clock, amount);
CREATE VIEW ledger AS
SELECT o.*, i.account, substr(o.day,1,7) AS month
FROM operations o JOIN imports i ON i.id=o.import_id;
PRAGMA user_version=1;
"""


def prepare(rows, unsigned_debit):
    items = []
    for pos, row in enumerate(rows, 1):
        if row.issue:
            continue
        amount = signed_amount(row, unsigned_debit)
        if amount is None:
            raise ValueError("Не подтверждён знак")
        day = datetime.strptime(row.date, "%d.%m.%Y").date().isoformat()
        items.append(
            {
                "position": pos,
                "page": row.page,
                "day": day,
                "clock": row.time,
                "amount": amount,
                "balance": minor(row.balance),
                "second_date": row.second_date,
                "code": row.code,
                "description": row.description,
                "bank_category": row.category,
            }
        )
    return items


def match_key(row):
    return tuple(
        row[k]
        for k in (
            "day",
            "clock",
            "amount",
            "balance",
            "code",
            "second_date",
            "description",
            "bank_category",
        )
    )


@dataclass
class Matches:
    identical: dict
    possible: dict


def find_matches(existing, incoming):
    # Каждая старая строка покрывает максимум одну идентичную строку файла.
    by_fields = defaultdict(deque)
    by_time = defaultdict(list)
    for row in existing:
        key = match_key(row)
        by_fields[key].append(row["id"])
        by_time[key[:3]].append(row["id"])
    result = Matches({}, {})
    for row in incoming:
        key = match_key(row)
        if by_fields[key]:
            result.identical[row["position"]] = by_fields[key].popleft()
        elif by_time[key[:3]]:
            result.possible[row["position"]] = by_time[key[:3]]
    return result


class Ledger(Catalog, Rules):
    def __init__(self, path=None):
        self.path = Path(path) if path else database_path()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.connect() as db:
            migrate(db, self.path, SCHEMA)

    @contextmanager
    def connect(self):
        with closing(sqlite3.connect(self.path, timeout=8)) as db:
            db.row_factory = sqlite3.Row
            db.execute("PRAGMA foreign_keys=ON")
            with db:
                yield db

    def accounts(self):
        with self.connect() as db:
            return [
                r[0]
                for r in db.execute(
                    "SELECT DISTINCT account FROM imports ORDER BY account"
                )
            ]

    def history(self, account):
        with self.connect() as db:
            return db.execute(
                """
              SELECT i.id, datetime(i.created,'localtime') AS created, i.pages,
                     i.excluded,i.skipped,i.warnings, count(o.id) AS added
              FROM imports i LEFT JOIN operations o ON i.id=o.import_id
              WHERE i.account=? GROUP BY i.id ORDER BY i.id DESC
            """,
                (account,),
            ).fetchall()

    def imported(self, account, digest):
        with self.connect() as db:
            return (
                db.execute(
                    "SELECT id FROM imports WHERE account=? AND digest=?",
                    (account, digest),
                ).fetchone()
                is not None
            )

    def rows(self, account, month=None):
        with self.connect() as db:
            return db.execute(
                """SELECT * FROM ledger WHERE account=? AND (? IS NULL OR month=?)
                              ORDER BY day DESC, clock DESC, id""",
                (account, month, month),
            ).fetchall()

    def save(self, account, digest, preview, unsigned_debit, matches, skip):
        items = prepare(preview.rows, unsigned_debit)
        if not items or not account.strip() or not digest:
            raise ValueError("Пустой импорт")
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            if db.execute(
                "SELECT 1 FROM imports WHERE account=? AND digest=?", (account, digest)
            ).fetchone():
                return None
            existing = db.execute(
                "SELECT * FROM ledger WHERE account=? ORDER BY day DESC,clock DESC,id",
                (account,),
            )
            if find_matches(existing, items) != matches:
                raise Changed
            if not set(skip) <= (matches.identical.keys() | matches.possible.keys()):
                raise ValueError("Неизвестная строка")
            selected = [item for item in items if item["position"] not in skip]
            if not selected:
                return 0
            batch = db.execute(
                """INSERT INTO imports(account,digest,pages,skipped,excluded,warnings)
                VALUES(?,?,?,?,?,?)""",
                (
                    account,
                    digest,
                    preview.pages,
                    len(skip),
                    len(preview.rows) - len(items),
                    " · ".join(preview.warnings),
                ),
            ).lastrowid
            db.executemany(
                """INSERT INTO operations(import_id,position,page,day,clock,amount,balance,
                second_date,code,description,bank_category,kind,category_id,by_rule)
                VALUES(:batch,:position,:page,:day,:clock,:amount,:balance,:second_date,:code,
                       :description,:bank_category,:kind,:category_id,:by_rule)""",
                (
                    dict(item, batch=batch, kind=UNKNOWN)
                    for item in apply_rules(db, selected)
                ),
            )
            return len(selected)

    def edit(self, account, row_id, revision, decision: Decision, *, create_rule=False):
        self.edit_many(account, [(row_id, revision, decision)], create_rule=create_rule)

    def edit_many(self, account, changes, *, create_rule=False):
        with self.connect() as db:
            db.execute("BEGIN IMMEDIATE")
            for row_id, revision, decision in changes:
                row = db.execute(
                    "SELECT * FROM ledger WHERE account=? AND id=? AND revision=?",
                    (account, row_id, revision),
                ).fetchone()
                if not row:
                    raise Changed
                if decision.kind not in kinds(row["amount"]):
                    raise ValueError("Недопустимая операция")
                keep_rule = bool(row["by_rule"] and decision.kind == UNKNOWN)
                category_id = row["category_id"] if keep_rule else None
                if decision.kind in (BUY, REFUND) and decision.category != NO_CATEGORY:
                    found = db.execute(
                        "SELECT id FROM categories WHERE name=? AND (archived=0 OR id=?)",
                        (decision.category, row["category_id"]),
                    ).fetchone()
                    if not found:
                        raise Changed
                    category_id = found["id"]
                if create_rule:
                    key = merchant(row["description"])
                    if not key or not category_id or decision.kind not in (BUY, REFUND):
                        raise ValueError("Для правила нужны описание и категория.")
                    db.execute(
                        """INSERT INTO category_rules(merchant,debit,category_id) VALUES(?,?,?)
                              ON CONFLICT(merchant,debit) DO UPDATE SET category_id=excluded.category_id,enabled=1""",
                        (key, row["amount"] < 0, category_id),
                    )
                db.execute(
                    """UPDATE operations SET kind=?,category_id=?,note=?,by_rule=?,revision=revision+1
                                   WHERE id=?""",
                    (decision.kind, category_id, decision.note, keep_rule, row_id),
                )

    def months(self, account):
        with self.connect() as db:
            return db.execute(
                """SELECT month,count(*) AS n,
                sum(CASE WHEN amount<0 THEN -amount ELSE 0 END) AS debits,
                sum(CASE WHEN amount>0 THEN amount ELSE 0 END) AS credits,
                sum(CASE WHEN kind IN (?,?) THEN -amount ELSE 0 END) AS expenses,
                sum(kind=?) AS pending
                FROM ledger WHERE account=? GROUP BY month ORDER BY month DESC""",
                (BUY, REFUND, UNKNOWN, account),
            ).fetchall()
