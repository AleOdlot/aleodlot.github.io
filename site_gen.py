"""
Generator strony AleOdlot (statyczny HTML w folderze docs/ -> GitHub Pages).

Wywoływany z bot.py po każdym sprawdzeniu cen. Używa danych z history.json:
  history["latest"]     - najnowsza cena dla każdej trasy i miesiąca
  history["deals_log"]  - ostatnie okazje (alerty)
  history["site_lists"] - zestawienia (wydarzenia, weekendy)
"""

import html
import json
import os
import shutil
import statistics
import unicodedata
from datetime import date, datetime
from pathlib import Path

SITE_NAME = "AleOdlot"
GOOGLE_VERIFICATION = "THs09c2bbUbBMa-8AyE8FT9cJ39s3ZrCQjrfMbVqlZM"
TAGLINE = "Tanie loty z Polski i okolic – codziennie sprawdzamy ceny za Ciebie"

FROM_PHRASE = {
    "WAW": "z Warszawy", "KRK": "z Krakowa", "GDN": "z Gdańska", "WRO": "z Wrocławia",
    "KTW": "z Katowic", "POZ": "z Poznania", "PRG": "z Pragi", "BER": "z Berlina",
}
TO_PHRASE = {
    "BKK": "do Bangkoku", "HKT": "na Phuket", "SGN": "do Ho Chi Minh", "HAN": "do Hanoi",
    "DPS": "na Bali", "TYO": "do Tokio", "SEL": "do Seulu", "CMB": "na Sri Lankę",
    "MLE": "na Malediwy", "ZNZ": "na Zanzibar", "DXB": "do Dubaju", "NYC": "do Nowego Jorku",
    "MIA": "do Miami", "CUN": "do Cancún", "LON": "do Londynu", "PAR": "do Paryża",
    "ROM": "do Rzymu", "MIL": "do Mediolanu", "BCN": "do Barcelony", "MAD": "do Madrytu",
    "LIS": "do Lizbony", "ATH": "do Aten", "IST": "do Stambułu", "TCI": "na Teneryfę",
    "RAK": "do Marrakeszu",
}
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
              "sierpnia", "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
              "sierpień", "wrzesień", "październik", "listopad", "grudzień"]


def slug(text):
    t = unicodedata.normalize("NFKD", text.replace("ł", "l").replace("Ł", "L"))
    t = "".join(c for c in t if not unicodedata.combining(c)).lower()
    out = "".join(c if c.isalnum() else "-" for c in t)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-")


def esc(s):
    return html.escape(str(s), quote=True)


# ---------------------------------------------------------------- szablon

