import hashlib
import sqlite3
from collections import Counter
from datetime import date

import streamlit as st

from finlab.category_ui import hint
from finlab.history import History
from finlab.history_ui import (
    batch_review,
    proposal_text,
    rule_option,
    show_category,
    show_kind,
)
from finlab.importing import BUY, REFUND, UNKNOWN, Decision, kinds, read_statement
from finlab.report import NO_CATEGORY
from finlab.statement import totals
from finlab.storage import Changed, Ledger, find_matches, prepare


def clear_statement():
    for key in list(st.session_state):
        if key.startswith("pdf_"):
            del st.session_state[key]


def upload(db, account):
    st.subheader("Выписка по рублёвому счёту")
    st.write(
        "Выберите текстовый PDF. Для проверки сканов и защищённых файлов этот режим не подходит."
    )
    with st.form("pdf_form", clear_on_submit=True):
        file = st.file_uploader(
            "Файл выписки", type="pdf", max_upload_size=30, key="pdf_file"
        )
        pressed = st.form_submit_button("Разобрать PDF", type="primary")
    if not pressed:
        return
    if file is None:
        st.warning("Выберите PDF.")
        return
    content = file.getvalue()
    digest = hashlib.sha256(content).hexdigest()
    if db.imported(account, digest):
        st.info(
            "Эта выписка уже загружена на выбранный счёт. Операции и ваши правки остались без изменений."
        )
        return
    try:
        with st.spinner("Читаем страницы…"):
            preview = read_statement(content)
    except Exception:  # noqa: BLE001 — не выводим содержимое исключений парсера
        st.error(
            "Не удалось прочитать PDF. Проверьте файл в отдельном инструменте inspect_pdf.cmd."
        )
        return
    if not any(r.date for r in preview.rows):
        st.error(
            "Не нашли операций. Проверьте текстовый слой и расположение колонок в inspect_pdf.cmd."
        )
        return
    st.session_state.pdf_preview = preview
    st.session_state.pdf_account = account
    st.session_state.pdf_digest = digest
    st.rerun()


def review(db, account, preview, rub):
    st.subheader("Проверка перед импортом")
    rows = preview.rows
    unsigned = any(r.unsigned and not r.issue for r in rows)
    agreed = unsigned and st.checkbox(
        "В выписке суммы без знака — списания", key="pdf_sign"
    )
    debit, credit, n = totals(rows, agreed)
    st.write(f"Страниц: {preview.pages}　·　Строк для импорта: {n} из {len(rows)}")
    if unsigned and not agreed:
        st.info(
            "Сравните известную покупку и зачисление в оригинале. До подтверждения знака суммы без него не учитываются."
        )
    else:
        st.write(f"Списания: **{rub(debit)}**　·　Поступления: **{rub(credit)}**")
    for message in preview.warnings:
        st.warning(message)
    issues = [r for r in rows if r.issue]
    if issues:
        st.warning(
            "Эти строки не войдут в расчёт. Проверьте, нет ли среди них операций."
        )
        st.dataframe(
            [
                {
                    "Стр.": r.page,
                    "Причина": r.issue,
                    "Дата": r.date,
                    "Текст": r.description,
                    "Сумма": r.amount,
                }
                for r in issues
            ],
            hide_index=True,
            width="stretch",
        )
    st.dataframe(
        [
            {
                "Стр.": r.page,
                "Дата": r.date,
                "Время": r.time,
                "Сумма": r.amount,
                "Остаток": r.balance,
                "Категория банка": r.category,
                "Описание": r.description,
                "Вторая дата": r.second_date,
                "Код": r.code,
            }
            for r in rows
            if not r.issue
        ],
        hide_index=True,
        width="stretch",
        height=320,
    )
    if not n:
        st.warning("Пока нет полных операций с известным знаком.")
        return
    allow = True
    if issues or preview.warnings:
        allow = st.checkbox(
            "Я проверил предупреждения. Продолжить только с полными строками.",
            key="pdf_partial",
        )
    ready = not unsigned or agreed
    skip = set()
    if ready:
        incoming = prepare(rows, agreed)
        saved = db.rows(account)
        matches = find_matches(saved, incoming)
        if matches.identical or matches.possible:
            skip, checked = review_matches(incoming, saved, matches, rub)
            allow = allow and checked
        st.caption(
            f"Будет добавлено: {n - len(skip)}　·　Пропущено совпадений: {len(skip)}"
        )
    if st.button(
        "Подтвердить импорт",
        type="primary",
        key="pdf_confirm",
        disabled=not ready or not allow,
    ):
        added = db.save(
            account, st.session_state.pdf_digest, preview, agreed, matches, skip
        )
        clear_statement()
        st.session_state.notice = (
            f"Сохранено операций: {added}. Пропущено совпадений: {len(skip)}."
            if added
            else "Новых операций нет. Сохранённые данные не изменились."
        )
        st.rerun()


