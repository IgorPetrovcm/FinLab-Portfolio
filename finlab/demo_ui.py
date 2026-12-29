import streamlit as st

from finlab.category_ui import hint
from finlab.layout import rub
from finlab.report import CATEGORIES, NO_CATEGORY, Transfer, report
from finlab.search_ui import demo_search


def filter_by(group):
    st.session_state["filter"] = group


def reset():
    for key in (
        "transfer",
        "category",
        "note",
        "filter",
        "demo_suggestions",
        "semantic_query",
        "semantic_demo",
    ):
        st.session_state.pop(key, None)


def summary_html(data, pending, deduct, transfer_amount):
    title = "Предварительные расходы" if pending else "Расходы за месяц"
    parts = [f"Списания {rub(data['debits'])}"]
    if deduct:
        parts.append(f"перевод {rub(transfer_amount)}")
    parts.append(f"возврат {rub(data['refunds'])}")
    if pending:
        tip = (
            "Уточните перевод № 6. Если это оплата услуги, расходы вырастут на 5 000 ₽."
        )
    elif deduct:
        tip = "Перевод между своими счетами исключён из расходов."
    else:
        tip = "Оплата услуги переводом учтена в расходах."
    return f"""
    <section class="fl-summary">
      <div class="fl-total"><small>{title}</small><strong>{rub(data["expenses"])}</strong></div>
      <div class="fl-calc"><small>Расчёт за месяц</small><b>{" − ".join(parts)}</b><small>{tip}</small></div>
    </section>
    """


def show_demo():
    heading, action = st.columns([4, 1], vertical_alignment="center")
    heading.title("Расходы за декабрь")
    action.button("Сбросить демо", on_click=reset, width="stretch")
    st.caption(
        "Декабрь 2026　·　7 вымышленных операций　·　Изменения сохраняются только в этой сессии"
    )
    summary = st.container()
    left, right = st.columns([3, 2], gap="medium")
    with right, st.container(border=True):
        st.subheader("Уточнить операции")
        with st.container(height=325, border=False):
            st.markdown("**№ 6 · Перевод　−5 000 ₽**")
            st.caption("12 декабря · Влияет на сумму расходов")
            choice = st.selectbox(
                "Куда ушли деньги?", [x.value for x in Transfer], key="transfer"
            )
            if choice == Transfer.OWN:
                st.write("Деньги остались у вас. Перевод исключён из расходов.")
            elif choice == Transfer.PAYMENT:
                st.write("Добавили 5 000 ₽ в категорию «Услуги».")
            st.divider()
            st.markdown("**№ 7 · Маркетплейс　−900 ₽**")
            st.caption("16 декабря · Влияет только на распределение по категориям")
            category = st.selectbox("Категория покупки", CATEGORIES, key="category")
            st.text_input(
                "Комментарий к покупке",
                placeholder="Например, купил лекарства",
                key="note",
            )
            hint(
                "Маркетплейс",
                "Покупки",
                st.session_state.note,
                {name: i for i, name in enumerate(CATEGORIES) if name != NO_CATEGORY},
                "category",
            )
            st.write(f"900 ₽ уже учтены в расходах. Сейчас они в группе «{category}».")
        st.caption("Прокрутите вниз к покупке № 7. Итоги обновляются сразу.")

    data = report(Transfer(choice), category)
    groups = data["categories"]
    total = data["expenses"]
    pending = data["pending"]
    transfer_amount = -next(row["amount"] for row in data["rows"] if row["id"] == 6)
    deduct = choice != Transfer.PAYMENT
    summary.markdown(
        summary_html(data, pending, deduct, transfer_amount), unsafe_allow_html=True
    )

    if st.session_state.get("filter") not in groups:
        filter_by("Все операции")

    with left, st.container(border=True):
        st.subheader("Расходы по категориям")
        st.caption(
            f"Доля от {rub(total)}. Выберите категорию, чтобы отфильтровать таблицу ниже."
        )
        for group, value in sorted(groups.items(), key=lambda pair: -pair[1]):
            share = value / total
            details = [r["expense"] for r in data["rows"] if r["category"] == group]
            name, bar = st.columns([2, 3], vertical_alignment="center")
            name.button(
                group,
                key=f"group_{group}",
                on_click=filter_by,
                args=(group,),
                type="primary" if st.session_state["filter"] == group else "secondary",
                width="stretch",
            )
            bar.progress(share, text=f"{rub(value)}　·　{share:.1%}".replace(".", ","))
            if len(details) > 1:
                purchases = " + ".join(rub(v) for v in details if v >= 0)
                refunds = "".join(f" − {rub(-v)} возврата" for v in details if v < 0)
                st.caption(f"{purchases}{refunds} = {rub(value)}")
            elif group == NO_CATEGORY:
                st.caption(
                    "Покупка № 7 уже входит в итог. Выберите для неё категорию в блоке уточнений."
                )

    title, selector = st.columns([2, 1], vertical_alignment="center")
    title.subheader("Операции")
    selected = selector.selectbox(
        "Показать категорию",
        ["Все операции", *groups],
        key="filter",
        label_visibility="collapsed",
    )
    visible = [
        r
        for r in data["rows"]
        if selected == "Все операции" or r["category"] == selected
    ]
    if selected != "Все операции":
        st.write(
            f"**{selected} · {rub(groups[selected])}**　·　Показано операций: {len(visible)} из {len(data['rows'])}"
        )
    st.dataframe(
        [
            {
                "№": r["id"],
                "Дата": f"{r['day']:02}.12",
                "Описание": r["title"],
                "Вид": r["kind"],
                "Категория": r["category"] or "—",
                "Сумма": ("+" if r["amount"] > 0 else "") + rub(r["amount"]),
                "Комментарий": st.session_state.note if r["id"] == 7 else "",
            }
            for r in visible
        ],
        hide_index=True,
        width="stretch",
    )
    st.caption(
        "Минус — деньги ушли со счёта, плюс — поступили. Фильтр меняет только таблицу."
    )
    demo_search()
