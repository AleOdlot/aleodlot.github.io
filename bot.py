#!/usr/bin/env python3
"""
Tanie Loty Bot - alerty o tanich lotach na kanal Telegram.

Raz dziennie:
  1. pobiera najtansze ceny z Travelpayouts (Aviasales Data API),
  2. zapisuje je do history.json,
  3. jesli cena jest o >= 30% nizsza od TYPOWEJ ceny tej trasy w ciagu roku
     (mediana najtanszych cen z kolejnych 12 miesiecy) i jest to najtanszy miesiac
     na tej trasie - wysyla alert na Telegram i (opcjonalnie) post na Instagram.

Uzywa tylko standardowej biblioteki Pythona - nic nie trzeba instalowac.

Uruchomienie:
  python bot.py          -> normalne dzialanie
  python bot.py --test   -> test: wysyla wiadomosc testowa i pokazuje przykladowa cene
  python bot.py --dry    -> pokazuje alerty w konsoli, nic nie wysyla
"""

import gzip
import re
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request

import geo
from datetime import date, datetime
from pathlib import Path

BASE = Path(__file__).resolve().parent
HISTORY_FILE = BASE / "history.json"
ROUTES_FILE = BASE / "routes.json"
EVENTS_FILE = BASE / "events.json"

MONTHS_PL = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
             "sierpień", "wrzesień", "październik", "listopad", "grudzień"]

REGIONS = {
    "Azja": ["BKK", "HKT", "SGN", "HAN", "DPS", "TYO", "SEL", "CMB", "MLE"],
    "Ameryka": ["NYC", "MIA", "CUN"],
    "Afryka": ["ZNZ", "RAK"],
    "BliskiWschód": ["DXB"],
    "Europa": ["LON", "PAR", "ROM", "MIL", "BCN", "MAD", "LIS", "ATH", "IST", "TCI"],
}

# Ile dni przed wydarzeniem zaczynamy wrzucać zestawienia i jak często (dni)
EVENT_LOOKAHEAD_DAYS = 100
EVENT_POST_EVERY_DAYS = 7
EVENT_MAX_ITEMS = 8
EVENT_MAX_PER_RUN = 2  # max zestawień na jedno uruchomienie

# Weekendy: wylot czw/pt/sob, powrót nd/pon, 1-4 dni
WEEKEND_DAYS_AHEAD = 42      # ile dni do przodu szukamy weekendów
WEEKEND_MAX_ITEMS = 10
WEEKEND_DESTINATIONS = ["LON", "PAR", "ROM", "MIL", "BCN", "MAD", "LIS", "ATH", "IST", "TCI", "RAK"]  # krótkie loty

PRICES_URL = "https://api.travelpayouts.com/aviasales/v3/prices_for_dates"
LINKS_URL = "https://api.travelpayouts.com/links/v1/create"
AVIASALES = "https://www.aviasales.com"

CITY_NAMES = {
    "WAW": "Warszawa", "KRK": "Kraków", "GDN": "Gdańsk", "WRO": "Wrocław",
    "KTW": "Katowice", "POZ": "Poznań", "LON": "Londyn", "PAR": "Paryż",
    "ROM": "Rzym", "MIL": "Mediolan", "BCN": "Barcelona", "MAD": "Madryt",
    "LIS": "Lizbona", "ATH": "Ateny", "IST": "Stambuł", "TCI": "Teneryfa",
    "RAK": "Marrakesz", "DXB": "Dubaj", "NYC": "Nowy Jork", "MIA": "Miami",
    "CUN": "Cancún", "BKK": "Bangkok", "HKT": "Phuket", "SGN": "Ho Chi Minh",
    "HAN": "Hanoi", "DPS": "Bali", "TYO": "Tokio", "SEL": "Seul",
    "MLE": "Malediwy", "CMB": "Kolombo (Sri Lanka)", "ZNZ": "Zanzibar",
    "PRG": "Praga", "BER": "Berlin",
}

# Hashtag "skąd" w poprawnej formie, np. #zWarszawy
FROM_TAGS = {
    "WAW": "zWarszawy", "KRK": "zKrakowa", "GDN": "zGdańska", "WRO": "zWrocławia",
    "KTW": "zKatowic", "POZ": "zPoznania", "PRG": "zPragi", "BER": "zBerlina",
    "RZE": "zRzeszowa", "SZZ": "zeSzczecina", "LCJ": "zŁodzi", "LUZ": "zLublina",
    "BZG": "zBydgoszczy", "VIE": "zWiednia", "BUD": "zBudapesztu",
}


# ---------- konfiguracja ----------

def load_env():
    """Wczytuje plik .env (jesli istnieje) do zmiennych srodowiskowych."""
    env_file = BASE / ".env"
    if not env_file.exists():
        return
    for line in env_file.read_text(encoding="utf-8").splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        key, value = line.split("=", 1)
        os.environ.setdefault(key.strip(), value.strip().strip('"').strip("'"))


def env(name, default=None):
    value = os.environ.get(name, default)
    if value in (None, ""):
        sys.exit(f"BŁĄD: brak ustawienia {name}. Uzupełnij plik .env (albo Secrets na GitHubie).")
    return value


# ---------- HTTP ----------

