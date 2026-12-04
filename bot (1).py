#!/usr/bin/env python3
"""
Tanie Loty Bot - alerty o tanich lotach na kanal Telegram.

Raz dziennie:
  1. pobiera najtansze ceny z Travelpayouts (Aviasales Data API),
  2. zapisuje je do history.json,
  3. jesli cena spadla o >= 30% wzgledem mediany (albo jest ponizej Twojego progu),
     wysyla alert z linkiem partnerskim na kanal Telegram.

Uzywa tylko standardowej biblioteki Pythona - nic nie trzeba instalowac.

Uruchomienie:
  python bot.py          -> normalne dzialanie
  python bot.py --test   -> test: wysyla wiadomosc testowa i pokazuje przykladowa cene
  python bot.py --dry    -> pokazuje alerty w konsoli, nic nie wysyla
"""

import gzip
import json
import os
import statistics
import sys
import time
import urllib.error
import urllib.parse
import urllib.request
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


def partner_links(token, project_id, marker, urls):
    """Zamienia zwykle linki Aviasales na partnerskie (po 10 na zapytanie).
    Jesli API zawiedzie, dokleja marker recznie."""
    result = {u: with_marker(u, marker) for u in urls}
    for i in range(0, len(urls), 10):
        chunk = urls[i:i + 10]
        payload = {
            "trs": int(project_id),
            "marker": int(marker),
            "shorten": True,
            "links": [{"url": u, "sub_id": "telegram_bot"} for u in chunk],
        }
        try:
            resp = http_json(LINKS_URL, payload, {"X-Access-Token": token})
            for item in resp.get("result", {}).get("links", []):
                if item.get("code") == "success" and item.get("partner_url"):
                    result[item["url"]] = item["partner_url"]
                else:
                    print(f"  [link] nie udało się: {item.get('message')}")
        except Exception as e:  # noqa: BLE001
            print(f"  [link] API linków niedostępne ({e}), używam markera w linku")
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


# ---------- pomocnicze ----------

def city(code):
    return CITY_NAMES.get(code, code)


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


def tag_word(text):
    """Zamienia tekst na hashtag bez spacji i myślników."""
    return "#" + "".join(ch for ch in text if ch.isalnum())


def region_of(code):
    for name, codes in REGIONS.items():
        if code in codes:
            return name
    return None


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


def build_message(deal, link, events=()):
    t = deal["ticket"]
    lines = [f"✈️ <b>{city(deal['origin'])} → {city(deal['destination'])}</b>"]
    price_line = f"💰 <b>{pln(deal['price'])}</b>"
    if deal.get("median"):
        price_line += f" (zwykle ~{pln(deal['median'])}, <b>−{deal['drop']:.0%}</b>)"
    lines.append(price_line)
    dep, ret = nice_date(t.get("departure_at")), nice_date(t.get("return_at"))
    lines.append(f"📅 {dep} – {ret}" if ret else f"📅 {dep} (w jedną stronę)")
    transfers = t.get("transfers")
    if transfers is not None:
        lines.append("🛫 bez przesiadek" if transfers == 0 else f"🔁 przesiadki: {transfers}")
    lines.append(f'👉 <a href="{link}">Sprawdź lot</a>')
    lines.append("")
    lines.append(hashtags(deal["origin"], deal["destination"], t, events))
    lines.append("<i>Ceny zmieniają się szybko – sprawdź przed zakupem. Link partnerski.</i>")
    return "\n".join(lines)


# ---------- zestawienia na wydarzenia (majówka, ferie...) ----------

def months_between(start, end):
    out, y, m = [], start.year, start.month
    while (y, m) <= (end.year, end.month):
        out.append(f"{y}-{m:02d}")
        m += 1
        if m == 13:
            y, m = y + 1, 1
    return out


_RT_CACHE = {}