def review_matches(incoming, saved, matches, rub):
    st.subheader("Сравните со старыми операциями")
    st.write(
        "Полные совпадения отмечены для пропуска. Если совпали только дата, время и сумма, сравните код, описание и остаток. Снимите отметку, чтобы добавить отдельную покупку."
    )
    previous = {r["id"]: r for r in saved}
    checks = []
    for r in incoming:
        pos = r["position"]
        exact = pos in matches.identical
        ids = [matches.identical[pos]] if exact else matches.possible.get(pos, [])
        if not ids:
            continue
        checks.append(
            {
                "Пропустить": exact,
                "Строка": pos,
                "Совпадение": "Полное" if exact else "Возможное",
                "Дата": r["day"],
                "Время": r["clock"],
                "Сумма": rub(r["amount"]),
                "В файле": f"{r['code']} · {rub(r['balance'])} · {r['description']}",
                "В базе": " / ".join(
                    f"№ {i} · {previous[i]['code']} · {rub(previous[i]['balance'])} · {previous[i]['description']}"
                    for i in ids
                ),
            }
        )
    edited = st.data_editor(
        checks,
        hide_index=True,
        width="stretch",
        disabled=list(checks[0])[1:],
        key="pdf_matches",
    )
    skip = {r["Строка"] for r in edited if r["Пропустить"]}
    return skip, st.checkbox("Проверил совпадения", key="pdf_checked")


MONTHS = [
    "Январь",
    "Февраль",
    "Март",
    "Апрель",
    "Май",
    "Июнь",
    "Июль",
    "Август",
    "Сентябрь",
    "Октябрь",
    "Ноябрь",
    "Декабрь",
]
ALL = "Все месяцы"


def month_name(value):
    if value == ALL:
        return ALL
    year, m = value.split("-")
    return f"{MONTHS[int(m) - 1]} {year}"


def monthly_overview(months, rub):
    st.subheader("По месяцам")
    st.caption(
        "Выберите месяц по дате операции. В неполных месяцах учтены только загруженные дни."
    )
    metric = st.radio(
        "Что сравнить",
        ["Списания", "Расходы по разбору"],
        horizontal=True,
        label_visibility="collapsed",
        key="pdf_compare",
    )
    field = "expenses" if metric.startswith("Расходы") else "debits"
    if field == "debits":
        st.caption(
            "Все списания со счёта, включая переводы. Чтобы сравнить покупки за вычетом возвратов, выберите «Расходы по разбору»."
        )
    else:
        st.caption(
            "Учитываются только отмеченные покупки и возвраты. Длина полосы показывает величину суммы без знака."
        )
    maximum = max(abs(m[field]) for m in months) or 1
    for m in months:
        button, bar, info = st.columns([2, 4, 2], vertical_alignment="center")
        key = m["month"]
        button.button(
            month_name(key),
            key=f"pdf_open_{key}",
            width="stretch",
            type="primary" if st.session_state.get("pdf_month") == key else "secondary",
            on_click=choose_month,
            args=(key,),
        )
        value = m[field]
        unreviewed = field == "expenses" and m["pending"] == m["n"]
        label = "Нет разобранных операций" if unreviewed else rub(value)
        if value < 0:
            label += " · возвраты превышают покупки"
        bar.progress(abs(value) / maximum, text=label)
        info.caption(f"Операций: {m['n']}　·　Уточнить: {m['pending']}")


def choose_month(month):
    st.session_state.pdf_month = month


