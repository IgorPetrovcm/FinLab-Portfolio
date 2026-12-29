"""Общее оформление и форматирование денежных сумм."""

import streamlit as st


def rub(amount):
    whole, cents = divmod(abs(amount), 100)
    sign = "−" if amount < 0 else ""
    number = f"{whole:,}".replace(",", " ")
    return f"{sign}{number}" + (f",{cents:02}" if cents else "") + " ₽"


def navigation():
    st.set_page_config(page_title="FinLab · Личные финансы", layout="wide")
    st.markdown(
        """
    <style>
    .block-container {max-width:1260px;padding-top:3.75rem;padding-bottom:3rem}
    .fl-brand {display:flex;align-items:center;gap:10px;font-size:23px;font-weight:750;letter-spacing:-.7px}
    .fl-bars {display:flex;align-items:end;gap:3px;padding:8px;width:34px;height:34px;
      border-radius:10px;background:#087967;box-sizing:border-box}
    .fl-bars i {width:4px;background:white;border-radius:1px;height:100%}
    .fl-bars i:first-child {height:40%}
    .fl-bars i:nth-child(2) {height:70%}
    [data-testid="stMetric"] {border:1px solid #D6E3E3;border-radius:14px;padding:14px 18px}
    [data-testid="stMetricValue"] {font-variant-numeric:tabular-nums}
    .fl-summary {display:flex;align-items:center;flex-wrap:wrap;gap:18px 42px;
      background:#103E44;color:white;padding:22px 26px;border-radius:18px;margin-bottom:16px}
    .fl-total {flex:1 1 210px}
    .fl-total strong {display:block;font-size:2.35rem;letter-spacing:-1px;line-height:1.28}
    .fl-summary small {color:#C1E5DF;font-size:0.91rem}
    .fl-calc {flex:3 1 420px;line-height:1.6}
    .fl-calc b {display:block;font-size:1.06rem;margin:3px 0}
    </style>
    """,
        unsafe_allow_html=True,
    )
    brand, nav = st.columns([1, 3], vertical_alignment="center")
    brand.markdown(
        '<div class="fl-brand"><span class="fl-bars" aria-hidden="true"><i></i><i></i><i></i></span>FinLab</div>',
        unsafe_allow_html=True,
    )
    return nav.radio(
        "Источник",
        ["Демо", "Моя выписка", "Категории"],
        horizontal=True,
        key="source",
        label_visibility="collapsed",
    )
