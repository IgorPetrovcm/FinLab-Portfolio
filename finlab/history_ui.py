import hashlib

import streamlit as st

from finlab.history import merchant
from finlab.importing import BUY, REFUND, UNKNOWN, Decision
from finlab.report import NO_CATEGORY


def describe(vote):
    if not vote:
        return ""
    source = "похожие" if vote.similar else "совпадения"
    return f"{vote.value} · {source} {vote.count}/{vote.total}"


def proposal_text(row, proposal):
    parts = []
    if proposal.kind:
        parts.append(describe(proposal.kind))
    effective = proposal.kind.value if proposal.kind else row["kind"]
    if effective in (BUY, REFUND, UNKNOWN) and proposal.category:
        parts.append(describe(proposal.category))
    return " • ".join(parts)


def set_choice(key, value):
    st.session_state[key] = value


def show_kind(row, proposal, kind):
    if not proposal.kind:
        return
    vote = proposal.kind
    st.text("История этого счёта: " + describe(vote))
    if kind != vote.value:
        st.button(
            "Подставить вид",
            key="use_kind",
            on_click=set_choice,
            args=(f"pdf_kind_{row['id']}", vote.value),
        )


def show_category(row, proposal, category):
    if not proposal.category:
        return
    vote = proposal.category
    st.text("История всех счетов: " + describe(vote))
    if category != vote.value:
        st.button(
            "Подставить из истории",
            key="use_category",
            on_click=set_choice,
            args=(f"pdf_group_{row['id']}", vote.value),
        )


def rule_option(db, row, category, active):
    key = merchant(row["description"])
    if category not in active or not key:
        return False
    debit = row["amount"] < 0
    existing = next(
        (r for r in db.rules() if r["merchant"] == key and r["debit"] == debit), None
    )
    if existing and existing["enabled"] and existing["category_id"] == active[category]:
        st.caption("Правило для этой категории уже действует.")
        return False
    direction = "списаний" if debit else "поступлений"
    title = "Заменить правило" if existing else "Создать правило"
    checked = st.checkbox(
        title + " при сохранении",
        key=f"rule_{row['id']}_{active[category]}_{row['revision']}",
    )
    if checked:
        st.text(f"Для новых {direction} на всех счетах: «{key}» → {category}")
        st.caption(
            "Вид операции по-прежнему нужно подтвердить. Старые операции не изменятся."
        )
    return checked


def manage_rules(db, entries):
    rules = db.rules()
    st.subheader("Правила для новых операций")
    st.caption(
        "Создайте правило в карточке покупки или возврата. Оно задаёт категорию при следующем импорте на любом счёте. Вид операции всегда требует подтверждения."
    )
    if not rules:
        return
    options = {c["name"]: c["id"] for c in entries if not c["archived"]}
    for r in rules:
        direction = "Списание" if r["debit"] else "Поступление"
        with st.container(border=True):
            st.text(f"{direction} · {r['merchant']} → {r['name']}")
            if r["archived"]:
                st.caption("Не применяется, пока категория в архиве.")
            if not r["enabled"]:
                st.caption("Правило выключено.")
            rid = r["id"]
            if options:
                names = list(options)
                name = st.selectbox(
                    "Категория правила",
                    names,
                    index=names.index(r["name"]) if r["name"] in names else 0,
                    key=f"rule_name_{rid}",
                )
            a, b, c = st.columns(3)
            if a.button(
                "Изменить категорию", key=f"replace_rule_{rid}", disabled=not options
            ):
                db.change_rule(rid, category_id=options[name])
                st.rerun()
            if b.button(
                "Отключить" if r["enabled"] else "Включить", key=f"toggle_rule_{rid}"
            ):
                db.change_rule(rid, enabled=not r["enabled"])
                st.rerun()
            if c.button("Удалить правило", key=f"remove_rule_{rid}"):
                db.change_rule(rid, remove=True)
                st.rerun()


def batch_review(db, account, rows, proposals, rub):
    changes = {}
    labels = {}
    for row in rows:
        rid = row["id"]
        prop = proposals[rid]
        kind = prop.kind.value if prop.kind else row["kind"]
        if kind == UNKNOWN or (not prop.kind and not prop.category):
            continue
        group = row["category"]
        if kind in (BUY, REFUND) and prop.category:
            group = prop.category.value
        if kind not in (BUY, REFUND):
            group = NO_CATEGORY
        changes[rid] = (rid, row["revision"], Decision(kind, group, row["note"]))
        labels[rid] = (
            f"№ {rid} · {row['day']} · {rub(row['amount'])} · {row['description']} → {kind}"
        )
        if kind in (BUY, REFUND):
            labels[rid] += f" / {group}"
    if not changes:
        return
    with st.expander(f"Подтвердить подсказки из истории · {len(changes)}"):
        st.caption(
            "Проверьте вид и категорию. Выбранные строки сразу попадут в расчёт. Для изменения отдельного предложения откройте карточку."
        )
        signature = hashlib.sha256(repr(changes).encode()).hexdigest()
        selected = st.multiselect(
            "Какие операции подтвердить?",
            list(changes),
            format_func=labels.get,
            key=f"pdf_bulk_{signature}",
        )
        if st.button(
            f"Подтвердить выбранные ({len(selected)})",
            key="pdf_bulk_confirm",
            disabled=not selected,
        ):
            db.edit_many(account, [changes[i] for i in selected])
            for rid in selected:
                for field in ("kind", "group", "note"):
                    st.session_state.pop(f"pdf_{field}_{rid}", None)
            st.session_state.notice = f"Подтверждено операций: {len(selected)}."
            st.rerun()