CSS = """
:root{--ink:#0f172a;--muted:#64748b;--bg:#f8fafc;--card:#fff;--line:#e2e8f0;
--brand:#4f46e5;--brand2:#06b6d4;--hot:#ef4444;--ok:#16a34a}
*{box-sizing:border-box}body{margin:0;font-family:system-ui,-apple-system,Segoe UI,Roboto,sans-serif;
color:var(--ink);background:var(--bg);line-height:1.5}
a{color:var(--brand);text-decoration:none}a:hover{text-decoration:underline}
.wrap{max-width:1080px;margin:0 auto;padding:0 20px}
header.top{background:#fff;border-bottom:1px solid var(--line)}
header.top .wrap{display:flex;align-items:center;justify-content:space-between;height:64px}
.logo{font-weight:800;font-size:22px;color:var(--ink);white-space:nowrap}td b{white-space:nowrap}.nav{white-space:nowrap}.logo span{color:var(--brand)}
.nav a{margin-left:18px;color:var(--ink);font-weight:500}
.hero{background:linear-gradient(135deg,var(--brand),var(--brand2));color:#fff;padding:48px 0}
.hero h1{margin:0 0 8px;font-size:clamp(28px,4vw,42px);line-height:1.15}
.hero p{margin:0 0 20px;opacity:.92;font-size:18px}
.btn{display:inline-block;background:#fff;color:var(--brand);font-weight:700;padding:12px 20px;
border-radius:999px}.btn:hover{text-decoration:none;opacity:.92}
.btn.dark{background:var(--brand);color:#fff}
section{padding:32px 0}h2{font-size:24px;margin:0 0 16px}
.grid{display:grid;gap:16px;grid-template-columns:repeat(auto-fill,minmax(240px,1fr))}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;
display:flex;flex-direction:column;gap:6px}
.card .route{font-weight:700;font-size:17px}.card .price{font-size:28px;font-weight:800}
.card .meta{color:var(--muted);font-size:14px}
.badge{display:inline-block;background:#fee2e2;color:var(--hot);font-weight:700;font-size:13px;
padding:2px 10px;border-radius:999px;align-self:flex-start}
.card .go{margin-top:auto;padding-top:8px;font-weight:700}
table{width:100%;border-collapse:collapse;background:#fff;border:1px solid var(--line);border-radius:12px;overflow:hidden}
th,td{padding:12px 14px;text-align:left;border-bottom:1px solid var(--line)}th{background:#f1f5f9;font-size:14px}
tr:last-child td{border-bottom:0}.best{background:#f0fdf4}
.extras{display:flex;flex-wrap:wrap;gap:10px;margin:12px 0}
.extras a{background:#eef2ff;padding:8px 14px;border-radius:999px;font-weight:600}
.pills a{display:inline-block;margin:0 8px 8px 0;background:#fff;border:1px solid var(--line);
padding:6px 12px;border-radius:999px;color:var(--ink)}
.tg{background:#e0f2fe;border-radius:16px;padding:20px;display:flex;gap:16px;align-items:center;
justify-content:space-between;flex-wrap:wrap}
.note{color:var(--muted);font-size:14px}
footer{border-top:1px solid var(--line);padding:28px 0;color:var(--muted);font-size:14px;background:#fff}
.crumbs{font-size:14px;color:var(--muted);margin:16px 0 0}
.tiles{display:grid;gap:12px;grid-template-columns:repeat(auto-fill,minmax(200px,1fr))}
.tile{display:flex;gap:12px;align-items:center;background:#fff;border:1px solid var(--line);
border-radius:14px;padding:14px 16px;color:var(--ink)}.tile:hover{border-color:var(--brand);text-decoration:none}
.tile .ti{font-size:26px}section.alt{background:#eef2ff}
.tbl{overflow-x:auto;-webkit-overflow-scrolling:touch}
@media(max-width:600px){.nav a{margin-left:10px;font-size:13px}.logo{font-size:18px}.logo i{display:none}
th,td{padding:10px 8px;font-size:14px}.hide-m{display:none}.hero{padding:32px 0}}
"""


def page(cfg, path, title, description, body, depth):
    root = "../" * depth
    tg = cfg["telegram"]
    canonical = cfg["site_url"].rstrip("/") + "/" + path.replace("index.html", "")
    return f"""<!DOCTYPE html>
<html lang="pl"><head>
<meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{esc(title)}</title>
<meta name="description" content="{esc(description)}">
<link rel="canonical" href="{esc(canonical)}">
<meta name="google-site-verification" content="{GOOGLE_VERIFICATION}">
<meta property="og:title" content="{esc(title)}"><meta property="og:description" content="{esc(description)}">
<meta property="og:type" content="website"><meta property="og:url" content="{esc(canonical)}">
<link rel="stylesheet" href="{root}assets/style.css">
</head><body>
<header class="top"><div class="wrap">
<a class="logo" href="{root}">Ale<span>Odlot</span><i style="font-style:normal"> ✈️</i></a>
<nav class="nav"><a href="{root}weekendy/">Weekendy</a><a href="{root}wydarzenia/">Wydarzenia</a>
<a href="https://t.me/{esc(tg)}" rel="nofollow">Telegram</a></nav>
</div></header>
{body}
<footer><div class="wrap">
<p><b>{SITE_NAME}</b> – codziennie sprawdzamy ceny lotów z Polski, Pragi i Berlina.
Ceny pochodzą z wyszukiwań z ostatnich 48 h i mogą się zmienić – zawsze sprawdź przed zakupem.</p>
<p>Linki na stronie są linkami partnerskimi: jeśli kupisz przez nie bilet, możemy dostać prowizję.
Ty nie płacisz nic więcej.</p>
<p>Aktualizacja: {datetime.now().strftime("%d.%m.%Y %H:%M")}</p>
</div></footer>
</body></html>"""