def http_json(url, payload=None, headers=None):
    h = {"Accept-Encoding": "gzip", "User-Agent": "tanie-loty-bot/1.0"}
    h.update(headers or {})
    body = None
    if payload is not None:
        body = json.dumps(payload).encode("utf-8")
        h["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=body, headers=h)
    with urllib.request.urlopen(req, timeout=30) as resp:
        raw = resp.read()
        if resp.headers.get("Content-Encoding") == "gzip":
            raw = gzip.decompress(raw)
    return json.loads(raw.decode("utf-8"))


# ---------- ceny ----------

def months_ahead(n):
    today = date.today()
    out = []
    for i in range(n):
        m = today.month + i
        y = today.year + (m - 1) // 12
        m = (m - 1) % 12 + 1
        out.append(f"{y}-{m:02d}")
    return out


def cheapest_ticket(token, origin, destination, month, market, one_way):
    params = {
        "origin": origin,
        "destination": destination,
        "departure_at": month,
        "one_way": "true" if one_way else "false",
        "currency": "pln",
        "sorting": "price",
        "limit": 1,
        "token": token,
    }
    if market:
        params["market"] = market
    url = PRICES_URL + "?" + urllib.parse.urlencode(params)
    data = http_json(url)
    if not data.get("success") or not data.get("data"):
        return None
    return data["data"][0]


# ---------- linki partnerskie ----------

def with_marker(url, marker):
    sep = "&" if "?" in url else "?"
    return f"{url}{sep}marker={marker}"


def partner_links(token, project_id, marker, urls, strict=False, failed_domains=None, shorten=True):
    """Zamienia zwykle linki na partnerskie (po 10 na zapytanie).
    strict=False: gdy się nie uda, dokleja marker (działa dla Aviasales).
    strict=True: zwraca tylko linki, które udało się zamienić (dla innych marek).
    failed_domains: zbiór domen bez podłączonego programu - pomijamy je."""
    result = {} if strict else {u: with_marker(u, marker) for u in urls}
    failed = failed_domains if failed_domains is not None else set()
    todo = [u for u in urls if urllib.parse.urlparse(u).netloc not in failed]
    i = 0
    while i < len(todo):
        chunk = [u for u in todo[i:i + 10] if urllib.parse.urlparse(u).netloc not in failed]
        i += 10
        if not chunk:
            continue
        payload = {
            "trs": int(project_id),
            "marker": int(marker),
            "shorten": shorten,
            "links": [{"url": u, "sub_id": "aleodlot"} for u in chunk],
        }
        try:
            resp = http_json(LINKS_URL, payload, {"X-Access-Token": token})
            items = resp.get("result", {}).get("links", [])
            for u, item in zip(chunk, items):
                if item.get("code") == "success" and item.get("partner_url"):
                    result[u] = item["partner_url"]
                else:
                    dom = urllib.parse.urlparse(u).netloc
                    if dom not in failed:
                        failed.add(dom)
                        print(f"  [link] {dom}: {item.get('message')} - pomijam tę markę")
        except Exception as e:  # noqa: BLE001
            print(f"  [link] API linków niedostępne ({e})")
            break
    return result


# ---------- Telegram ----------

def telegram_send(bot_token, chat_id, text):
    url = f"https://api.telegram.org/bot{bot_token}/sendMessage"
    payload = {
        "chat_id": chat_id,
        "text": text,
        "parse_mode": "HTML",
        "disable_web_page_preview": True,
    }
    resp = http_json(url, payload)
    if not resp.get("ok"):
        raise RuntimeError(f"Telegram odrzucił wiadomość: {resp}")


def telegram_send_photo(bot_token, chat_id, png_bytes, caption):
    """Wysyła zdjęcie z podpisem (multipart/form-data)."""
    boundary = "----tanieloty" + str(int(time.time() * 1000))
    parts = []
    for name, value in (("chat_id", chat_id), ("caption", caption), ("parse_mode", "HTML")):
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{name}"\r\n\r\n{value}\r\n'.encode("utf-8"))
    parts.append((f'--{boundary}\r\nContent-Disposition: form-data; name="photo"; filename="alert.png"\r\n'
                  f"Content-Type: image/png\r\n\r\n").encode("utf-8") + png_bytes + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode("utf-8"))
    req = urllib.request.Request(
        f"https://api.telegram.org/bot{bot_token}/sendPhoto", data=b"".join(parts),
        headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=60) as r:
        resp = json.loads(r.read().decode("utf-8"))
    if not resp.get("ok"):
        raise RuntimeError(f"Telegram odrzucił zdjęcie: {resp}")


# ---------- grafika z ceną (1080x1080 - gotowa też na Instagram) ----------

REGION_COLORS = {
    "Azja": ((255, 94, 58), (255, 42, 104)),
    "Europa": ((30, 94, 255), (0, 200, 220)),
    "Ameryka": ((124, 58, 237), (236, 72, 153)),
    "Afryka": ((245, 158, 11), (234, 88, 12)),
    "BliskiWschód": ((217, 119, 6), (180, 83, 9)),
}


def _font(size, bold=True):
    from PIL import ImageFont
    names = ["DejaVuSans-Bold.ttf" if bold else "DejaVuSans.ttf"]
    for folder in (BASE / "fonts", Path("/usr/share/fonts/truetype/dejavu")):
        for n in names:
            f = folder / n
            if f.exists():
                return ImageFont.truetype(str(f), size)
    return ImageFont.load_default(size=size)


def _fit(draw, text, max_w, start, bold=True):
    size = start
    while size > 30:
        f = _font(size, bold)
        if draw.textlength(text, font=f) <= max_w:
            return f
        size -= 4
    return _font(size, bold)


def make_image(deal, channel):
    """Zwraca PNG (bytes) albo None, jeśli nie ma biblioteki Pillow."""
    try:
        from PIL import Image, ImageDraw
    except ImportError:
        return None
    import io
    W = H = 1080
    c1, c2 = REGION_COLORS.get(region_of(deal["destination"]) or "", ((30, 94, 255), (0, 200, 220)))
    img = Image.new("RGB", (W, H))
    px = img.load()
    for y in range(H):
        for x in range(0, W, 4):
            t = (x + y) / (W + H)
            col = tuple(int(c1[i] + (c2[i] - c1[i]) * t) for i in range(3))
            for dx in range(4):
                px[x + dx, y] = col
    d = ImageDraw.Draw(img)
    white = (255, 255, 255)
    soft = (255, 255, 255, 200)
    M = 80

    d.text((M, 80), "OKAZJA LOTNICZA", font=_font(40), fill=white)
    if deal.get("drop", 0) >= 0.05:
        badge = f"-{deal['drop']:.0%}"
        f = _font(56)
        bw = d.textlength(badge, font=f) + 50
        d.rounded_rectangle((W - M - bw, 62, W - M, 142), radius=40, fill=white)
        d.text((W - M - bw + 25, 72), badge, font=f, fill=c1)

    d.text((M, 230), city(deal["origin"]), font=_fit(d, city(deal["origin"]), W - 2 * M, 80), fill=white)
    dest = "→ " + city(deal["destination"])
    d.text((M, 330), dest, font=_fit(d, dest, W - 2 * M, 96), fill=white)

    price = pln(deal["price"])
    d.text((M, 500), price, font=_fit(d, price, W - 2 * M, 190), fill=white)
    t = deal["ticket"]
    kind = "w obie strony" if t.get("return_at") else "w jedną stronę"
    d.text((M, 720), kind, font=_font(44, False), fill=white)

    dep, ret = nice_date(t.get("departure_at")), nice_date(t.get("return_at"))
    when = f"{dep[:5]} – {ret}" if ret else dep
    d.text((M, 790), when, font=_font(52), fill=white)

    if deal.get("median"):
        d.text((M, 870), f"typowo ~{pln(deal['median'])} w ciągu roku", font=_font(44, False), fill=white)

    d.line((M, 960, W - M, 960), fill=white, width=3)
    footer = f"Codzienne alerty: t.me/{channel.lstrip('@')}"
    d.text((M, 985), footer, font=_fit(d, footer, W - 2 * M, 40, False), fill=white)

    buf = io.BytesIO()
    img.save(buf, format="PNG", optimize=True)
    return buf.getvalue()


# ---------- dodatki: hotel, eSIM, atrakcje, auto ----------

CITY_EN = {
    "BKK": "Bangkok", "HKT": "Phuket", "SGN": "Ho Chi Minh City", "HAN": "Hanoi",
    "DPS": "Bali", "TYO": "Tokyo", "SEL": "Seoul", "CMB": "Colombo", "MLE": "Maldives",
    "ZNZ": "Zanzibar", "DXB": "Dubai", "NYC": "New York", "MIA": "Miami", "CUN": "Cancun",
    "LON": "London", "PAR": "Paris", "ROM": "Rome", "MIL": "Milan", "BCN": "Barcelona",
    "MAD": "Madrid", "LIS": "Lisbon", "ATH": "Athens", "IST": "Istanbul",
    "TCI": "Tenerife", "RAK": "Marrakech",
}
# W UE działa roaming jak w domu - eSIM proponujemy tylko poza UE
NO_ESIM = {"PAR", "ROM", "MIL", "BCN", "MAD", "LIS", "ATH", "TCI"}
CAR_PLACES = {"TCI", "LIS", "MAD", "MIA", "CUN", "DPS", "RAK", "HKT", "AGP", "ALC", "PMI", "FAO",
              "FNC", "LPA", "ACE", "FUE", "CTA", "PMO", "HER", "CHQ", "RHO", "CFU", "MLA", "LCA",
              "PFO", "SPU", "DBV", "ZAD", "BRI", "NAP", "OPO", "SVQ", "VLC", "AGA", "KEF", "REK",
              "LAX", "SFO", "KBV", "TBS", "KUT", "NCE"}


def kiwi_url(origin, destination, ticket):
    """Wyszukiwanie tej samej trasy i dat na Kiwi.com (format deep linku Kiwi)."""
    dep, ret = to_date(ticket.get("departure_at")), to_date(ticket.get("return_at"))
    if not dep:
        return None
    # Kiwi przyjmuje daty w formacie DD-MM-RRRR
    url = f"https://www.kiwi.com/deep?from={origin}&to={destination}&departure={dep:%d-%m-%Y}"
    if ret:
        url += f"&return={ret:%d-%m-%Y}"
    return url


# kraje w adresach Kiwitaxi (kiwitaxi.com/en/<kraj>/<miasto>)
KIWITAXI_COUNTRY = {
    "ES": "spain", "PT": "portugal", "IT": "italy", "FR": "france", "GR": "greece", "HR": "croatia",
    "ME": "montenegro", "AL": "albania", "CY": "cyprus", "MT": "malta", "TR": "turkey", "GB": "united-kingdom",
    "IE": "ireland", "NL": "netherlands", "BE": "belgium", "DE": "germany", "AT": "austria", "CH": "switzerland",
    "CZ": "czech-republic", "HU": "hungary", "SK": "slovakia", "SI": "slovenia", "BG": "bulgaria", "RO": "romania",
    "DK": "denmark", "SE": "sweden", "NO": "norway", "FI": "finland", "IS": "iceland", "EE": "estonia",
    "LV": "latvia", "LT": "lithuania", "GE": "georgia", "AM": "armenia", "AE": "united-arab-emirates",
    "EG": "egypt", "MA": "morocco", "TN": "tunisia", "JO": "jordan", "IL": "israel", "TH": "thailand",
    "VN": "vietnam", "ID": "indonesia", "MY": "malaysia", "SG": "singapore", "JP": "japan", "KR": "south-korea",
    "CN": "china", "IN": "india", "LK": "sri-lanka", "MV": "maldives", "PH": "philippines", "US": "usa",
    "MX": "mexico", "DO": "dominican-republic", "CU": "cuba", "BR": "brazil", "AR": "argentina",
    "ZA": "south-africa", "KE": "kenya", "TZ": "tanzania", "MU": "mauritius", "AU": "australia",
}


def city_slug(name):
    """'Las Palmas de Gran Canaria' -> 'las-palmas-de-gran-canaria' (bez polskich/obcych znaków)."""
    import unicodedata
    s = unicodedata.normalize("NFKD", name).encode("ascii", "ignore").decode().lower()
    return "-".join("".join(c if c.isalnum() else " " for c in s).split())


def extra_urls(destination, ticket, origin=None):
    """Lista (etykieta, url) z dodatkami do danego kierunku."""
    out = []
    origin = origin or ticket.get("origin")
    k = kiwi_url(origin, destination, ticket) if origin else None
    if k:
        out.append(("🥝 Porównaj na Kiwi", k))
    name = CITY_EN.get(destination) or geo.name_en(destination)
    if not name or name == destination:
        return out
    q = urllib.parse.quote(name)
    dep, ret = to_date(ticket.get("departure_at")), to_date(ticket.get("return_at"))
    hotel = f"https://www.booking.com/searchresults.pl.html?ss={q}&group_adults=2"
    if dep and ret:
        hotel += f"&checkin={dep.isoformat()}&checkout={ret.isoformat()}"
    out.append(("🏨 Hotel", hotel))
    if not geo.in_eu(destination):
        out.append(("📱 eSIM", "https://yesim.app/"))
    # Kilka programów na kategorię - pokazujemy pierwszy, do którego jesteś podłączony
    asia = region_of(destination) == "Azja"
    if not geo.in_eu(destination):
        out += [("📱 eSIM", "https://saily.com/"), ("📱 eSIM", "https://www.airalo.com/")]
    cslug = city_slug(name)
    tours = [("🎟 Atrakcje", f"https://www.getyourguide.com/s/?q={q}"),
             ("🎟 Atrakcje", f"https://www.tiqets.com/en/search?q={q}"), ("🎟 Atrakcje", "https://wegotrip.com/")]
    klook = [("🎟 Atrakcje", f"https://www.klook.com/search/result/?query={q}")]
    out += (klook + tours) if asia else (tours + klook)
    ctry = KIWITAXI_COUNTRY.get(geo.country(destination))
    out += [("🚕 Transfer z lotniska", f"https://kiwitaxi.com/en/{ctry}/{cslug}" if ctry else "https://kiwitaxi.com/"),
            ("🚕 Transfer z lotniska", f"https://www.welcomepickups.com/{cslug}/airport-transfer/"),
            ("🚕 Transfer z lotniska", "https://gettransfer.com/")]
    if destination in CAR_PLACES:
        out += [("🚗 Auto", "https://getrentacar.com/"), ("🚗 Auto", "https://localrent.com/"),
                ("🚗 Auto", "https://www.discovercars.com/"), ("🚗 Auto", "https://www.qeeq.com/"),
                ("🚗 Auto", "https://www.economybookings.com/"), ("🚗 Auto", "https://www.autoeurope.com/")]
    if region_of(destination) == "Europa":
        out.append(("🧳 Przechowalnia bagażu", f"https://radicalstorage.com/luggage-storage/{cslug}"))
    return out


# Stałe linki na stronie (niezależne od kierunku)
SITE_STATIC_URLS = [
    ("airhelp", "https://www.airhelp.com/pl/"),
    ("airhelp", "https://www.compensair.com/"),
]


def pick_extras(items, converted):
    """Z listy (etykieta, url) zostawia po jednym działającym linku na etykietę."""
    seen, out = set(), []
    for label, u in items:
        if u in converted and label not in seen:
            seen.add(label)
            out.append((label, converted[u]))
    return out


def extras_line(destination, ticket, converted, origin=None):
    items = pick_extras(extra_urls(destination, ticket, origin), converted)
    lines = []
    kiwi = [f'<a href="{link}">{label}</a>' for label, link in items if "Kiwi" in label]
    rest = [f'<a href="{link}">{label}</a>' for label, link in items if "Kiwi" not in label]
    if kiwi:
        lines.append(kiwi[0])
    if rest:
        lines.append("Przyda się: " + " · ".join(rest))
    return "\n".join(lines)


# ---------- pomocnicze ----------

def city(code):
    return CITY_NAMES.get(code) or geo.name_pl(code)


def pln(value):
    return f"{int(round(value)):,}".replace(",", " ") + " zł"


def nice_date(iso):
    if not iso:
        return None
    try:
        return datetime.fromisoformat(iso.replace("Z", "+00:00")).strftime("%d.%m.%Y")
    except ValueError:
        return iso[:10]


def load_json(path, default):
    if path.exists():
        return json.loads(path.read_text(encoding="utf-8"))
    return default


def slim(t):
    return {k: t.get(k) for k in ("price", "departure_at", "return_at", "transfers", "link")}


def tag_word(text):
    """Zamienia tekst na hashtag bez spacji i myślników."""
    return "#" + "".join(ch for ch in text if ch.isalnum())


def region_of(code):
    return geo.region(code)


def to_date(iso):
    if not iso:
        return None
    try:
        return date.fromisoformat(iso[:10])
    except ValueError:
        return None


def in_range(d, rng):
    return d is not None and date.fromisoformat(rng[0]) <= d <= date.fromisoformat(rng[1])


def is_weekend(ticket):
    dep, ret = to_date(ticket.get("departure_at")), to_date(ticket.get("return_at"))
    if not dep or not ret:
        return False
    return dep.weekday() in (3, 4, 5) and ret.weekday() in (6, 0) and 1 <= (ret - dep).days <= 4


def matching_events(ticket, events):
    dep, ret = to_date(ticket.get("departure_at")), to_date(ticket.get("return_at"))
    return [e for e in events if in_range(dep, e["dep"]) and in_range(ret, e["ret"])]


def hashtags(origin, destination, ticket, events):
    tags = []
    dep = to_date(ticket.get("departure_at"))
    if dep:
        tags.append(tag_word(MONTHS_PL[dep.month - 1]))
    region = region_of(destination)
    if region:
        tags.append(tag_word(region))
    tags.append(tag_word(city(destination)))
    tags.append("#" + FROM_TAGS.get(origin, "z" + city(origin)))
    if is_weekend(ticket):
        tags.append("#weekend")
    for e in matching_events(ticket, events):
        t = "#" + e["tag"]
        if t not in tags:
            tags.append(t)
    return " ".join(tags)


def build_message(deal, link, events=(), extras=""):
    t = deal["ticket"]
    lines = [f"✈️ <b>{city(deal['origin'])} → {city(deal['destination'])}</b>"]
    price_line = f"💰 <b>{pln(deal['price'])}</b>"
    if deal.get("median"):
        price_line += f" (typowo ~{pln(deal['median'])} w ciągu roku, <b>−{deal['drop']:.0%}</b>)"
        price_line += f"\n💸 Oszczędzasz ~{pln(deal['median'] - deal['price'])}"
    lines.append(price_line)
    dep, ret = nice_date(t.get("departure_at")), nice_date(t.get("return_at"))
    lines.append(f"📅 {dep} – {ret}" if ret else f"📅 {dep} (w jedną stronę)")
    transfers = t.get("transfers")
    if transfers is not None:
        lines.append("🛫 bez przesiadek" if transfers == 0 else f"🔁 przesiadki: {transfers}")
    lines.append(f'👉 <a href="{link}"><b>Sprawdź lot</b></a>')
    if extras:
        lines.append(extras)
    lines.append("")
    lines.append(hashtags(deal["origin"], deal["destination"], t, events))
    lines.append("<i>Ceny zmieniają się szybko – sprawdź przed zakupem. Link partnerski.</i>")
    return "\n".join(lines)


def typical_of(prices):
    """Typowa cena trasy: 30. percentyl najtańszych cen z kolejnych miesięcy.
    Nie mediana - bo w miesiącach, których mało kto szuka, Travelpayouts ma tylko drogie loty
    z przesiadkami i mediana wychodziła zawyżona (np. Wrocław-Wenecja "typowo 717 zł")."""
    v = sorted(prices)
    k = (len(v) - 1) * 0.3
    lo, hi = int(k), min(int(k) + 1, len(v) - 1)
    return v[lo] + (v[hi] - v[lo]) * (k - lo)


# ---------- Instagram: post z okazją ----------

IG_QUEUE_FILE = BASE / "ig_queue.json"


def ig_caption(deal, events=()):
    """Opis posta na Instagram (bez HTML; linki na IG nie są klikalne, więc 'link w bio')."""
    t = deal["ticket"]
    lines = [f"✈️ {city(deal['origin'])} → {city(deal['destination'])}"]
    p = f"💰 {pln(deal['price'])} w obie strony" if t.get("return_at") else f"💰 {pln(deal['price'])} w jedną stronę"
    lines.append(p)
    dep, ret = nice_date(t.get("departure_at")), nice_date(t.get("return_at"))
    lines.append(f"📅 {dep} – {ret}" if ret else f"📅 {dep}")
    tr = t.get("transfers")
    if tr is not None:
        lines.append("🛫 bez przesiadek" if tr == 0 else f"🔁 przesiadki: {tr}")
    lines += ["", "💬 Napisz LOT w komentarzu, a wyślę Ci link do tego lotu!",
              "🔗 Więcej okazji na AleOdlot – link w bio.",
              f"📍 {city(deal['destination'])}",
              "🔔 Alerty od razu na Telegramie – też w bio.", "",
              "Ceny zmieniają się szybko – sprawdź przed zakupem.", "",
              hashtags(deal["origin"], deal["destination"], t, events) + " #tanieloty #okazja #aleodlot"]
    return "\n".join(lines)


def make_ig_image(deal, bg_path=None):
    """Grafika na Instagram 1080x1350 (4:5): duże zdjęcie miejsca, na dole miasto, cena i termin.
    Bez procentów - ma być estetycznie. Zwraca JPEG (bytes)."""
    import io
    import random as _r
    from PIL import Image, ImageDraw, ImageEnhance, ImageFilter, ImageFont
    import site_gen
    W, H, M = 1080, 1350, 72
    FD = BASE / "reels" / "fonts"

    def F(w, s):
        return ImageFont.truetype(str(FD / f"Inter-{w}.otf"), s)

    dest = deal["destination"]
    en = CITY_EN.get(dest) or geo.name_en(dest) or city(dest)
    bg, author = None, ""
    if bg_path:
        bg = Image.open(bg_path).convert("RGB")
    elif os.environ.get("PIXABAY_API_KEY"):
        try:
            q = urllib.parse.urlencode({"key": os.environ["PIXABAY_API_KEY"], "q": en, "image_type": "photo",
                                        "safesearch": "true", "per_page": 40, "min_width": 1600,
                                        "order": "popular"})
            hits = http_json("https://pixabay.com/api/?" + q).get("hits", [])
            good = [h for h in hits if en.split()[0].lower() in (h.get("tags") or "").lower()]
            if good:
                h = _r.choice(good[:5])
                raw = urllib.request.urlopen(urllib.request.Request(
                    h["largeImageURL"], headers={"User-Agent": "AleOdlot/1.0"}), timeout=60).read()
                bg, author = Image.open(io.BytesIO(raw)).convert("RGB"), h.get("user", "")
        except Exception as e:  # noqa: BLE001
            print("  [grafika IG] brak zdjęcia:", e)
    if bg is None:
        bg = Image.new("RGB", (W, H))
        px = bg.load()
        c1, c2 = (79, 70, 229), (219, 39, 119)
        for y in range(H):
            for x in range(0, W, 4):
                k = (x / W * .5 + y / H * .7) / 1.2
                col = tuple(int(c1[i] + (c2[i] - c1[i]) * k) for i in range(3))
                for dx in range(4):
                    px[x + dx, y] = col
    s_ = max(W / bg.width, H / bg.height)
    bg = bg.resize((int(bg.width * s_) + 1, int(bg.height * s_) + 1), Image.LANCZOS)
    l, t0 = (bg.width - W) // 2, (bg.height - H) // 2
    bg = bg.crop((l, t0, l + W, t0 + H))
    bg = ImageEnhance.Color(bg).enhance(1.1)
    img = bg.convert("RGBA")

    # miękki gradient: lekko u góry (logo), mocniej na dole (tekst)
    shade = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    sd = ImageDraw.Draw(shade)
    for y in range(H):
        top = 110 * max(0, 1 - y / 260)
        bot = 215 * max(0, (y - H * 0.42) / (H * 0.58)) ** 1.15
        sd.line([(0, y), (W, y)], fill=(8, 10, 24, int(min(235, top + bot))))
    img.alpha_composite(shade)

    def text(xy, s, f, fill, shadow=True):
        if shadow:
            lay = Image.new("RGBA", (W, H), (0, 0, 0, 0))
            ImageDraw.Draw(lay).text((xy[0], xy[1] + 4), s, font=f, fill=(0, 0, 0, 120))
            img.alpha_composite(lay.filter(ImageFilter.GaussianBlur(8)))
        ImageDraw.Draw(img).text(xy, s, font=f, fill=fill)

    # logo u góry
    text((M, 58), "AleOdlot", F("Black", 44), (255, 255, 255, 255))
    text((M + F("Black", 44).getlength("AleOdlot") + 14, 70), "tanie loty", F("Bold", 30), (255, 255, 255, 200))

    t = deal["ticket"]
    frm = site_gen.FROM_PHRASE.get(deal["origin"], "z " + city(deal["origin"]))
    name = city(dest)
    fs = 150
    while F("Black", fs).getlength(name) > W - 2 * M and fs > 70:
        fs -= 6
    fc = F("Black", fs)
    dep, ret = to_date(t.get("departure_at")), to_date(t.get("return_at"))
    dn = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
    when = (f"{dn[dep.weekday()]} {dep:%d.%m} – {dn[ret.weekday()]} {ret:%d.%m.%Y}" if dep and ret
            else (f"{dep:%d.%m.%Y}" if dep else ""))
    trs = "bez przesiadek" if t.get("transfers") == 0 else f"{t.get('transfers', '?')} przesiadka" + \
        ("" if t.get("transfers") == 1 else "i")

    # układ od dołu
    y_btn = H - 140
    y_when = y_btn - 78
    y_price = y_when - 150
    y_city = y_price - fc.getbbox(name)[3] - 34
    y_from = y_city - 52

    text((M, y_from), frm.upper(), F("Bold", 36), (255, 255, 255, 215))
    text((M, y_city), name, fc, (255, 255, 255, 255))

    # cena: żółty prostokąt z zaokrągleniem
    price = pln(deal["price"])
    fp = F("Black", 84)
    pw = fp.getlength(price) + 56
    ImageDraw.Draw(img).rounded_rectangle([M, y_price, M + pw, y_price + 120], radius=26, fill=(255, 214, 64, 255))
    bb = fp.getbbox(price)
    ImageDraw.Draw(img).text((M + 28 - bb[0], y_price + 60 - (bb[1] + bb[3]) / 2), price, font=fp, fill=(25, 20, 50))
    kind = "w obie strony" if ret else "w jedną stronę"
    text((M + pw + 26, y_price + 40), kind, F("Bold", 38), (255, 255, 255, 235))

    text((M, y_when), f"{when}  ·  {trs}", F("Bold", 38), (255, 255, 255, 235))

    # przycisk
    lab = "Sprawdź termin  →  link w bio"
    fb = F("Bold", 36)
    bw = fb.getlength(lab) + 64
    ImageDraw.Draw(img).rounded_rectangle([M, y_btn, M + bw, y_btn + 84], radius=42,
                                          outline=(255, 255, 255, 235), width=3)
    bb = fb.getbbox(lab)
    ImageDraw.Draw(img).text((M + 32 - bb[0], y_btn + 42 - (bb[1] + bb[3]) / 2), lab, font=fb, fill=(255, 255, 255))

    if author:
        ImageDraw.Draw(img).text((W - M - F("Bold", 22).getlength(f"fot. {author} / Pixabay"), H - 44),
                                 f"fot. {author} / Pixabay", font=F("Bold", 22), fill=(255, 255, 255, 140))
    buf = io.BytesIO()
    img.convert("RGB").save(buf, "JPEG", quality=93)
    return buf.getvalue()


def queue_instagram(ig_deals, chat_id, events=()):
    """Zapisuje grafiki (JPEG) do docs/ig/ i kolejkę ig_queue.json.
    Publikuje je ig_post.py PO wdrożeniu strony (Instagram pobiera obrazek z adresu strony)."""
    out_dir = BASE / "docs" / "ig"
    queue = []
    for x in ig_deals:
        try:
            jpg = make_ig_image(x)
            out_dir.mkdir(parents=True, exist_ok=True)
            name = re.sub(r"[^A-Za-z0-9_-]", "_", x["key"]) + f"_{date.today():%Y%m%d}.jpg"
            (out_dir / name).write_bytes(jpg)
            queue.append({"img": f"ig/{name}", "caption": ig_caption(x, events)})
        except Exception as e:  # noqa: BLE001
            print(f"  [instagram] nie przygotowano posta {x['key']}: {e}")
    IG_QUEUE_FILE.write_text(json.dumps(queue, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"[instagram] w kolejce: {len(queue)} post(y)")


# ---------- zbieranie cen: wszystkie kierunki z danego lotniska ----------

def months_between(start, end):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


def sweep(token, origin, month, market, unique):
    """Najtańsze loty w obie strony z lotniska do WSZYSTKICH kierunków w danym miesiącu."""
    params = {
        "origin": origin, "departure_at": month, "one_way": "false", "currency": "pln",
        "sorting": "price", "limit": 1000, "unique": "true" if unique else "false", "token": token,
    }
    if market:
        params["market"] = market
    data = http_json(PRICES_URL + "?" + urllib.parse.urlencode(params))
    if not data.get("success"):
        return []
    return data.get("data") or []


# ---------- minimalna długość wyjazdu zależnie od odległości ----------
# Weekend ma sens do Włoch, ale nie na Phuket. Bilety z krótszym pobytem pomijamy.
MID_HAUL_AIRPORTS = {"TFS", "TFN", "TCI", "LPA", "ACE", "FUE", "FNC", "PXO", "SMA", "PDL", "TER", "KEF", "REK"}
MID_HAUL_COUNTRIES = {"EG", "MA", "TN", "TR", "CY", "IL", "JO", "LB", "AE", "QA", "BH", "OM", "KW", "SA",
                      "GE", "AM", "AZ", "IS", "DZ", "LY"}


def min_trip_days(dest):
    """2 dni - Europa (weekendy OK), 4 - średni dystans, 7 - daleko (Azja, Ameryki, Afryka...)."""
    if dest in MID_HAUL_AIRPORTS or (geo.country(dest) or "").upper() in MID_HAUL_COUNTRIES:
        return int(os.environ.get("MIN_DAYS_MID", "4"))
    if region_of(dest) == "Europa":
        return int(os.environ.get("MIN_DAYS_SHORT", "2"))
    return int(os.environ.get("MIN_DAYS_LONG", "7"))


def trip_ok(dest, t):
    n = trip_days(t)
    return n is not None and min_trip_days(dest) <= n <= 30


def collect_all(token, origins, months, market):
    """best[(o, d, miesiąc)] = najtańszy bilet; pool = wiele biletów z różnymi datami."""
    best, pool, seen = {}, [], set()
    for o in origins:
        occ = geo.country(o)
        for m in months:
            count = 0
            for unique in (True, False):
                try:
                    tickets = sweep(token, o, m, market, unique)
                except urllib.error.HTTPError as e:
                    print(f"[{o} {m}] błąd HTTP {e.code}")
                    if e.code == 401:
                        sys.exit("BŁĄD: zły TP_TOKEN.")
                    time.sleep(2)
                    continue
                except Exception as e:  # noqa: BLE001
                    print(f"[{o} {m}] błąd {e}")
                    continue
                finally:
                    time.sleep(0.3)
                for t in tickets:
                    d = t.get("destination")
                    if not d or d == o or not t.get("price") or not t.get("return_at"):
                        continue
                    if occ and geo.country(d) == occ:
                        continue  # bez lotów krajowych
                    if (t.get("transfers") or 0) > 2:
                        continue
                    if not trip_ok(d, t):
                        continue  # np. 3 dni na Phuket - za krótko
                    count += 1
                    k = (o, d, m)
                    if k not in best or t["price"] < best[k]["price"]:
                        best[k] = t
                    sig = (o, d, (t.get("departure_at") or "")[:10], (t.get("return_at") or "")[:10])
                    if sig not in seen:
                        seen.add(sig)
                        pool.append((o, d, t))
            print(f"[{o} {m}] biletów: {count}, kierunków: {len({k[1] for k in best if k[0] == o and k[2] == m})}")
    return best, pool


# ---------- listy: wydarzenia, miesiące, długość wyjazdu ----------

def cheapest_unique(items, n):
    """Najtańsze bilety, po jednym na kierunek."""
    out, seen = [], set()
    for o, d, t in sorted(items, key=lambda x: x[2]["price"]):
        if d in seen:
            continue
        seen.add(d)
        out.append({"o": o, "d": d, "t": slim(t)})
        if len(out) >= n:
            break
    return out


def trip_days(t):
    dep, ret = to_date(t.get("departure_at")), to_date(t.get("return_at"))
    return (ret - dep).days if dep and ret else None


LENGTHS = [
    ("weekend", "Weekend", "🎒", "2–4 dni", lambda t: is_weekend(t)),
    ("tydzien", "Tydzień", "🏖️", "5–9 dni", lambda t: 5 <= (trip_days(t) or 0) <= 9),
    ("dluzej", "Dłużej", "🌴", "10 dni i więcej", lambda t: 10 <= (trip_days(t) or 0) <= 30),
]


def build_lists(pool, events, months):
    today = date.today()
    fut = [(o, d, t) for o, d, t in pool
           if to_date(t.get("departure_at")) and (to_date(t["departure_at"]) - today).days >= 2]
    lists = {}
    for e in events:
        allowed = None if e.get("destinations") in (None, "all") else set(e["destinations"])
        items = [(o, d, t) for o, d, t in fut
                 if in_range(to_date(t.get("departure_at")), e["dep"])
                 and in_range(to_date(t.get("return_at")), e["ret"])
                 and (allowed is None or d in allowed)]
        if items:
            lists[f"ev:{e['tag']}-{e['dep'][0]}"] = {
                "kind": "event", "name": e["name"].split(" (")[0], "emoji": e.get("emoji", "🎉"),
                "tag": e["tag"], "dep": e["dep"], "ret": e["ret"], "sort": e["dep"][0],
                "items": cheapest_unique(items, 40)}
    for m in months:
        items = [(o, d, t) for o, d, t in fut if (t.get("departure_at") or "")[:7] == m]
        if items:
            y, mm = m.split("-")
            lists[f"m:{m}"] = {"kind": "month", "name": f"{MONTHS_PL[int(mm) - 1].capitalize()} {y}",
                               "emoji": "🗓", "sort": m, "items": cheapest_unique(items, 40)}
    for idx, (slug_, name, emoji, sub, test) in enumerate(LENGTHS):
        horizon = 60 if slug_ == "weekend" else 200
        items = [(o, d, t) for o, d, t in fut
                 if test(t) and (to_date(t["departure_at"]) - today).days <= horizon]
        if items:
            lists[f"len:{slug_}"] = {"kind": "length", "slug": slug_, "name": name, "emoji": emoji,
                                     "sub": sub, "sort": str(idx), "items": cheapest_unique(items, 40)}
    return lists


# ---------- zestawienia na Telegram ----------

def post_digest(cfg, title, intro, items, tags, dry_run):
    raw = [AVIASALES + i["t"]["link"] for i in items if i["t"].get("link")]
    links = partner_links(cfg["token"], cfg["project_id"], cfg["marker"], raw) if raw else {}
    days_pl = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
    lines = [title, intro, ""]
    for i in items:
        t = i["t"]
        url = AVIASALES + t.get("link", "")
        link = links.get(url, with_marker(url, cfg["marker"]))
        dep, ret = to_date(t["departure_at"]), to_date(t["return_at"])
        when = f"{days_pl[dep.weekday()]} {dep:%d.%m} – {days_pl[ret.weekday()]} {ret:%d.%m}"
        lines.append(f'• {city(i["o"])} → {city(i["d"])}: <b>{pln(t["price"])}</b> ({when}) '
                     f'<a href="{link}">sprawdź</a>')
    lines += ["", tags, "<i>Ceny z ostatnich 48 h – sprawdź przed zakupem. Linki partnerskie.</i>"]
    msg = "\n".join(lines)
    if dry_run:
        print("\n" + msg)
        return True
    telegram_send(cfg["bot_token"], cfg["chat_id"], msg)
    time.sleep(1)
    return True


def telegram_digests(cfg, history, lists, dry_run):
    today = date.today()
    posted = history.setdefault("event_posts", {})
    done = 0
    for key, lst in sorted(lists.items(), key=lambda x: x[1]["sort"]):
        if lst["kind"] != "event" or done >= EVENT_MAX_PER_RUN:
            continue
        days_to = (date.fromisoformat(lst["dep"][0]) - today).days
        pkey = key[3:]
        last = posted.get(pkey)
        if not (2 <= days_to <= EVENT_LOOKAHEAD_DAYS):
            continue
        if last and (today - date.fromisoformat(last)).days < EVENT_POST_EVERY_DAYS:
            continue
        d0 = date.fromisoformat(lst["dep"][0]).strftime("%d.%m")
        d1 = date.fromisoformat(lst["ret"][1]).strftime("%d.%m.%Y")
        try:
            post_digest(cfg, f"{lst['emoji']} <b>{lst['name']}</b>",
                        f"Najtańsze loty w obie strony ({d0} – {d1}):",
                        lst["items"][:EVENT_MAX_ITEMS], f"#{lst['tag']} #zestawienie", dry_run)
            posted[pkey] = today.isoformat()
            done += 1
        except Exception as e:  # noqa: BLE001
            print(f"Nie wysłano zestawienia {lst['name']}: {e}")
    wk = lists.get("len:weekend")
    last = posted.get("weekend")
    if wk and not (last and (today - date.fromisoformat(last)).days < EVENT_POST_EVERY_DAYS):
        items = [i for i in wk["items"]
                 if (to_date(i["t"]["departure_at"]) - today).days <= WEEKEND_DAYS_AHEAD][:WEEKEND_MAX_ITEMS]
        if items:
            try:
                post_digest(cfg, "🎒 <b>Weekendowe wypady</b>",
                            "Najtańsze loty na weekend w najbliższych tygodniach:",
                            items, "#weekend #zestawienie", dry_run)
                posted["weekend"] = today.isoformat()
            except Exception as e:  # noqa: BLE001
                print(f"Nie wysłano zestawienia weekendowego: {e}")


# ---------- dodatkowe kanały (np. "Loty z Gdańska", "Loty na Filipiny") ----------
# Konfiguracja w routes.json -> "channels". Każdy kanał: filtr skąd/dokąd, alerty o okazjach i
# regularne zestawienie najtańszych lotów (żeby kanał żył także bez okazji).

def channel_match(ch, o, d):
    if ch.get("origins") and o not in ch["origins"]:
        return False
    if ch.get("countries") and (geo.country(d) or "").upper() not in [c.upper() for c in ch["countries"]]:
        return False
    if ch.get("destinations") and d not in ch["destinations"]:
        return False
    return True


def extra_channels(channels, cfg, history, all_deals, pool, events, dry_run):
    if not channels:
        return
    today = date.today()
    state = history.setdefault("channels", {})
    for ch in channels:
        chat = (ch.get("chat") or "").strip()
        if not chat or "TWOJ" in chat.upper():
            continue
        st = state.setdefault(chat, {"alerts": {}, "digest": None})
        st["alerts"] = {k: v for k, v in st["alerts"].items() if (today - date.fromisoformat(v["d"])).days <= 30}
        ccfg = dict(cfg, chat_id=chat)

        # 1) alerty o okazjach pasujących do kanału
        mine = [x for x in all_deals if channel_match(ch, x["origin"], x["destination"])]
        sent = 0
        for x in mine:
            if sent >= int(ch.get("max_alerts", 3)):
                break
            last = st["alerts"].get(x["key"])
            if last and (today - date.fromisoformat(last["d"])).days < 7 and x["price"] >= last["p"] * 0.95:
                continue
            raw = AVIASALES + x["ticket"].get("link", "")
            try:
                link = partner_links(cfg["token"], cfg["project_id"], cfg["marker"], [raw]).get(raw) or with_marker(raw, cfg["marker"])
            except Exception:  # noqa: BLE001
                link = with_marker(raw, cfg["marker"])
            msg = build_message(x, link, events)
            if dry_run:
                print(f"\n[{chat}]\n" + msg)
            else:
                try:
                    png = make_image(x, chat)
                    if png and len(re.sub(r"<[^>]+>", "", msg)) <= 1024:
                        telegram_send_photo(cfg["bot_token"], chat, png, msg)
                    else:
                        telegram_send(cfg["bot_token"], chat, msg)
                    time.sleep(1)
                except Exception as e:  # noqa: BLE001
                    print(f"[{chat}] nie wysłano alertu: {e}")
                    continue
            st["alerts"][x["key"]] = {"d": today.isoformat(), "p": x["price"]}
            sent += 1

        # 2) regularne zestawienie najtańszych lotów
        every = int(ch.get("digest_days", 3))
        if st.get("digest") and (today - date.fromisoformat(st["digest"])).days < every:
            continue
        cand = [(o, d, t) for o, d, t in pool if channel_match(ch, o, d)
                and to_date(t.get("departure_at")) and (to_date(t["departure_at"]) - today).days >= 2]
        by = ch.get("unique_by", "destination")
        items, seen = [], set()
        for o, d, t in sorted(cand, key=lambda x: x[2]["price"]):
            k = o if by == "origin" else d
            if k in seen:
                continue
            seen.add(k)
            items.append({"o": o, "d": d, "t": slim(t)})
            if len(items) >= int(ch.get("digest_items", 8)):
                break
        if not items:
            continue
        try:
            post_digest(ccfg, f"✈️ <b>{ch.get('name', 'Tanie loty')}</b>",
                        ch.get("intro", "Najtańsze loty w obie strony – ceny sprawdzone dziś:"),
                        items, ch.get("tags", "#tanieloty #zestawienie"), dry_run)
            st["digest"] = today.isoformat()
        except Exception as e:  # noqa: BLE001
            print(f"[{chat}] nie wysłano zestawienia: {e}")


# ---------- strona internetowa (AleOdlot) ----------

def link_template(token, project, marker, history, probe="https://www.aviasales.com/search/WAW0101BUD08011",
                  key=None):
    """Szablon linku partnerskiego z {u} w miejscu adresu docelowego.
    Pozwala tworzyć linki do dowolnej liczby lotów bez pytania API o każdy z osobna."""
    cache = history.setdefault("link_tpl", {})
    key = key or str(project)
    if cache.get(key):
        return cache[key]
    got = partner_links(token, project, marker, [probe], strict=True, shorten=False)
    full = got.get(probe)
    tpl = None
    if full:
        for enc in (urllib.parse.quote(probe, safe=""), urllib.parse.quote_plus(probe), probe):
            if enc in full:
                tpl = full.replace(enc, "{u}")
                break
        if not tpl and re.search(r"[?&]u=", full):
            # Travelpayouts czasem przerabia adres docelowy (np. Kiwi: /deep -> /searchDeep?deeplinkId=...).
            # Link tp.media/r?...&u=<adres> przekierowuje na dowolny adres marki, więc podmieniamy samo u=.
            tpl = re.sub(r"([?&]u=)[^&]*", lambda m: m.group(1) + "{u}", full, count=1)
    if tpl:
        cache[key] = tpl
        history.get("tpl_fail", {}).pop(key, None)
        print(f"[link] szablon linku ({key}): {tpl[:60]}...")
    else:
        history.setdefault("tpl_fail", {})[key] = date.today().isoformat()
        print(f"[link] nie udało się ustalić szablonu linku ({key}): {full}")
    return tpl


def kiwi_template(token, project, marker, history):
    """Szablon linku partnerskiego Kiwi.com (działa, gdy program Kiwi jest podłączony do projektu strony)."""
    # Do szablonu wystarczy dowolny link Kiwi (podmieniamy w nim adres docelowy u=...).
    # Najpierw adres, dla którego Travelpayouts już kiedyś utworzył link (odpowiada od razu);
    # gdy API odpowie "link creation in progress", ponawiamy kilka razy.
    probes = ["https://www.kiwi.com/deep?from=WAW&to=BCN&departure=2027-01-01&return=2027-01-08",
              "https://www.kiwi.com/deep?from=WAW&to=BCN&departure=01-01-2027&return=08-01-2027"]
    for probe in probes:
        for attempt in range(3):
            tpl = link_template(token, project, marker, history, probe=probe, key=f"kiwi:{project}")
            if tpl:
                return tpl
            time.sleep(8)
    return None

SITE_MAX_NEW_LINKS = 500  # ile nowych linków partnerskich generujemy na jedno uruchomienie


def build_site(history, lists, origins, tp_token, marker, project_id, chat_id, pool=(), events=()):
    import site_gen
    site_project = os.environ.get("TP_SITE_PROJECT_ID") or project_id
    site_url = os.environ.get("SITE_URL", "https://aleodlot.github.io/")

    def fly_url(t):
        return AVIASALES + (t.get("link") or "").split("?")[0]

    routes = site_gen.collect(history, origins)
    tickets = [t for v in routes.values() for t in v]
    tickets += [x["t"] for x in history.get("deals_log", [])]
    tickets += [i["t"] for lst in lists.values() for i in lst["items"]]
    # najpierw linki z list i najtańszych terminów (najważniejsze), potem reszta
    priority = [i["t"] for lst in lists.values() for i in lst["items"]]
    priority += [min(v, key=lambda x: x["price"]) for v in routes.values()]
    order = []
    for t in priority + tickets:
        u = fly_url(t)
        if t.get("link") and u not in order:
            order.append(u)
    extras = set()
    for (o, d), v in routes.items():
        best = min(v, key=lambda x: x["price"])
        extras |= {u for _, u in extra_urls(d, best, o)}
    extras |= {u for _, u in SITE_STATIC_URLS}

    cache = history.get("site_links", {})
    tpl = link_template(tp_token, site_project, marker, history)
    ktpl = kiwi_template(tp_token, site_project, marker, history)

    def kiwi_for(o, d, t):
        k = kiwi_url(o, d, t)
        if not (k and ktpl):
            return None
        return ktpl.replace("{u}", urllib.parse.quote(k, safe=""))
    if tpl:
        order = []  # z szablonem nie trzeba pytać API o linki do lotów
    missing_fly = [u for u in order if u not in cache][:SITE_MAX_NEW_LINKS]
    missing_ext = [u for u in sorted(extras) if u not in cache][:max(100, SITE_MAX_NEW_LINKS - len(missing_fly))]
    # marki bez podłączonego programu sprawdzamy ponownie raz na dobę
    today_s = date.today().isoformat()
    fails = {d for d, day in history.get("link_fail", {}).items() if day == today_s}
    missing_ext = [u for u in missing_ext if urllib.parse.urlparse(u).netloc not in fails]
    if missing_fly:
        cache.update(partner_links(tp_token, site_project, marker, missing_fly, strict=True, failed_domains=set()))
    if missing_ext:
        new_fails = set(fails)
        cache.update(partner_links(tp_token, site_project, marker, missing_ext, strict=True, failed_domains=new_fails))
        fails |= new_fails
    history["link_fail"] = {d: today_s for d in fails}
    used = set(order) | extras
    history["site_links"] = {u: v for u, v in cache.items() if u in used}

    cfg = {
        "out_dir": str(BASE / "docs"),
        "site_url": site_url,
        "telegram": chat_id.lstrip("@") if chat_id else "",
        "origins": origins,
        "city": city, "region": region_of,
        "lists": lists,
        "links": history["site_links"],
        "extra_urls": extra_urls,
        "pick_extras": pick_extras,
        "static_links": pick_extras(SITE_STATIC_URLS, history["site_links"]),
        "link_for": (lambda t: tpl.replace("{u}", urllib.parse.quote(fly_url(t), safe=""))) if tpl else
                    (lambda t: history["site_links"].get(fly_url(t)) or with_marker(fly_url(t), marker)),
        "link_tpl": tpl, "marker": marker,
        "kiwi_tpl": ktpl, "kiwi_for": kiwi_for,
        "pool": pool, "events": events,
        "geo_country": geo.country, "name_en": geo.name_en,
    }
    site_gen.build(history, cfg)


# ---------- historia cen (kompaktowa) ----------

def migrate_history(history):
    px = history.setdefault("px", {})
    for k, series in history.pop("prices", {}).items():
        if series:
            px[k] = {"d": series[-1]["d"], "p": [e["p"] for e in series][-30:]}
    history.pop("site_lists", None)
    history.setdefault("alerts", {})
    history.setdefault("latest", {})


def prune_history(history):
    today = date.today()
    keep_px = {k: v for k, v in history["px"].items()
               if (today - date.fromisoformat(v["d"])).days <= 21}
    history["px"] = keep_px
    history["latest"] = {k: v for k, v in history["latest"].items()
                         if (today - date.fromisoformat(v.get("seen", "2000-01-01"))).days <= 3
                         and (v.get("departure_at") or "")[:10] >= today.isoformat()}
    history["alerts"] = {k: v for k, v in history["alerts"].items()
                         if (today - date.fromisoformat(v["d"])).days <= 30}


# ---------- glowna logika ----------

def main():
    load_env()
    geo.load()
    test_mode = "--test" in sys.argv
    dry_run = "--dry" in sys.argv

    tp_token = env("TP_TOKEN")
    marker = env("TP_MARKER")
    project_id = env("TP_PROJECT_ID")
    market = os.environ.get("TP_MARKET", "pl")
    bot_token = env("TG_BOT_TOKEN") if not dry_run else os.environ.get("TG_BOT_TOKEN")
    chat_id = env("TG_CHAT_ID") if not dry_run else os.environ.get("TG_CHAT_ID")
    drop_needed = float(os.environ.get("DROP", "0.30"))
    min_months = int(os.environ.get("MIN_MONTHS", "6"))  # ile miesięcy z cenami potrzeba do "typowej ceny"
    max_alerts = int(os.environ.get("MAX_ALERTS_PER_RUN", "8"))

    routes = load_json(ROUTES_FILE, {})
    origins = routes.get("origins", ["WAW"])
    months = months_ahead(int(routes.get("months_ahead", 12)))
    thresholds = routes.get("thresholds", {})
    events = load_json(EVENTS_FILE, {}).get("events", [])

    if test_mode:
        o, m = origins[0], months[1]
        print(f"Test: loty z {o} w {m}...")
        ts = sweep(tp_token, o, m, market, True)
        print(f"Znaleziono {len(ts)} kierunków. Przykład:",
              json.dumps(ts[:2], ensure_ascii=False, indent=2) if ts else "brak danych")
        telegram_send(bot_token, chat_id, "✅ Bot działa!")
        return

    history = load_json(HISTORY_FILE, {})
    migrate_history(history)
    today = date.today().isoformat()

    best, pool = collect_all(tp_token, origins, months, market)
    print(f"\nRazem: {len(best)} tras×miesięcy, {len({k[1] for k in best})} kierunków, {len(pool)} terminów")

    # Typowa cena trasy = mediana najtańszych cen z kolejnych miesięcy (cały rok do przodu).
    # Dzięki temu "taniej niż zwykle" znaczy naprawdę taniej niż przez większość roku.
    by_route = {}
    for (o, d, m), t in best.items():
        by_route.setdefault((o, d), []).append(float(t["price"]))
    typical = {k: typical_of(v) for k, v in by_route.items() if len(v) >= min_months}
    route_min = {k: min(v) for k, v in by_route.items()}

    deals = []
    for (o, d, m), t in best.items():
        key = f"{o}-{d}-{m}"
        price = float(t["price"])
        history["latest"][key] = dict(slim(t), seen=today)
        entry = history["px"].get(key)
        past = list(entry["p"]) if entry else []
        if entry and entry["d"] == today:
            past = past[:-1]
        history["px"][key] = {"d": today, "p": (past + [price])[-30:]}

        reason, median, drop = None, None, 0.0
        typ = typical.get((o, d))
        if typ:
            median = typ
            drop = (typ - price) / typ
            # okazja = dużo taniej niż typowo w roku ORAZ najtańszy miesiąc na tej trasie
            if drop >= drop_needed and price <= route_min[(o, d)]:
                reason = "spadek"
        limit = thresholds.get(f"{o}-{d}")
        if limit and price <= limit:
            reason = reason or "próg"
        if not reason:
            continue
        last = history["alerts"].get(key)
        if last:
            days = (date.today() - date.fromisoformat(last["d"])).days
            if days < 7 and price >= last["p"] * 0.95:
                continue
        deals.append({"key": key, "origin": o, "destination": d, "price": price,
                      "median": median, "drop": drop, "ticket": t})

    deals.sort(key=lambda x: x["drop"], reverse=True)
    all_deals = list(deals)          # pełna lista - dla dodatkowych kanałów
    deals = deals[:max_alerts]
    print(f"Znalezione okazje: {len(deals)}")

    sent = []
    if deals:
        raw_urls = [AVIASALES + x["ticket"]["link"] for x in deals if x["ticket"].get("link")]
        links = partner_links(tp_token, project_id, marker, raw_urls) if raw_urls else {}
        # Dodatki (Kiwi, hotel, eSIM...) tylko gdy EXTRAS=1 - te programy nie pozwalają
        # na promocję w komunikatorach (Telegram), więc domyślnie są wyłączone.
        use_extras = os.environ.get("EXTRAS", "0") == "1"
        extra = sorted({u for x in deals for _, u in extra_urls(x["destination"], x["ticket"], x["origin"])}) if use_extras else []
        converted = partner_links(tp_token, project_id, marker, extra, strict=True) if extra else {}
        for x in deals:
            raw = AVIASALES + x["ticket"].get("link", "")
            link = links.get(raw, with_marker(raw, marker))
            msg = build_message(x, link, events, extras_line(x["destination"], x["ticket"], converted, x["origin"]))
            if dry_run:
                print("\n" + msg)
                continue
            try:
                png = None
                try:
                    png = make_image(x, chat_id)
                except Exception as e:  # noqa: BLE001
                    print(f"  [grafika] błąd: {e}")
                if png and len(re.sub(r"<[^>]+>", "", msg)) <= 1024:
                    telegram_send_photo(bot_token, chat_id, png, msg)
                else:
                    telegram_send(bot_token, chat_id, msg)
                history["alerts"][x["key"]] = {"d": today, "p": x["price"]}
                sent.append(x)
                log = history.setdefault("deals_log", [])
                log.append({"o": x["origin"], "d": x["destination"], "t": slim(x["ticket"]),
                            "drop": x["drop"], "date": today})
                del log[:-50]
                time.sleep(1)
            except Exception as e:  # noqa: BLE001
                print(f"Nie wysłano alertu {x['key']}: {e}")

    lists = build_lists(pool, events, months)
    print(f"Listy: {', '.join(sorted(lists))}")
    digest_cfg = {"token": tp_token, "marker": marker, "project_id": project_id,
                  "bot_token": bot_token, "chat_id": chat_id}
    telegram_digests(digest_cfg, history, lists, dry_run)
    extra_channels(routes.get("channels", []), digest_cfg, history, all_deals, pool, events, dry_run)

    prune_history(history)
    if os.environ.get("SITE", "1") == "1":
        try:
            build_site(history, lists, origins, tp_token, marker, project_id, chat_id, pool, events)
        except Exception as e:  # noqa: BLE001
            import traceback
            traceback.print_exc()
            print(f"[strona] błąd generowania: {e}")

    # Instagram: ZAWSZE ig_n postów na uruchomienie. Najpierw prawdziwe okazje (alerty),
    # a gdy ich brak - najlepszy lot z Polski względem typowej ceny (kierunek bez powtórek przez 14 dni).
    ig_n = int(os.environ.get("IG_POSTS_PER_RUN", "1"))
    posted = history.setdefault("ig_posted", {})
    posted = {k: v for k, v in posted.items() if (date.today() - date.fromisoformat(v)).days < 14}
    chosen = sorted(sent, key=lambda x: x["drop"], reverse=True)[:ig_n] if ig_n > 0 else []
    if len(chosen) < ig_n:
        used = {x["destination"] for x in chosen} | set(posted)
        pool_pl = []
        for (o, d, m), t in best.items():
            if (geo.country(o) or "").upper() != "PL" or d in used:
                continue
            dep = to_date(t.get("departure_at"))
            typ = typical.get((o, d))
            if not dep or (dep - date.today()).days < 7 or not typ:
                continue
            pool_pl.append((float(t["price"]) / typ, o, d, m, t, typ))
        pool_pl.sort(key=lambda x: x[0])
        for ratio, o, d, m, t, typ in pool_pl:
            if len(chosen) >= ig_n:
                break
            if d in used:
                continue
            used.add(d)
            chosen.append({"key": f"{o}-{d}-{m}", "origin": o, "destination": d, "price": float(t["price"]),
                           "median": typ, "drop": max(0.0, 1 - ratio), "ticket": t})
    for x in chosen:
        posted[x["destination"]] = date.today().isoformat()
    history["ig_posted"] = posted
    queue_instagram(chosen, chat_id, events)

    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, separators=(",", ":")), encoding="utf-8")
    print("Zapisano history.json")


if __name__ == "__main__":
    main()
