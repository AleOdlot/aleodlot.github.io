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


def build_message(deal, link):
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
    lines.append("<i>Ceny zmieniają się szybko – sprawdź przed zakupem. Link partnerski.</i>")
    return "\n".join(lines)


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
                    time.sleep(0.4)  # nie zasypujemy API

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
            msg = build_message(x, link)
            if dry_run:
                print("\n" + msg)
                continue
            try:
                telegram_send(bot_token, chat_id, msg)
                history["alerts"][x["key"]] = {"d": today, "p": x["price"]}
                time.sleep(1)
            except Exception as e:  # noqa: BLE001
                print(f"Nie wysłano alertu {x['key']}: {e}")

    HISTORY_FILE.write_text(json.dumps(history, ensure_ascii=False, indent=1), encoding="utf-8")
    print("Zapisano history.json")


if __name__ == "__main__":
    main()