def pln(v):
    return f"{int(round(v)):,}".replace(",", " ") + " zł"


def nice(iso):
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m.%Y")
    except (TypeError, ValueError):
        return ""


def nice_short(iso):
    try:
        return date.fromisoformat(iso[:10]).strftime("%d.%m")
    except (TypeError, ValueError):
        return ""


def dates_txt(t):
    if t.get("return_at"):
        return f"{nice_short(t['departure_at'])} – {nice(t['return_at'])}"
    return f"{nice(t.get('departure_at'))} (w jedną stronę)"


def airhelp_box(cfg):
    links = dict(cfg.get("static_links", []))
    if "airhelp" not in links:
        return ""
    return f"""<section><div class="wrap"><div class="tg" style="background:#fef3c7">
<div><b>✈️ Lot opóźniony lub odwołany?</b><br>
<span class="note">Przy opóźnieniu ponad 3 h możesz mieć prawo do odszkodowania do 600 € (przepisy UE). Sprawdź za darmo.</span></div>
<a class="btn dark" href="{esc(links['airhelp'])}" rel="nofollow sponsored">Sprawdź odszkodowanie</a>
</div></div></section>"""


def tg_box(cfg):
    return f"""<section><div class="wrap"><div class="tg">
<div><b>🔔 Chcesz dostawać okazje od razu?</b><br>
<span class="note">Alerty o spadkach cen, zestawienia na majówkę, ferie i weekendy – za darmo na Telegramie.</span></div>
<a class="btn dark" href="https://t.me/{esc(cfg['telegram'])}" rel="nofollow">Dołącz do kanału</a>
</div></div></section>"""


# ---------------------------------------------------------------- dane

def collect(history, origins, destinations):
    """routes[(o,d)] = lista biletów (po miesiącach) posortowana po dacie."""
    latest = history.get("latest", {})
    routes = {}
    today = date.today().isoformat()
    for key, t in latest.items():
        try:
            o, d, y, m = key.split("-")
        except ValueError:
            continue
        if o not in origins or d not in destinations:
            continue
        if (t.get("departure_at") or "")[:10] < today:
            continue
        routes.setdefault((o, d), []).append(dict(t, month=f"{y}-{m}"))
    for v in routes.values():
        v.sort(key=lambda x: x["month"])
    return routes


def usual_price(history, o, d):
    vals = []
    for key, series in history.get("prices", {}).items():
        if key.startswith(f"{o}-{d}-"):
            vals += [e["p"] for e in series]
    return statistics.median(vals) if len(vals) >= 5 else None


# ---------------------------------------------------------------- strony

def route_card(cfg, o, d, t, link, href=None, drop=None):
    city = cfg["city"]
    badge = f'<span class="badge">−{drop:.0%}</span>' if drop and drop >= 0.05 else ""
    more = f'<a href="{href}">Więcej terminów →</a>' if href else ""
    return f"""<div class="card">{badge}
<div class="route">{esc(city(o))} → {esc(city(d))}</div>
<div class="price">{pln(t['price'])}</div>
<div class="meta">📅 {esc(dates_txt(t))}</div>
<div class="meta">{'🛫 bez przesiadek' if t.get('transfers') == 0 else f"🔁 przesiadki: {t.get('transfers', '?')}"}</div>
<a class="go" href="{esc(link)}" rel="nofollow sponsored">Sprawdź lot →</a>{more}
</div>"""


def extras_html(cfg, o, d, t):
    items = [f'<a href="{esc(link)}" rel="nofollow sponsored">{esc(label)}</a>'
             for label, link in cfg["pick_extras"](cfg["extra_urls"](d, t, o), cfg["links"])]
    if not items:
        return ""
    return '<h2>Przyda się w podróży</h2><div class="extras">' + "".join(items) + "</div>"


