import sqlite3
import unicodedata
from contextlib import closing
from uuid import uuid4

from finlab.report import CATEGORIES, NO_CATEGORY


class Changed(Exception):
    """Данные изменились после предпросмотра."""


def migrate(db, path, schema):
    if db.execute("PRAGMA user_version").fetchone()[0] == 3:
        return
    db.execute("BEGIN IMMEDIATE")
    version = db.execute("PRAGMA user_version").fetchone()[0]
    if version == 3:
        return
    if version == 0:
        for sql in schema.split(";"):
            if sql.strip():
                db.execute(sql)
    elif version in (1, 2):
        copy = path.with_name(
            f"{path.stem}.before-v{version + 1}-{uuid4().hex[:8]}.sqlite3"
        )
        with (
            closing(sqlite3.connect(path)) as source,
            closing(sqlite3.connect(copy)) as target,
        ):
            source.backup(target)
    else:
        raise sqlite3.DatabaseError("Unsupported database version")
    if version < 2:
        migrate_v2(db)
    db.execute("""CREATE TABLE category_rules (
        id INTEGER PRIMARY KEY AUTOINCREMENT, merchant TEXT NOT NULL, debit INTEGER NOT NULL,
        category_id INTEGER NOT NULL REFERENCES categories(id),
        enabled INTEGER NOT NULL DEFAULT 1, UNIQUE(merchant, debit))""")
    db.execute("ALTER TABLE operations ADD COLUMN by_rule INTEGER NOT NULL DEFAULT 0")
    db.execute("PRAGMA user_version=3")


def migrate_v2(db):
    db.execute("""CREATE TABLE categories (
        id INTEGER PRIMARY KEY, name TEXT NOT NULL, normalized TEXT NOT NULL UNIQUE,
        archived INTEGER NOT NULL DEFAULT 0 CHECK(archived IN (0,1)))""")
    db.execute(
        "ALTER TABLE operations ADD COLUMN category_id INTEGER REFERENCES categories(id)"
    )
    for name in CATEGORIES:
        if name != NO_CATEGORY:
            db.execute(
                "INSERT INTO categories(name,normalized) VALUES(?,?)",
                (name, name.casefold()),
            )
    for (name,) in db.execute(
        "SELECT DISTINCT category FROM operations WHERE category<>?", (NO_CATEGORY,)
    ).fetchall():
        db.execute(
            "INSERT OR IGNORE INTO categories(name,normalized) VALUES(?,?)",
            (name, name.casefold()),
        )
        db.execute(
            """UPDATE operations SET category_id=(SELECT id FROM categories WHERE normalized=?)
                      WHERE category=?""",
            (name.casefold(), name),
        )
    db.execute("DROP VIEW ledger")
    db.execute("ALTER TABLE operations DROP COLUMN category")
    db.execute("CREATE INDEX operations_category ON operations(category_id)")
    db.execute("""CREATE VIEW ledger AS SELECT o.*, i.account, substr(o.day,1,7) AS month,
                  coalesce(c.name,'Без категории') AS category
                  FROM operations o JOIN imports i ON i.id=o.import_id
                  LEFT JOIN categories c ON c.id=o.category_id""")
    db.execute("""CREATE TABLE suggestions (
        operation_id INTEGER NOT NULL REFERENCES operations(id),
        fingerprint TEXT NOT NULL, category_id INTEGER REFERENCES categories(id),
        model TEXT NOT NULL, created TEXT NOT NULL DEFAULT CURRENT_TIMESTAMP,
        PRIMARY KEY(operation_id,fingerprint))""")
    db.execute("PRAGMA user_version=2")


class Catalog:
    def categories(self):
        with self.connect() as db:
            return db.execute("""SELECT c.id,c.name,c.archived,count(o.id) AS uses
                FROM categories c LEFT JOIN operations o ON o.category_id=c.id
                GROUP BY c.id ORDER BY c.archived,c.id""").fetchall()

    def name_category(self, value, category_id=None):
        name = " ".join(unicodedata.normalize("NFC", value).split())
        if not name or len(name) > 48 or any(not c.isprintable() for c in name):
            raise ValueError("Введите название от 1 до 48 символов.")
        if name.casefold() == NO_CATEGORY.casefold():
            raise ValueError(
                "«Без категории» зарезервировано для покупок без разметки."
            )
        try:
            with self.connect() as db:
                if category_id is None:
                    return db.execute(
                        "INSERT INTO categories(name,normalized) VALUES(?,?)",
                        (name, name.casefold()),
                    ).lastrowid
                if not db.execute(
                    "UPDATE categories SET name=?,normalized=? WHERE id=?",
                    (name, name.casefold(), category_id),
                ).rowcount:
                    raise Changed
                return category_id
        except sqlite3.IntegrityError as e:
            raise ValueError("Такое название уже есть в справочнике или архиве.") from e

    def archive_category(self, category_id, archived):
        with self.connect() as db:
            if not db.execute(
                "UPDATE categories SET archived=? WHERE id=?",
                (int(archived), category_id),
            ).rowcount:
                raise Changed

    def suggestion(self, row_id, fingerprint):
        with self.connect() as db:
            return db.execute(
                "SELECT category_id,model FROM suggestions WHERE operation_id=? AND fingerprint=?",
                (row_id, fingerprint),
            ).fetchone()

    def remember(self, row_id, fingerprint, category_id, model):
        with self.connect() as db:
            db.execute(
                """INSERT INTO suggestions(operation_id,fingerprint,category_id,model)
                          VALUES(?,?,?,?) ON CONFLICT(operation_id,fingerprint) DO NOTHING""",
                (row_id, fingerprint, category_id, model),
            )
