"""
Nazwy miast i regiony świata dla dowolnego kodu IATA.

Dane miast pobieramy z darmowego API danych Travelpayouts (bez tokena) i zapisujemy
w pliku cities_cache.json, żeby nie pobierać ich przy każdym uruchomieniu.
"""

import json
import time
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
CACHE = BASE / "cities_cache.json"
CACHE_MAX_AGE_DAYS = 14

# Polskie nazwy, które chcemy mieć ładne niezależnie od danych z API
PL_OVERRIDE = {
    "WAW": "Warszawa", "KRK": "Kraków", "GDN": "Gdańsk", "WRO": "Wrocław",
    "KTW": "Katowice", "POZ": "Poznań", "RZE": "Rzeszów", "SZZ": "Szczecin",
    "LCJ": "Łódź", "LUZ": "Lublin", "BZG": "Bydgoszcz", "PRG": "Praga",
    "BER": "Berlin", "VIE": "Wiedeń", "BUD": "Budapeszt",
    "LON": "Londyn", "PAR": "Paryż", "ROM": "Rzym", "MIL": "Mediolan",
    "BCN": "Barcelona", "MAD": "Madryt", "LIS": "Lizbona", "ATH": "Ateny",
    "IST": "Stambuł", "TCI": "Teneryfa", "RAK": "Marrakesz", "DXB": "Dubaj",
    "NYC": "Nowy Jork", "MIA": "Miami", "CUN": "Cancún", "BKK": "Bangkok",
    "HKT": "Phuket", "SGN": "Ho Chi Minh", "HAN": "Hanoi", "DPS": "Bali",
    "TYO": "Tokio", "SEL": "Seul", "MLE": "Malediwy", "CMB": "Kolombo (Sri Lanka)",
    "ZNZ": "Zanzibar", "NAP": "Neapol", "VCE": "Wenecja", "CPH": "Kopenhaga",
    "OSL": "Oslo", "STO": "Sztokholm", "HEL": "Helsinki", "AMS": "Amsterdam",
    "BRU": "Bruksela", "DUB": "Dublin", "EDI": "Edynburg", "REK": "Reykjavik",
    "MLA": "Malta", "LCA": "Larnaka (Cypr)", "PFO": "Pafos (Cypr)", "HER": "Heraklion (Kreta)",
    "CHQ": "Chania (Kreta)", "RHO": "Rodos", "CFU": "Korfu", "SKG": "Saloniki",
    "AGP": "Malaga", "ALC": "Alicante", "PMI": "Majorka", "VLC": "Walencja",
    "SVQ": "Sewilla", "OPO": "Porto", "FAO": "Faro", "FNC": "Madera",
    "LPA": "Gran Canaria", "ACE": "Lanzarote", "FUE": "Fuerteventura",
    "NCE": "Nicea", "MRS": "Marsylia", "CTA": "Katania (Sycylia)", "PMO": "Palermo",
    "BRI": "Bari", "SPU": "Split", "DBV": "Dubrownik", "ZAD": "Zadar",
    "TIA": "Tirana", "SOF": "Sofia", "BOJ": "Burgas", "VAR": "Warna",
    "BUH": "Bukareszt", "TBS": "Tbilisi", "KUT": "Kutaisi", "EVN": "Erywań",
    "HRG": "Hurghada", "SSH": "Szarm el-Szejk", "RMF": "Marsa Alam", "CAI": "Kair",
    "NBE": "Enfidha (Tunezja)", "DJE": "Dżerba", "AGA": "Agadir", "AMM": "Amman",
    "AQJ": "Akaba", "TLV": "Tel Awiw", "AUH": "Abu Zabi", "DOH": "Doha",
    "KBV": "Krabi", "SIN": "Singapur", "KUL": "Kuala Lumpur", "HKG": "Hongkong",
    "DEL": "Delhi", "GOI": "Goa", "MBA": "Mombasa", "CPT": "Kapsztad",
    "PUJ": "Punta Cana", "HAV": "Hawana", "CHI": "Chicago", "LAX": "Los Angeles",
    "YTO": "Toronto", "SFO": "San Francisco", "BOG": "Bogota", "MEX": "Meksyk",
    "SID": "Sal (Wyspy Zielonego Przylądka)", "BVC": "Boa Vista",
}

EU_EEA = {"AT", "BE", "BG", "HR", "CY", "CZ", "DK", "EE", "FI", "FR", "DE", "GR", "HU",
          "IE", "IT", "LV", "LT", "LU", "MT", "NL", "PL", "PT", "RO", "SK", "SI", "ES",
          "SE", "IS", "LI", "NO"}