def round_trips(token, origin, destination, month, market):
    ck = (origin, destination, month)
    if ck in _RT_CACHE:
        return _RT_CACHE[ck]
    _RT_CACHE[ck] = _round_trips(token, origin, destination, month, market)
    time.sleep(0.3)
    return _RT_CACHE[ck]


def _round_trips(token, origin, destination, month, market):
    params = {
        "origin": origin, "destination": destination, "departure_at": month,
        "one_way": "false", "currency": "pln", "sorting": "price",
        "limit": 100, "token": token,
    }
    if market:
        params["market"] = market
    data = http_json(PRICES_URL + "?" + urllib.parse.urlencode(params))
    if not data.get("success"):
        return []
    return data.get("data") or []


def event_digests(cfg, history, dry_run):
    """Raz w tygodniu dla nadchodzących wydarzeń: najtańsze loty w ich terminach."""
    events = cfg["events"]
    today = date.today()
    posted = history.setdefault("event_posts", {})
    done = 0
    for e in sorted(events, key=lambda x: x["dep"][0]):
        if done >= EVENT_MAX_PER_RUN:
            break
        start = date.fromisoformat(e["dep"][0])
        days_to = (start - today).days
        if not (2 <= days_to <= EVENT_LOOKAHEAD_DAYS):
            continue
        key = f"{e['tag']}-{e['dep'][0]}"
        last = posted.get(key)
        if last and (today - date.fromisoformat(last)).days < EVENT_POST_EVERY_DAYS:
            continue

        dests = cfg["destinations"] if e.get("destinations") in (None, "all") else e["destinations"]
        months = months_between(start, date.fromisoformat(e["dep"][1]))
        print(f"\n[wydarzenie] {e['name']}: szukam lotów...")
        found = []
        for o in cfg["origins"]:
            for d in dests:
                best = None
                for m in months:
                    try:
                        tickets = round_trips(cfg["token"], o, d, m, cfg["market"])
                    except Exception as ex:  # noqa: BLE001
                        print(f"  {o}-{d}: błąd {ex}")
                        tickets = []
                    for t in tickets:
                        if in_range(to_date(t.get("departure_at")), e["dep"]) and \
                           in_range(to_date(t.get("return_at")), e["ret"]):
                            if best is None or t["price"] < best["price"]:
                                best = t
                if best:
                    found.append((o, d, best))
        if not found:
            print("  brak lotów w tych terminach (jeszcze)")
            continue

        found.sort(key=lambda x: x[2]["price"])
        found = found[:EVENT_MAX_ITEMS]
        raw = [AVIASALES + t["link"] for _, _, t in found if t.get("link")]
        links = partner_links(cfg["token"], cfg["project_id"], cfg["marker"], raw) if raw else {}

        d0 = date.fromisoformat(e["dep"][0]).strftime("%d.%m")
        d1 = date.fromisoformat(e["ret"][1]).strftime("%d.%m.%Y")
        lines = [f"{e.get('emoji', '✈️')} <b>{e['name']}</b>",
                 f"Najtańsze loty w obie strony ({d0} – {d1}):", ""]
        for o, d, t in found:
            url = AVIASALES + t.get("link", "")
            link = links.get(url, with_marker(url, cfg["marker"]))
            dates = f"{nice_date(t.get('departure_at'))[:5]}–{nice_date(t.get('return_at'))[:5]}"
            lines.append(f'• {city(o)} → {city(d)}: <b>{pln(t["price"])}</b> ({dates}) '
                         f'<a href="{link}">sprawdź</a>')
        lines += ["", f"#{e['tag']} #zestawienie",
                  "<i>Ceny z ostatnich 48 h – sprawdź przed zakupem. Linki partnerskie.</i>"]
        msg = "\n".join(lines)
        if dry_run:
            print("\n" + msg)
            done += 1
            continue
        try:
            telegram_send(cfg["bot_token"], cfg["chat_id"], msg)
            posted[key] = today.isoformat()
            done += 1
            time.sleep(1)
        except Exception as ex:  # noqa: BLE001
            print(f"Nie wysłano zestawienia {e['name']}: {ex}")