def build(history, cfg):
    out = Path(cfg["out_dir"])
    if out.exists():
        shutil.rmtree(out)
    (out / "assets").mkdir(parents=True)
    (out / "assets" / "style.css").write_text(CSS, encoding="utf-8")
    (out / ".nojekyll").write_text("", encoding="utf-8")

    origins, destinations = cfg["origins"], cfg["destinations"]
    city, link_for = cfg["city"], cfg["link_for"]
    routes = collect(history, origins, destinations)
    urls = []

    def write(path, title, desc, body, depth):
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page(cfg, path, title, desc, body, depth), encoding="utf-8")
        urls.append(path.replace("index.html", ""))

    def route_path(o, d):
        return f"{slug(FROM_PHRASE.get(o, 'z ' + city(o)))}/{slug(city(d))}/index.html"

    # --- strony tras
    cheapest_by_route = {}
    for (o, d), tickets in routes.items():
        best = min(tickets, key=lambda x: x["price"])
        cheapest_by_route[(o, d)] = best
        usual = usual_price(history, o, d)
        frm, to = FROM_PHRASE.get(o, "z " + city(o)), TO_PHRASE.get(d, "do " + city(d))
        rows = []
        for t in tickets:
            cls = ' class="best"' if t is best else ""
            y, m = t["month"].split("-")
            rows.append(f"<tr{cls}><td>{MONTHS_NOM[int(m) - 1].capitalize()} {y}</td>"
                        f"<td><b>{pln(t['price'])}</b></td><td>{esc(dates_txt(t))}</td>"
                        f"<td class='hide-m'>{'bez przesiadek' if t.get('transfers') == 0 else t.get('transfers', '?')}</td>"
                        f'<td><a href="{esc(link_for(t))}" rel="nofollow sponsored">Sprawdź →</a></td></tr>')
        bm = int(best["month"][5:7]) - 1
        intro = (f"Najtańszy lot {frm} {to} w najbliższych miesiącach kosztuje od "
                 f"<b>{pln(best['price'])}</b> (termin: {esc(dates_txt(best))}).")
        if usual:
            intro += f" Zwykle ceny na tej trasie to ok. <b>{pln(usual)}</b>."
        faq = f"""<h2>Najczęstsze pytania</h2>
<p><b>Kiedy najtaniej polecieć {esc(to)}?</b><br>Według naszych danych najniższe ceny są w miesiącu:
{MONTHS_NOM[bm]} {best['month'][:4]} – od {pln(best['price'])}.</p>
<p><b>Ile kosztuje lot {esc(frm)} {esc(to)}?</b><br>W najbliższych miesiącach od {pln(best['price'])}
do {pln(max(x['price'] for x in tickets))} w zależności od terminu.</p>
<p><b>Jak nie przegapić promocji?</b><br>Dołącz do naszego kanału na Telegramie – wysyłamy alert,
gdy cena spada o 30% lub więcej.</p>"""
        body = f"""<div class="hero"><div class="wrap">
<h1>Tanie loty {esc(frm)} {esc(to)}</h1><p>Od {pln(best['price'])} w obie strony · ceny sprawdzane 2× dziennie</p>
<a class="btn" href="{esc(link_for(best))}" rel="nofollow sponsored">Najtańszy termin →</a></div></div>
<section><div class="wrap">
<p class="crumbs"><a href="../../">Strona główna</a> › <a href="../">Loty {esc(frm)}</a></p>
<p>{intro}</p>
<h2>Ceny w kolejnych miesiącach</h2>
<div class="tbl"><table><tr><th>Miesiąc</th><th>Cena od</th><th>Termin</th><th class="hide-m">Przesiadki</th><th></th></tr>{''.join(rows)}</table></div>
<p class="note">Ceny z wyszukiwań z ostatnich 48 h. Mogą się zmienić – sprawdź przed zakupem.</p>
{extras_html(cfg, o, d, best)}
{faq}
</div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
        write(route_path(o, d), f"Tanie loty {frm} {to} od {pln(best['price'])} | {SITE_NAME}",
              f"Tanie loty {frm} {to} od {pln(best['price'])}. Sprawdź ceny w kolejnych miesiącach "
              f"i najtańsze terminy – aktualizowane 2× dziennie.", body, 2)

    # --- strony lotnisk
    for o in origins:
        items = sorted([(d, t) for (oo, d), t in cheapest_by_route.items() if oo == o],
                       key=lambda x: x[1]["price"])
        if not items:
            continue
        frm = FROM_PHRASE.get(o, "z " + city(o))
        cards = "".join(route_card(cfg, o, d, t, link_for(t), href=f"{slug(city(d))}/")
                        for d, t in items)
        body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty {esc(frm)}</h1>
<p>{len(items)} kierunków · najtańszy od {pln(items[0][1]['price'])}</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../">Strona główna</a></p>
<h2>Najtańsze kierunki {esc(frm)}</h2><div class="grid">{cards}</div></div></section>{tg_box(cfg)}"""
        write(f"{slug(frm)}/index.html", f"Tanie loty {frm} – najtańsze kierunki | {SITE_NAME}",
              f"Tanie loty {frm}: {len(items)} kierunków od {pln(items[0][1]['price'])}. "
              f"Azja, Europa, USA – ceny aktualizowane codziennie.", body, 1)

    # --- zestawienia: wydarzenia i weekendy
    today_iso = date.today().isoformat()
    lists = {}
    for k, lst in history.get("site_lists", {}).items():
        items = [i for i in lst.get("items", []) if (i["t"].get("departure_at") or "")[:10] >= today_iso]
        if items:
            lists[k] = dict(lst, items=items)
    ev_links = []
    ev_tiles = []
    for key, lst in sorted(lists.items()):
        if key == "weekend" or not lst.get("items"):
            continue
        s = slug(lst["name"])
        ev_links.append(f'<a href="{s}/">{esc(lst.get("emoji", ""))} {esc(lst["name"])}</a>')
        cheapest = min(i["t"]["price"] for i in lst["items"])
        ev_tiles.append((lst["items"][0]["t"].get("departure_at", ""), f'wydarzenia/{s}/',
                         lst.get("emoji", "🎉"), lst["name"], cheapest))
        cards = "".join(route_card(cfg, i["o"], i["d"], i["t"], link_for(i["t"])) for i in lst["items"])
        body = f"""<div class="hero"><div class="wrap"><h1>{esc(lst.get('emoji', ''))} Loty: {esc(lst['name'])}</h1>
<p>Najtańsze loty w obie strony w tym terminie</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../../">Strona główna</a> › <a href="../">Wydarzenia</a></p>
<div class="grid">{cards}</div><p class="note">Zestawienie z {esc(lst.get('updated', ''))}.</p></div></section>{tg_box(cfg)}"""
        write(f"wydarzenia/{s}/index.html", f"Tanie loty – {lst['name']} | {SITE_NAME}",
              f"Najtańsze loty na {lst['name']} z Polski – zestawienie aktualizowane co tydzień.", body, 2)
    body = f"""<div class="hero"><div class="wrap"><h1>🎉 Loty na wydarzenia</h1>
<p>Ferie, majówka, długie weekendy, sylwester</p></div></div>
<section><div class="wrap"><div class="pills">{''.join(ev_links) or 'Wkrótce pierwsze zestawienia.'}</div></div></section>{tg_box(cfg)}"""
    write("wydarzenia/index.html", f"Tanie loty na ferie, majówkę i długie weekendy | {SITE_NAME}",
          "Najtańsze loty na ferie, majówkę, Wielkanoc i długie weekendy z Polski.", body, 1)

    wk = lists.get("weekend", {})
    cards = "".join(route_card(cfg, i["o"], i["d"], i["t"], link_for(i["t"])) for i in wk.get("items", []))
    body = f"""<div class="hero"><div class="wrap"><h1>🎒 Weekendowe wypady</h1>
<p>Najtańsze loty piątek–niedziela w najbliższych tygodniach</p></div></div>
<section><div class="wrap"><div class="grid">{cards or '<p>Wkrótce pierwsze zestawienie.</p>'}</div></div></section>{tg_box(cfg)}"""
    write("weekendy/index.html", f"Tanie loty na weekend z Polski | {SITE_NAME}",
          "Najtańsze weekendowe wypady z Warszawy, Krakowa, Gdańska i innych miast – aktualizowane co tydzień.",
          body, 1)

    # --- strona główna
    deals = history.get("deals_log", [])[-12:][::-1]
    deal_cards = "".join(route_card(cfg, x["o"], x["d"], x["t"], link_for(x["t"]),
                                    href=route_path(x["o"], x["d"]).replace("index.html", ""),
                                    drop=x.get("drop"))
                         for x in deals if (x["t"].get("departure_at") or "")[:10] >= date.today().isoformat())
    top = sorted(cheapest_by_route.items(), key=lambda x: x[1]["price"])
    by_region = {}
    for (o, d), t in top:
        reg = cfg["region"](d) or "Inne"
        if len(by_region.setdefault(reg, [])) < 6 and all(dd != d for _, dd, _ in by_region[reg]):
            by_region[reg].append((o, d, t))
    region_html = ""
    for reg in ["Europa", "Azja", "Ameryka", "Afryka", "BliskiWschód"]:
        if reg in by_region:
            name = {"BliskiWschód": "Bliski Wschód"}.get(reg, reg)
            region_html += f"<h2>{name}: najtańsze teraz</h2><div class='grid'>" + "".join(
                route_card(cfg, o, d, t, link_for(t), href=route_path(o, d).replace("index.html", ""))
                for o, d, t in by_region[reg]) + "</div><br>"
    def tile(href, icon, title, sub):
        return (f'<a class="tile" href="{href}"><span class="ti">{icon}</span>'
                f'<span><b>{esc(title)}</b><br><span class="note">{esc(sub)}</span></span></a>')

    origin_tiles = ""
    for o in origins:
        n = sum(1 for (oo, _d) in cheapest_by_route if oo == o)
        prices = [t["price"] for (oo, _d), t in cheapest_by_route.items() if oo == o]
        sub = f"{n} kierunków · od {pln(min(prices))}" if prices else "wkrótce"
        origin_tiles += tile(f'{slug(FROM_PHRASE.get(o, "z " + city(o)))}/', "✈️",
                             city(o), sub)
    theme_tiles = ""
    wk_items = lists.get("weekend", {}).get("items", [])
    theme_tiles += tile("weekendy/", "🎒", "Weekendy",
                        f"od {pln(min(i['t']['price'] for i in wk_items))}" if wk_items else "piątek–niedziela")
    for _d, href, icon, name, cheapest in sorted(ev_tiles):
        theme_tiles += tile(href, icon, name, f"od {pln(cheapest)}")
    body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty z Polski – {SITE_NAME}</h1>