def edit(db, account, lookup, rub, proposals, decisions):
    row_id = st.selectbox(
        "Номер операции",
        list(lookup),
        format_func=lambda x: f"№ {x}",
        key="pdf_selected",
    )
    row = lookup[row_id]
    proposal = proposals[row_id]
    st.caption(
        f"Импорт № {row['import_id']} · Стр. {row['page']} · {date.fromisoformat(row['day']):%d.%m.%Y} {row['clock']}"
    )
    st.subheader(rub(row["amount"]))
    st.text(row["description"])
    st.text("Категория банка: " + row["bank_category"])
    if row["by_rule"]:
        st.text("По вашему правилу: " + row["category"])
    options = kinds(row["amount"])
    kind = st.selectbox(
        "Вид операции",
        options,
        index=options.index(row["kind"]),
        key=f"pdf_kind_{row_id}",
    )
    category = NO_CATEGORY
    show_kind(row, proposal, kind)
    create_rule = False
    if kind in (BUY, REFUND):
        active = {c["name"]: c["id"] for c in db.categories() if not c["archived"]}
        choices = [NO_CATEGORY, *active]
        if row["category"] not in choices:
            choices.append(row["category"])
            st.caption("Текущая категория в архиве. Её можно сохранить или заменить.")
        category = st.selectbox(
            "Моя категория",
            choices,
            index=choices.index(row["category"]),
            key=f"pdf_group_{row_id}",
        )
        show_category(row, proposal, category)
    note = st.text_input("Комментарий", value=row["note"], key=f"pdf_note_{row_id}")
    if kind in (BUY, REFUND):
        hint(
            row["description"],
            row["bank_category"],
            note,
            active,
            f"pdf_group_{row_id}",
            db=db,
            row_id=row_id,
            examples=decisions.examples,
        )
        create_rule = rule_option(db, row, category, active)

    def save():
        try:
            db.edit(
                account,
                row_id,
                row["revision"],
                Decision(kind, category, st.session_state[f"pdf_note_{row_id}"]),
                create_rule=create_rule,
            )
            st.session_state.notice = f"Операция № {row_id} сохранена." + (
                " Правило включено." if create_rule else ""
            )
        except Changed:
            clear_statement()
            st.session_state.notice = "Операция была изменена в другой вкладке. Загружена актуальная версия, повторите правку."
        except sqlite3.Error:
            st.session_state.save_error = True

    st.button(
        "Сохранить", type="primary", width="stretch", key="pdf_apply", on_click=save
    )


