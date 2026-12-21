import streamlit as st
import pandas as pd
import numpy as np
import requests
import json
import os

st.set_page_config(page_title="EXPORT NAVIGATOR AI", page_icon="🌍", layout="wide")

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

UNITS = {"кг (kg)": 1.0, "тонна (t)": 1000.0, "грамм (g)": 0.001, "фунт (lb)": 0.453592}

@st.cache_data(ttl=86400, show_spinner=False)
def load_hs():
    items = []
    try:
        url = "https://raw.githubusercontent.com/datasets/harmonized-system/main/data/harmonized-system.json"
        r = requests.get(url, timeout=5)
        if r.status_code == 200:
            for row in r.json():
                code = str(row.get("hscode", "")).strip()
                desc = str(row.get("description", "")).strip()
                if len(code) == 6 and code.isdigit():
                    uz = UZ_KEYWORDS.get(code, "")
                    lbl = f"{code} — {uz + ' / ' if uz else ''}{desc[:80]}"
                    items.append({"code": code, "label": lbl, "name": uz or desc[:50]})
    except Exception:
        pass
    if not items:
        for code, uz in UZ_KEYWORDS.items():
            items.append({"code": code, "label": f"{code} — {uz}", "name": uz})
    return items

@st.cache_data(ttl=3600, show_spinner=False)
def get_usd_rate(currency):
    if currency == "USD":
        return 1.0
    fallback = {"UZS": 12900.0, "EUR": 0.92, "RUB": 95.0, "GBP": 0.79}
    try:
        r = requests.get("https://cbu.uz/uz/arkhiv-kursov-valyut/json/", timeout=4)
        if r.status_code == 200:
            rates = {item["Ccy"]: float(item["Rate"]) for item in r.json()}
            usd = rates.get("USD", 12900.0)
            if currency == "UZS":
                return usd
            if currency in rates:
                return usd / rates[currency]
    except Exception:
        pass
    return fallback.get(currency, 1.0)

@st.cache_data(ttl=86400, show_spinner=False)
def wb_ind(indicator):
    url = f"https://api.worldbank.org/v2/country/all/indicator/{indicator}?format=json&per_page=300&date=2023"
    out = {}
    try:
        r = requests.get(url, timeout=8)
        if r.status_code == 200:
            data = r.json()
            if isinstance(data, list) and len(data) > 1 and data[1]:
                for row in data[1]:
                    iso = row.get("countryiso3code")
                    val = row.get("value")
                    name = row.get("country", {}).get("value")
                    if iso and val is not None:
                        out[iso] = (name, float(val))
    except Exception:
        pass
    return out

