import sqlite3

import streamlit as st

from finlab import assistant
from finlab.context import personalize
from finlab.history_ui import manage_rules
from finlab.search_ui import personal_search
from finlab.storage import Changed, Ledger


def catalog():
    st.title("Категории")
    st.caption(
        "Общий справочник для всех ваших счетов на этом компьютере. В демо используется отдельный учебный список."
    )
    try:
        db = Ledger()
        entries = db.categories()
        if msg := st.session_state.pop("catalog_notice", None):
            st.success(msg)
        with st.form("create_category", clear_on_submit=True):
            field, button = st.columns([3, 1], vertical_alignment="bottom")
            value = field.text_input(
                "Новая категория",
                placeholder="Например, Спорт",
                max_chars=48,
                key="catalog_new",
            )
            if button.form_submit_button("Добавить", type="primary", width="stretch"):
                db.name_category(value)
                st.session_state.catalog_notice = (
                    "Категория добавлена. Она уже доступна в карточке операции."
                )
                st.rerun()
        if not entries:
            return
        left, right = st.columns([5, 4])
        left.dataframe(
            [
                {
                    "Категория": r["name"],
                    "Операций": r["uses"],
                    "Статус": "Архив" if r["archived"] else "Активна",
                }
                for r in entries
            ],
            hide_index=True,
            width="stretch",
        )
        with right, st.container(border=True):
            names = {r["name"]: r for r in entries}
            selected = st.selectbox(
                "Изменить категорию", list(names), key="catalog_selected"
            )
            item = names[selected]
            with st.form(f"rename_{item['id']}"):
                new = st.text_input(
                    "Название",
                    value=selected,
                    max_chars=48,
                    key=f"catalog_rename_{item['id']}",
                )
                if st.form_submit_button("Переименовать"):
                    db.name_category(new, item["id"])
                    st.session_state.catalog_notice = (
                        "Название обновлено во всех связанных операциях."
                    )
                    st.rerun()
            st.caption(
                "Архивные категории остаются в истории и отчётах. Они скрыты для новых покупок и подсказок ИИ."
            )
            if st.button(
                "Восстановить" if item["archived"] else "В архив", key="catalog_archive"
            ):
                db.archive_category(item["id"], not item["archived"])
                st.session_state.catalog_notice = (
                    "Категория восстановлена."
                    if item["archived"]
                    else "Категория перенесена в архив."
                )
                st.rerun()
        manage_rules(db, entries)
    except ValueError as exc:
        st.warning(str(exc))
    except (sqlite3.Error, OSError, Changed):
        st.error(
            "Справочник недоступен. Обновите страницу и проверьте доступ к локальной базе."
        )


def apply_choice(key, name):
    st.session_state[key] = name


def hint(description, bank, note, active, key, *, db=None, row_id=None, examples=None):
    """Запрос по кнопке. Результат не меняет выбранную категорию."""
    data = assistant.payload(description, bank, note, list(active))
    if examples:
        data = personalize(data, examples, row_id, description)
        if data.get("совпадение") not in ("описание", "комментарий") or note.strip():
            data = personal_search(data, examples, row_id, key)
    token = assistant.fingerprint(data)
    if not active:
        st.caption(
            "Добавьте активную категорию в справочник, чтобы получить подсказку."
        )
        return
    names = {cid: name for name, cid in active.items()}
    if "примеры" in data:
        with st.expander(f"Примеры для ИИ · {data['совпадение']}"):
            for item in data["примеры"]:
                st.text(f"{item['описание']} → {item['выбор']} · {item['раз']} раз")
            st.caption(
                "Показано до четырёх примеров из подтверждённых покупок и возвратов на всех счетах."
            )
        if not note.strip() and not data["по истории"]:
            st.info(
                "В похожих операциях категории расходятся. Уточните покупку в комментарии."
            )
            return
    elif db:
        st.caption(
            "Похожих решений нет. ИИ сможет использовать только сведения об этой покупке."
        )
    cached = (
        db.suggestion(row_id, token)
        if db
        else st.session_state.get("demo_suggestions", {}).get(token)
    )
    if cached is None:
        if not st.button(
            "Спросить ИИ" if db else "Предложить категорию",
            key=f"hint_{key}",
            width="stretch",
            help="Локальная Qwen получит сведения о покупке, активные категории и подходящие примеры, если они есть.",
        ):
            return
        try:
            with st.spinner("Проверяем покупку…"):
                value = assistant.suggest(data)
        except assistant.Unavailable as exc:
            st.warning(str(exc))
            return
        cid = active.get(value)
        if db:
            db.remember(row_id, token, cid, assistant.MODEL)
            cached = db.suggestion(row_id, token)
        else:
            cached = {"category_id": cid}
            st.session_state.setdefault("demo_suggestions", {})[token] = cached
    proposed = names.get(cached["category_id"])
    if proposed is None:
        st.info(
            "Что именно вы купили? Уточните комментарий или выберите категорию вручную."
        )
    elif st.session_state.get(key) == proposed:
        st.caption("Выбранная категория совпадает с подсказкой.")
    else:
        st.text("Подсказка: " + proposed)
        st.button(
            "Подставить категорию",
            key=f"accept_{key}",
            on_click=apply_choice,
            args=(key, proposed),
            width="stretch",
        )
        if db:
            st.caption("Для записи в отчёт нажмите «Сохранить».")
