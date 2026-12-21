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