EUROPE_OTHER = {"GB", "CH", "AL", "BA", "ME", "MK", "RS", "MD", "UA", "BY", "TR", "GE",
                "AM", "AZ", "XK", "AD", "MC", "SM", "VA", "GI", "FO"}
MIDDLE_EAST = {"AE", "QA", "OM", "SA", "BH", "KW", "JO", "IL", "LB", "IQ", "IR", "YE", "SY", "CY_"}
AFRICA = {"EG", "MA", "TN", "DZ", "LY", "KE", "TZ", "ZA", "NA", "BW", "ZW", "ZM", "MU", "SC",
          "MG", "CV", "SN", "GH", "NG", "ET", "UG", "RW", "MZ", "AO", "CM", "CI", "GM", "RE"}
AMERICA = {"US", "CA", "MX", "CU", "DO", "JM", "BS", "BB", "PR", "AW", "CW", "CR", "PA",
           "GT", "BZ", "HN", "NI", "SV", "CO", "PE", "EC", "BR", "AR", "CL", "UY", "PY",
           "BO", "VE", "GP", "MQ", "LC", "TT", "KY", "TC", "AG", "SX"}
OCEANIA = {"AU", "NZ", "FJ", "PF", "NC"}

# Gdy nie mamy danych z API - kraje najpopularniejszych kierunków
FALLBACK_COUNTRY = {
    "BKK": "TH", "HKT": "TH", "KBV": "TH", "SGN": "VN", "HAN": "VN", "DPS": "ID",
    "TYO": "JP", "SEL": "KR", "CMB": "LK", "MLE": "MV", "ZNZ": "TZ", "DXB": "AE",
    "NYC": "US", "MIA": "US", "CUN": "MX", "LON": "GB", "PAR": "FR", "ROM": "IT",
    "MIL": "IT", "BCN": "ES", "MAD": "ES", "LIS": "PT", "ATH": "GR", "IST": "TR",
    "TCI": "ES", "RAK": "MA", "WAW": "PL", "KRK": "PL", "GDN": "PL", "WRO": "PL",
    "KTW": "PL", "POZ": "PL", "RZE": "PL", "SZZ": "PL", "LCJ": "PL", "LUZ": "PL",
    "BZG": "PL", "PRG": "CZ", "BER": "DE", "VIE": "AT", "BUD": "HU",
}

_cities = {}


def _fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "aleodlot/1.0"})
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode("utf-8"))


def load():
    """Wczytuje dane miast (z pliku albo z API)."""
    global _cities
    if _cities:
        return
    data = None
    if CACHE.exists() and (time.time() - CACHE.stat().st_mtime) < CACHE_MAX_AGE_DAYS * 86400:
        try:
            data = json.loads(CACHE.read_text(encoding="utf-8"))
        except ValueError:
            data = None
    if not data:
        data = {}
        try:
            en = _fetch("https://api.travelpayouts.com/data/en/cities.json")
            for c in en:
                data[c["code"]] = {"en": c.get("name") or c["code"], "cc": c.get("country_code", "")}
            try:
                pl = _fetch("https://api.travelpayouts.com/data/pl/cities.json")
                for c in pl:
                    if c["code"] in data and c.get("name"):
                        data[c["code"]]["pl"] = c["name"]
            except Exception as e:  # noqa: BLE001
                print(f"[geo] brak polskich nazw ({e}), używam angielskich")
            CACHE.write_text(json.dumps(data, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
            print(f"[geo] pobrano dane {len(data)} miast")
        except Exception as e:  # noqa: BLE001
            print(f"[geo] nie udało się pobrać listy miast ({e}) - używam wbudowanej")
    _cities = data


def name_pl(code):
    if code in PL_OVERRIDE:
        return PL_OVERRIDE[code]
    c = _cities.get(code, {})
    return c.get("pl") or c.get("en") or code


def name_en(code):
    c = _cities.get(code, {})
    return c.get("en") or PL_OVERRIDE.get(code) or code


def country(code):
    return _cities.get(code, {}).get("cc") or FALLBACK_COUNTRY.get(code, "")


def region(code):
    cc = country(code)
    if not cc:
        return None
    if cc in EU_EEA or cc in EUROPE_OTHER:
        return "Europa"
    if cc in MIDDLE_EAST:
        return "BliskiWschód"
    if cc in AFRICA:
        return "Afryka"
    if cc in AMERICA:
        return "Ameryka"
    if cc in OCEANIA:
        return "Oceania"
    return "Azja"


def in_eu(code):
    return country(code) in EU_EEA
