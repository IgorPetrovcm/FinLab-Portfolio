import hashlib

import streamlit as st

from finlab import semantic
from finlab.history import merchant

DEMO = {
    1: ("Лекарства из аптеки", "", "", "Здоровье"),
    2: ("Поездка на метро", "", "", "Транспорт"),
    3: ("Ужин в ресторане", "", "", "Кафе"),
    4: ("Продукты из магазина", "", "", "Продукты"),
}


def lookup(query, examples, row_id, active, key):
    if not semantic.available():
        st.caption(
            "Чтобы включить поиск по смыслу, запустите setup_search.cmd из папки проекта."
        )
        return []
    # Не переносим результаты между операциями или после правок истории.
    signature = hashlib.sha256(
        repr((query, examples, row_id, tuple(active))).encode()
    ).digest()
    state = f"semantic_{key}"
    if st.button("Найти по смыслу", key=f"find_{key}", disabled=not query.strip()):
        try:
            with st.spinner("Сравниваем покупки на этом компьютере…"):
                hits = semantic.search(query, examples, row_id, active)
            st.session_state[state] = signature, hits
        except Exception:  # noqa: BLE001 — изолируем сбои необязательных нативных библиотек.
            # Не выводить текст исключения движка, который может содержать входные данные.
            st.session_state.pop(state, None)
            st.warning(
                "Не удалось запустить MiniLM. Проверьте установку через setup_search.cmd."
            )
    previous, hits = st.session_state.get(state, (None, []))
    if previous != signature:
        return []
    if not hits:
        st.info("Близких примеров нет. Попробуйте подробнее описать покупку.")
        return []
    for rid, score in hits[:4]:
        description, _, note, category = examples[rid]
        details = f" · {note}" if note else ""
        st.text(f"{description}{details} → {category}  ·  {score:.2f}")
    st.caption(
        "Число показывает сходство текстов. Чем ближе к 1, тем сильнее сходство."
    )
    return hits


def demo_search():
    with st.expander("Поиск по смыслу · локальная MiniLM"):
        st.caption(
            "Четыре вымышленные покупки. Попробуйте «проезд на автобусе» или «обед в кафе»."
        )
        query = st.text_input("Что купили?", "Купил медикаменты", key="semantic_query")
        lookup(query, DEMO, None, [item[3] for item in DEMO.values()], "demo")


def personal_search(data, examples, row_id, key):
    query = data["комментарий"].strip() or merchant(data["описание"])
    with st.expander("Поиск по смыслу"):
        st.caption(
            "Ищем по комментарию, а если он пуст, по описанию. Найденные примеры получит локальная Qwen по кнопке «Спросить ИИ»."
        )
        hits = lookup(query, examples, row_id, data["категории"], "ledger")
        if not hits:
            return data
        enriched = semantic.enrich(data, examples, hits)
        choice = enriched["по истории"]
        if choice and choice != st.session_state.get(key):
            st.button(
                f"Подставить «{choice}»",
                key="semantic_pick",
                on_click=st.session_state.__setitem__,
                args=(key, choice),
            )
            st.caption("Для записи в отчёт нажмите «Сохранить».")
        return enriched
