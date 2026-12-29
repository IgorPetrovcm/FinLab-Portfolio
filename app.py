"""Streamlit entry point. Run from the repository root."""

from finlab.layout import navigation, rub


def main():
    mode = navigation()
    if mode == "Категории":
        from finlab.category_ui import catalog

        catalog()
    elif mode == "Моя выписка":
        from finlab.statement_ui import show_statement

        show_statement(rub)
    else:
        from finlab.demo_ui import show_demo

        show_demo()


if __name__ == "__main__":
    main()