def weekend_digest(cfg, history, dry_run):
    """Raz w tygodniu: najtańsze wypady weekendowe w najbliższych tygodniach."""
    today = date.today()
    posted = history.setdefault("event_posts", {})
    last = posted.get("weekend")
    if last and (today - date.fromisoformat(last)).days < EVENT_POST_EVERY_DAYS:
        return
    dests = [d for d in cfg["destinations"] if d in WEEKEND_DESTINATIONS]
    end = date.fromordinal(today.toordinal() + WEEKEND_DAYS_AHEAD)
    months = months_between(today, end)
    print("\n[weekend] szukam wypadów weekendowych...")
    found = []
    for o in cfg["origins"]:
        for d in dests:
            if o == d:
                continue
            best = None
            for m in months:
                try:
                    tickets = round_trips(cfg["token"], o, d, m, cfg["market"])
                except Exception as ex:  # noqa: BLE001
                    print(f"  {o}-{d}: błąd {ex}")
                    tickets = []
                for t in tickets:
                    dep = to_date(t.get("departure_at"))
                    if not dep or not (2 <= (dep - today).days <= WEEKEND_DAYS_AHEAD):
                        continue
                    if is_weekend(t) and (best is None or t["price"] < best["price"]):
                        best = t
            if best:
                found.append((o, d, best))
    if not found:
        print("  brak weekendowych lotów")
        return
    found.sort(key=lambda x: x[2]["price"])
    found = found[:WEEKEND_MAX_ITEMS]
    raw = [AVIASALES + t["link"] for _, _, t in found if t.get("link")]
    links = partner_links(cfg["token"], cfg["project_id"], cfg["marker"], raw) if raw else {}
    days_pl = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
    lines = ["🎒 <b>Weekendowe wypady</b>",
             "Najtańsze loty na weekend w najbliższych tygodniach:", ""]
    for o, d, t in found:
        url = AVIASALES + t.get("link", "")
        link = links.get(url, with_marker(url, cfg["marker"]))
        dep, ret = to_date(t["departure_at"]), to_date(t["return_at"])
        when = f"{days_pl[dep.weekday()]} {dep:%d.%m} – {days_pl[ret.weekday()]} {ret:%d.%m}"
        lines.append(f'• {city(o)} → {city(d)}: <b>{pln(t["price"])}</b> ({when}) '
                     f'<a href="{link}">sprawdź</a>')
    lines += ["", "#weekend #zestawienie",
              "<i>Ceny z ostatnich 48 h – sprawdź przed zakupem. Linki partnerskie.</i>"]
    msg = "\n".join(lines)
    if dry_run:
        print("\n" + msg)
        return
    try:
        telegram_send(cfg["bot_token"], cfg["chat_id"], msg)
        posted["weekend"] = today.isoformat()
    except Exception as ex:  # noqa: BLE001
        print(f"Nie wysłano zestawienia weekendowego: {ex}")


# ---------- glowna logika ----------