<p>{TAGLINE}</p><a class="btn" href="https://t.me/{esc(cfg['telegram'])}" rel="nofollow">🔔 Alerty na Telegramie</a></div></div>
<section><div class="wrap"><h2>✈️ Skąd lecisz?</h2><div class="tiles">{origin_tiles}</div></div></section>
<section class="alt"><div class="wrap"><h2>🗓 Na kiedy?</h2><p class="note">Weekendy, ferie, majówka i inne terminy – najtańsze loty w obie strony.</p>
<div class="tiles">{theme_tiles}</div></div></section>
{f'<section><div class="wrap"><h2>🔥 Najnowsze okazje</h2><div class="grid">{deal_cards}</div></div></section>' if deal_cards else ''}
<section><div class="wrap">{region_html}</div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
    write("index.html", f"{SITE_NAME} – tanie loty z Polski, alerty i okazje",
          "Tanie loty z Warszawy, Krakowa, Gdańska, Wrocławia, Katowic, Poznania, Pragi i Berlina. "
          "Okazje do Azji, Europy i USA – ceny sprawdzane codziennie.", body, 0)

    # --- sitemap + robots
    base = cfg["site_url"].rstrip("/") + "/"
    today = date.today().isoformat()
    sm = "".join(f"<url><loc>{esc(base + u)}</loc><lastmod>{today}</lastmod></url>" for u in urls)
    (out / "sitemap.xml").write_text(
        f'<?xml version="1.0" encoding="UTF-8"?><urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">{sm}</urlset>',
        encoding="utf-8")
    (out / "robots.txt").write_text(f"User-agent: *\nAllow: /\nSitemap: {base}sitemap.xml\n", encoding="utf-8")
    print(f"[strona] wygenerowano {len(urls)} stron w {out}/")
    return len(urls)