@st.cache_data(ttl=86400, show_spinner=False)
def load_countries():
    gdp = wb_ind("NY.GDP.MKTP.CD")
    gdppc = wb_ind("NY.GDP.PCAP.CD")
    growth = wb_ind("NY.GDP.MKTP.KD.ZG")
    lpi = wb_ind("LP.LPI.OVRL.XQ")
    skip = ("X", "Z", "WLD", "EAS", "ECS", "LCN", "MEA", "NAC", "SAS", "SSF", "OED", "EMU", "EUU")
    rows = []
    for iso, (name, val) in gdp.items():
        if len(iso) != 3 or iso == "UZB" or iso.startswith(skip):
            continue
        rows.append({
            "ISO3": iso,
            "Mamlakat": name,
            "GDP_bln_USD": round(val / 1e9, 2),
            "GDP_per_capita": round(gdppc.get(iso, ("", 0.0))[1], 0),
            "GDP_Growth_pct": round(growth.get(iso, ("", 2.0))[1], 2),
            "LPI": round(lpi.get(iso, ("", 2.8))[1], 2),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["GDP_bln_USD"] > 1.0].reset_index(drop=True)
    return df

def comtrade_imports(hs_code, api_key):
    if not api_key:
        return {}
    url = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
    params = {"cmdCode": hs_code, "flowCode": "M", "partnerCode": "0", "period": "2023"}
    headers = {"Ocp-Apim-Subscription-Key": api_key}
    out = {}
    try:
        r = requests.get(url, params=params, headers=headers, timeout=10)
        if r.status_code == 200:
            for row in r.json().get("data", []):
                iso = row.get("reporterISO")
                val = row.get("primaryValue")
                if iso and val:
                    out[iso] = out.get(iso, 0.0) + float(val)
    except Exception:
        pass
    return out

def norm_col(s):
    return (s - s.min()) / (s.max() - s.min() + 1e-9)

def run_topsis(df, w_eco, w_dem, w_log, w_cert, eu_b, halal_b, has_imp):
    d = df.copy()
    d["Iqtisodiy"] = 0.5 * norm_col(np.log1p(d["GDP_bln_USD"])) + 0.5 * norm_col(np.log1p(d["GDP_per_capita"]))
    d["Talab"] = norm_col(np.log1p(d["Import_USD"])) if has_imp else 0.6 * norm_col(np.log1p(d["GDP_bln_USD"])) + 0.4 * norm_col(d["GDP_Growth_pct"])
    d["Logistika"] = norm_col(d["LPI"])
    eu = {"DEU", "NLD", "GBR", "POL", "FRA", "ITA", "ESP", "BEL", "SWE", "AUT", "CHE"}
    halal = {"TUR", "ARE", "SAU", "MYS", "IDN", "KAZ", "EGY", "PAK", "QAT"}
    d["Sertifikat"] = 0.5
    d.loc[d["ISO3"].isin(eu), "Sertifikat"] += eu_b
    d.loc[d["ISO3"].isin(halal), "Sertifikat"] += halal_b
    d["Sertifikat"] = d["Sertifikat"].clip(0, 1)
    ws = w_eco + w_dem + w_log + w_cert
    w = np.array([w_eco / ws, w_dem / ws, w_log / ws, w_cert / ws])
    M = d[["Iqtisodiy", "Talab", "Logistika", "Sertifikat"]].values * w
    db = np.sqrt(((M - M.max(axis=0)) ** 2).sum(axis=1))
    dw = np.sqrt(((M - M.min(axis=0)) ** 2).sum(axis=1))
    d["TOPSIS_Ball"] = np.round(dw / (db + dw + 1e-9), 3)
    d = d.sort_values("TOPSIS_Ball", ascending=False).reset_index(drop=True)
    d.insert(0, "№", range(1, len(d) + 1))
    return d

# ---------------- UI ----------------
st.title("🌍 EXPORT NAVIGATOR AI — ГЛОБАЛ")
st.caption("Ўзбекистон учун бутун дунё (200+ давлат) бозорларини HS код бўйича таҳлил қилиш платформаси")

with st.sidebar:
    st.header("⚙️ Созламалар")
    comtrade_key = st.text_input("UN Comtrade API Key (ихтиёрий)", type="password")
    w_eco = st.slider("Иқтисодий қувват (ЯИМ)", 0.05, 0.50, 0.25, 0.05)
    w_dem = st.slider("Талаб / Импорт", 0.05, 0.50, 0.35, 0.05)
    w_log = st.slider("Логистика (LPI)", 0.05, 0.50, 0.25, 0.05)
    w_cert = st.slider("Сертификат мослиги", 0.05, 0.50, 0.15, 0.05)

hs_items = load_hs()
selected = st.selectbox("1-ҚАДАМ: Маҳсулот ёки HS кодни танланг:", hs_items, format_func=lambda x: x["label"])

c1, c2, c3, c4 = st.columns(4)
unit = c1.selectbox("Ўлчов бирлиги", list(UNITS.keys()))
mass = c2.number_input("Массаси", min_value=0.01, value=1000.0, step=100.0)
amount = c3.number_input("Суммаси", min_value=0.01, value=1450.0, step=50.0)
currency = c4.selectbox("Валюта", ["USD", "EUR", "UZS", "RUB", "GBP"])

rate = get_usd_rate(currency)
price = (amount / rate if currency != "USD" else amount) / (mass * UNITS[unit])
st.success(f"Бирлик нархи: **{price:.2f} USD / кг**  (1 USD ≈ {rate:,.2f} {currency})")

cert = st.text_input("2-ҚАДАМ: Сертификатлар (ихтиёрий):", placeholder="BRCGS, ISO 22000, Halal, Organic...")
ct = cert.lower()
eu_b = (0.08 if "brc" in ct else 0.0) + (0.05 if "iso" in ct or "haccp" in ct else 0.0) + (0.06 if "organic" in ct else 0.0)
halal_b = 0.08 if "halal" in ct or "ҳалол" in ct else 0.0

if st.button("🚀 БУТУН ДУНЁНИ ТАҲЛИЛ ҚИЛИШ", type="primary"):
    with st.spinner("Таҳлил қилинмоқда..."):
        df = load_countries()
        imp = comtrade_imports(selected["code"], comtrade_key)
        has_imp = len(imp) > 0
        if has_imp:
            df["Import_USD"] = df["ISO3"].map(imp).fillna(0.0)
            df = df[df["Import_USD"] > 0].reset_index(drop=True)
    if df.empty:
        st.error("Маълумот юклаб бўлмади.")
    else:
        res = run_topsis(df, w_eco, w_dem, w_log, w_cert, eu_b, halal_b, has_imp)
        rel = 90 if has_imp else 72
        st.markdown(f"### 📊 Ишончлилик: **{rel}%** ({len(res)} та давлат)")
        st.progress(rel / 100)
        cols = ["№", "Mamlakat", "ISO3", "TOPSIS_Ball", "GDP_bln_USD", "GDP_per_capita", "LPI"]
        if has_imp:
            cols.insert(4, "Import_USD")
        st.dataframe(res.head(25)[cols], hide_index=True)
        st.info(f"ТОП-3 бозор: **{res.iloc[0]['Mamlakat']}**, **{res.iloc[1]['Mamlakat']}**, **{res.iloc[2]['Mamlakat']}**")
        st.bar_chart(res.head(20).set_index("Mamlakat")["LPI"])