def main():
    load_env()
    test_mode = "--test" in sys.argv
    dry_run = "--dry" in sys.argv

    tp_token = env("TP_TOKEN")
    marker = env("TP_MARKER")
    project_id = env("TP_PROJECT_ID")
    market = os.environ.get("TP_MARKET", "pl")
    bot_token = env("TG_BOT_TOKEN") if not dry_run else os.environ.get("TG_BOT_TOKEN")
    chat_id = env("TG_CHAT_ID") if not dry_run else os.environ.get("TG_CHAT_ID")
    drop_needed = float(os.environ.get("DROP", "0.30"))
    min_history = int(os.environ.get("MIN_HISTORY_DAYS", "7"))
    max_alerts = int(os.environ.get("MAX_ALERTS_PER_RUN", "8"))

    routes = load_json(ROUTES_FILE, {})
    origins = routes.get("origins", ["WAW"])
    destinations = routes.get("destinations", [])
    months = months_ahead(int(routes.get("months_ahead", 6)))
    thresholds = routes.get("thresholds", {})
    one_way = bool(routes.get("one_way", False))
    events = load_json(EVENTS_FILE, {}).get("events", [])

    if test_mode:
        o, d, m = origins[0], destinations[0], months[1]
        print(f"Test: szukam najtańszego lotu {o} → {d} w {m}...")
        t = cheapest_ticket(tp_token, o, d, m, market, one_way)
        print("Wynik:", json.dumps(t, ensure_ascii=False, indent=2) if t else
              "brak danych (spróbuj innej trasy albo ustaw TP_MARKET= pusty w .env)")
        telegram_send(bot_token, chat_id, "✅ Bot działa! Wkrótce pierwsze okazje lotnicze.")
        print("Wiadomość testowa wysłana na Telegram.")
        return

    history = load_json(HISTORY_FILE, {"prices": {}, "alerts": {}})
    today = date.today().isoformat()
    deals = []

    total = len(origins) * len(destinations) * len(months)
    n = 0
    for o in origins:
        for d in destinations:
            if o == d:
                continue
            for m in months:
                n += 1
                key = f"{o}-{d}-{m}"
                try:
                    t = cheapest_ticket(tp_token, o, d, m, market, one_way)
                except urllib.error.HTTPError as e:
                    print(f"[{n}/{total}] {key}: błąd HTTP {e.code}")
                    if e.code == 401:
                        sys.exit("BŁĄD: zły TP_TOKEN.")
                    time.sleep(2)
                    continue
                except Exception as e:  # noqa: BLE001
                    print(f"[{n}/{total}] {key}: błąd {e}")
                    continue
                finally:
                    time.sleep(0.3)  # nie zasypujemy API

                if not t or not t.get("price"):
                    continue
                price = float(t["price"])
                print(f"[{n}/{total}] {key}: {pln(price)}")

                series = history["prices"].setdefault(key, [])
                past = [e["p"] for e in series if e["d"] != today]
                series[:] = [e for e in series if e["d"] != today] + [{"d": today, "p": price}]
                series[:] = series[-90:]

                reason, median, drop = None, None, 0.0
                if len(past) >= min_history:
                    median = statistics.median(past)
                    drop = (median - price) / median if median else 0
                    if drop >= drop_needed:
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
                        continue  # juz informowalismy o podobnej cenie

                deals.append({
                    "key": key, "origin": o, "destination": d, "price": price,
                    "median": median, "drop": drop, "ticket": t,
                })

    deals.sort(key=lambda x: x["drop"], reverse=True)
    deals = deals[:max_alerts]
    print(f"\nZnalezione okazje: {len(deals)}")

    if deals:
        raw_urls = [AVIASALES + x["ticket"]["link"] for x in deals if x["ticket"].get("link")]
        links = partner_links(tp_token, project_id, marker, raw_urls) if raw_urls else {}
        for x in deals:
            raw = AVIASALES + x["ticket"].get("link", "")
            link = links.get(raw, with_marker(raw, marker))
            msg = build_message(x, link, events)
            if dry_run:
                print("\n" + msg)
                continue
            try:
                telegram_send(bot_token, chat_id, msg)
                history["alerts"][x["key"]] = {"d": today, "p": x["price"]}
                time.sleep(1)
            except Exception as e:  # noqa: BLE001
                print(f"Nie wysłano alertu {x['key']}: {e}")

    digest_cfg = {
        "events": events, "origins": origins, "destinations": destinations,
        "token": tp_token, "market": market, "marker": marker,
        "project_id": project_id, "bot_token": bot_token, "chat_id": chat_id,
    }
    if events:
        event_digests(digest_cfg, history, dry_run)
    weekend_digest(digest_cfg, history, dry_run)

    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Zapisano history.json")


if __name__ == "__main__":
    main()