def workspace(db, account, history, rub):
    months = db.months(account)
    if not months:
        return
    monthly_overview(months, rub)
    filters = [ALL, *[m["month"] for m in months]]
    if st.session_state.get("pdf_month") not in filters:
        choose_month(ALL)
    period = st.selectbox("Период", filters, format_func=month_name, key="pdf_month")
    rows = db.rows(account, None if period == ALL else period)
    if not rows:
        return
    groups = Counter()
    for row in rows:
        if row["kind"] in (BUY, REFUND):
            groups[row["category"]] -= row["amount"]
    pending = sum(r["kind"] == UNKNOWN for r in rows)
    a, b, c = st.columns(3)
    a.metric("Списано со счёта", rub(-sum(min(0, r["amount"]) for r in rows)))
    b.metric("Поступило", rub(sum(max(0, r["amount"]) for r in rows)))
    c.metric(
        "Покупки за вычетом возвратов",
        rub(sum(groups.values())) if pending < len(rows) else "—",
    )
    batches = {r["import_id"] for r in rows}
    if any(h["id"] in batches and (h["excluded"] or h["warnings"]) for h in history):
        st.warning(
            "В периоде есть импорт с предупреждениями. Подробности в истории загрузок."
        )
    st.caption(
        f"Всего операций — {len(rows)}　·　Осталось уточнить вид — {pending}　·　В расходы входят только подтверждённые покупки и возвраты."
    )
    decisions = History(db, account)
    proposals = {r["id"]: decisions.propose(r) for r in rows}
    batch_review(db, account, rows, proposals, rub)
    table, card = st.columns([2, 1], gap="medium")
    lookup = {r["id"]: r for r in rows}
    if st.session_state.get("pdf_selected") not in lookup:
        st.session_state.pdf_selected = rows[0]["id"]
    with table:
        title, details = st.columns([3, 2], vertical_alignment="center")
        title.subheader("Операции")
        extended = details.toggle("Все столбцы", key="pdf_details")
        st.caption("Выберите строку, чтобы открыть карточку операции.")
        table_key = f"pdf_table_{period}_{history[0]['id']}"

        def select_row():
            idx = st.session_state[table_key].selection.rows
            if idx:
                st.session_state.pdf_selected = rows[idx[0]]["id"]

        records = [
            {
                "№": r["id"],
                "Дата": date.fromisoformat(r["day"]).strftime("%d.%m.%Y"),
                "Сумма": rub(r["amount"]),
                "Описание": r["description"],
                "Вид": r["kind"],
                "История": proposal_text(r, proposals[r["id"]]),
                "Правило": r["category"] if r["by_rule"] else "—",
                "Моя категория": r["category"] if r["kind"] in (BUY, REFUND) else "—",
                "Комментарий": r["note"],
                "Категория банка": r["bank_category"],
                "Стр.": r["page"],
                "Время": r["clock"],
                "Остаток": rub(r["balance"]),
                "Вторая дата": r["second_date"],
                "Код": r["code"],
            }
            for r in rows
        ]
        st.dataframe(
            records,
            column_order=None
            if extended
            else ["№", "Дата", "Описание", "Сумма", "Вид", "Моя категория", "История"],
            hide_index=True,
            width="stretch",
            height=405,
            key=table_key,
            selection_mode="single-row",
            on_select=select_row,
        )
    with card, st.container(border=True):
        st.subheader("Карточка операции")
        edit(db, account, lookup, rub, proposals, decisions)
    if groups:
        st.subheader("Расходы по категориям")
        st.dataframe(
            [{"Категория": k, "Сумма": rub(v)} for k, v in groups.most_common()],
            hide_index=True,
            width="stretch",
        )


def show_statement(rub):
    try:
        show_ledger(Ledger(), rub)
    except Changed:
        st.warning(
            "Список совпадений изменился. Обновите просмотр перед подтверждением."
        )
    except (sqlite3.Error, OSError, OverflowError):
        st.error(
            "Не удалось выполнить операцию с локальной базой. Проверьте доступ к папке FinLab и свободное место."
        )


def show_ledger(db, rub):
    st.title("Моя выписка")
    st.caption(
        "Операции и сохранённые правки остаются в локальной базе SQLite без шифрования. Исходный PDF не сохраняется. Демо ведётся отдельно."
    )
    accounts = db.accounts() or ["Основной"]
    if st.session_state.get("account") not in accounts and st.session_state.get(
        "account"
    ):
        accounts.append(st.session_state.account)
    account = st.selectbox(
        "Счёт · можно ввести новое название без реквизитов",
        accounts,
        key="account",
        accept_new_options=True,
        on_change=clear_statement,
    )
    if not account or not account.strip():
        return
    account = account.strip()
    if st.session_state.get("pdf_account", account) != account:
        clear_statement()
    if st.session_state.pop("save_error", False):
        st.error("Не удалось сохранить правку. Повторите попытку.")
    if message := st.session_state.pop("notice", None):
        st.info(message)
    if "pdf_preview" in st.session_state:
        st.button("Отменить загрузку", on_click=clear_statement, key="pdf_cancel")
        review(db, account, st.session_state.pdf_preview, rub)
        return
    history = db.history(account)
    if not history:
        upload(db, account)
        return
    add, log = st.columns(2)
    with add.expander("Добавить выписку"):
        upload(db, account)
    with log.expander(f"История загрузок · {len(history)}"):
        st.dataframe(
            [
                {
                    "№": h["id"],
                    "Дата загрузки": h["created"],
                    "Страниц": h["pages"],
                    "Добавлено": h["added"],
                    "Пропущено совпадений": h["skipped"],
                    "Исключено строк": h["excluded"],
                    "Предупреждения": h["warnings"],
                }
                for h in history
            ],
            hide_index=True,
            width="stretch",
        )
    workspace(db, account, history, rub)
