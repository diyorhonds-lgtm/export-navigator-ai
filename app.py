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
            if currency in rates:
                return usd_uzs / rates[currency]
    except Exception:
        pass
    return fallback.get(currency, 1.0)

# ---------------------------------------------------------
# 3. БУТУН ДУНЁ ДАВЛАТЛАРИ (World Bank API)
# ---------------------------------------------------------
@st.cache_data(ttl=86400, show_spinner=False)
def fetch_world_bank_indicator(indicator: str, year: str = "2023"):
    url = f"https://api.worldbank.org/v2/country/all/indicator/{indicator}?format=json&per_page=300&date={year}"
    try:
        r = requests.get(url, timeout=8)
        if r.status_code == 200:
            payload = r.json()
            if isinstance(payload, list) and len(payload) > 1 and payload[1]:
                result = {}
                for row in payload[1]:
                    iso3 = row.get("countryiso3code")
                    val = row.get("value")
                    name = row.get("country", {}).get("value")
                    if iso3 and val is not None:
                        result[iso3] = {"name": name, "value": float(val)}
                return result
    except Exception:
        pass
    return {}

@st.cache_data(ttl=86400, show_spinner=False)
def load_global_countries():
    gdp = fetch_world_bank_indicator("NY.GDP.MKTP.CD", "2023")
    gdppc = fetch_world_bank_indicator("NY.GDP.PCAP.CD", "2023")
    growth = fetch_world_bank_indicator("NY.GDP.MKTP.KD.ZG", "2023")
    lpi = fetch_world_bank_indicator("LP.LPI.OVRL.XQ", "2023")

    skip_prefixes = ("X", "Z", "WLD", "EAS", "ECS", "LCN", "MEA", "NAC", "SAS", "SSF", "OED", "EMU", "EUU")

    rows = []
    for iso3, info in gdp.items():
        if len(iso3) != 3 or iso3 in ("UZB",) or iso3.startswith(skip_prefixes):
            continue
        rows.append({
            "ISO3": iso3,
            "Mamlakat": info["name"],
            "GDP_bln_USD": round(info["value"] / 1e9, 2),
            "GDP_per_capita": round(gdppc.get(iso3, {}).get("value", 0.0), 0),
            "GDP_Growth_pct": round(growth.get(iso3, {}).get("value", 2.0), 2),
            "LPI": round(lpi.get(iso3, {}).get("value", 2.8), 2),
        })
    df = pd.DataFrame(rows)
    if not df.empty:
        df = df[df["GDP_bln_USD"] > 1.0].reset_index(drop=True)
    return df

# ---------------------------------------------------------
# 4. UN COMTRADE API (ихтиёрий)
# ---------------------------------------------------------
def fetch_comtrade_world_imports(hs_code: str, api_key: str, year: str = "2023"):
    if not api_key:
        return {}
    url = "https://comtradeapi.un.org/data/v1/get/C/A/HS"
    params = {"cmdCode": hs_code, "flowCode": "M", "partnerCode": "0", "period": year}
    headers = {"Ocp-Apim-Subscription-Key": api_key}
    try:
        r = requests.get(url, params=params, headers=headers, timeout=10)
        if r.status_code == 200:
            data = r.json().get("data", [])
            imports = {}
            for row in data:
                iso3 = row.get("reporterISO")
                val = row.get("primaryValue")
                if iso3 and val:
                    imports[iso3] = imports.get(iso3, 0.0) + float(val)
            return imports
    except Exception:
        pass
    return {}

# ---------------------------------------------------------
# 5. СЕРТИФИКАТ ВА TOPSIS
# ---------------------------------------------------------
def analyze_certificates(cert_text: str):
    t = cert_text.lower().strip()
    found, eu_bonus, halal_bonus = [], 0.0, 0.0
    if not t:
        return (
            "Сертификат киритилмади. Балл пасайтирилмайди — аммо BRCGS, ISO 22000, "
            "GlobalG.A.P. Европа/UK бозорларида, Halal эса Ислом мамлакатларида устунлик беради.",
            found, 0.0, 0.0
        )
    if any(k in t for k in ["brc", "brcgs", "eurofins"]):
        found.append("BRCGS (ЕИ, UK, АҚШ учун юқори устунлик)")
        eu_bonus += 0.08
    if any(k in t for k in ["iso", "22000", "haccp"]):
        found.append("ISO 22000 / HACCP (глобал хавфсизлик стандарти)")
        eu_bonus += 0.05
    if any(k in t for k in ["halal", "ҳалол", "халол"]):
        found.append("Halal (Туркия, Яқин Шарқ ва Осиё бозорлари)")
        halal_bonus += 0.08
    if any(k in t for k in ["organic", "органик", "bio"]):
        found.append("Organic (премиум сегмент)")
        eu_bonus += 0.06
    msg = "Аниқланган сертификатлар: " + "; ".join(found) if found else f"«{cert_text}» бўйича қўшимча текширув керак."
    return msg, found, eu_bonus, halal_bonus

def run_global_topsis(df: pd.DataFrame, weights: dict, eu_bonus: float, halal_bonus: float, has_real_import: bool):
    d = df.copy()
    def norm(s):
        return (s - s.min()) / (s.max() - s.min() + 1e-9)

    d["Iqtisodiy"] = 0.5 * norm(np.log1p(d["GDP_bln_USD"])) + 0.5 * norm(np.log1p(d["GDP_per_capita"]))
    if has_real_import:
        d["Talab"] = norm(np.log1p(d["Import_USD"]))
    else:
        d["Talab"] = 0.6 * norm(np.log1p(d["GDP_bln_USD"])) + 0.4 * norm(d["GDP_Growth_pct"])
    d["Logistika"] = norm(d["LPI"])

    eu_codes = {"DEU", "NLD", "GBR", "POL", "FRA", "ITA", "ESP", "BEL", "SWE", "AUT", "CHE"}
    halal_codes = {"TUR", "ARE", "SAU", "MYS", "IDN", "KAZ", "EGY", "PAK", "QAT"}

    d["Sertifikat_Moslik"] = 0.5
    d.loc[d["ISO3"].isin(eu_codes), "Sertifikat_Moslik"] += eu_bonus
    d.loc[d["ISO3"].isin(halal_codes), "Sertifikat_Moslik"] += halal_bonus
    d["Sertifikat_Moslik"] = d["Sertifikat_Moslik"].clip(0, 1)

    cols = ["Iqtisodiy", "Talab", "Logistika", "Sertifikat_Moslik"]
    w = np.array([weights[c] for c in cols])
    M = d[cols].values * w

    best = M.max(axis=0)
    worst = M.min(axis=0)
    db = np.sqrt(((M - best) ** 2).sum(axis=1))
    dw = np.sqrt(((M - worst) ** 2).sum(axis=1))

    d["TOPSIS_Ball"] = np.round(dw / (db + dw + 1e-9), 3)
    d = d.sort_values("TOPSIS_Ball", ascending=False).reset_index(drop=True)
    d.insert(0, "№", range(1, len(d) + 1))
    return d

# ---------------------------------------------------------
# 6. ИНТЕРФЕЙС (UI)
# ---------------------------------------------------------
st.title("🌍 EXPORT NAVIGATOR AI — ГЛОБАЛ")
st.caption("Ўзбекистон учун бутун дунё (20