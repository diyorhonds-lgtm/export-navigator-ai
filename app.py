import streamlit as st
import pandas as pd
import numpy as np
import requests
import json
import os

st.set_page_config(
    page_title="EXPORT NAVIGATOR AI — Global",
    page_icon="🌍",
    layout="wide"
)

# ---------------------------------------------------------
# 1. СПРАВОЧНИКИ И JSON БАЗА HS (ТН ВЭД) КОДОВ
# ---------------------------------------------------------
HS_JSON_URLS = [
    "hs_codes.json",
    "https://raw.githubusercontent.com/datasets/harmonized-system/main/data/harmonized-system.json",
]

UZ_KEYWORDS = {
    "080620": "Майиз (Қуритилган узум)",
    "081310": "Қуритилган ўрик",
    "081320": "Қуритилган олхўри",
    "080231": "Ёнғоқ (пўстлоқли)",
    "080212": "Бодом мағзи",
    "071320": "Нўхат",
    "071331": "Мош",
    "080810": "Олма",
    "080910": "Ўрик (ҳўл)",
    "080610": "Узум (ҳўл)",
    "520100": "Пахта толаси",
}

UNITS = {
    "кг (kg)": 1.0,
    "тонна (t)": 1000.0,
    "грамм (g)": 0.001,
    "фунт (lb)": 0.453592,
}

@st.cache_data(ttl=86400, show_spinner=False)
def load_hs_from_json():
    items = []
    for src in HS_JSON_URLS:
        try:
            if src.startswith("http"):
                r = requests.get(src, timeout=5)
                if r.status_code != 200:
                    continue
                raw = r.json()
            elif os.path.exists(src):
                with open(src, "r", encoding="utf-8") as f:
                    raw = json.load(f)
            else:
                continue

            for row in raw:
                code = str(row.get("hscode", row.get("code", ""))).strip()
                desc = str(row.get("description", row.get("name", ""))).strip()
                if len(code) == 6 and code.isdigit():
                    uz_name = UZ_KEYWORDS.get(code, "")
                    label = f"{code} — {uz_name + ' / ' if uz_name else ''}{desc[:90]}"
                    items.append({"code": code, "label": label, "name": uz_name or desc[:60]})
            if items:
                break
        except Exception:
            continue

    if not items:
        for code, uz_name in UZ_KEYWORDS.items():
            items.append({"code": code, "label": f"{code} — {uz_name}", "name": uz_name})
    return items

# ---------------------------------------------------------
# 2. ВАЛЮТА КУРСИ (ЎзР МБ Очиқ API)
# ---------------------------------------------------------
@st.cache_data(ttl=3600, show_spinner=False)
def get_usd_rate(currency: str) -> float:
    if currency == "USD":
        return 1.0
    fallback = {"UZS": 12900.0, "EUR": 0.92, "RUB": 95.0, "GBP": 0.79}
    try:
        r = requests.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/", timeout=4)
        if r.status_code == 200:
            rates = {item["Ccy"]: float(item["Rate"]) for item in r.json()}
            usd_uzs = rates.get("USD", 12900.0)
            if currency == "UZS":
                return usd_uzs