"""
Generator strony AleOdlot (statyczny HTML w folderze docs/ -> GitHub Pages).

Wywoływany z bot.py po każdym sprawdzeniu cen. Używa danych z history.json:
  history["latest"]     - najnowsza cena dla każdej trasy i miesiąca
  history["deals_log"]  - ostatnie okazje (alerty)
  cfg["lists"]          - zestawienia (wydarzenia, miesiące, długość wyjazdu)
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
    "RZE": "z Rzeszowa", "SZZ": "ze Szczecina", "LCJ": "z Łodzi", "LUZ": "z Lublina",
    "BZG": "z Bydgoszczy", "VIE": "z Wiednia", "BUD": "z Budapesztu",
}
TO_PHRASE = {
    "BKK": "do Bangkoku", "HKT": "na Phuket", "SGN": "do Ho Chi Minh", "HAN": "do Hanoi",
    "DPS": "na Bali", "TYO": "do Tokio", "SEL": "do Seulu", "CMB": "na Sri Lankę",
    "MLE": "na Malediwy", "ZNZ": "na Zanzibar", "DXB": "do Dubaju", "NYC": "do Nowego Jorku",
    "MIA": "do Miami", "CUN": "do Cancún", "LON": "do Londynu", "PAR": "do Paryża",
    "ROM": "do Rzymu", "MIL": "do Mediolanu", "BCN": "do Barcelony", "MAD": "do Madrytu",
    "LIS": "do Lizbony", "ATH": "do Aten", "IST": "do Stambułu", "TCI": "na Teneryfę",
    "RAK": "do Marrakeszu", "NAP": "do Neapolu", "VCE": "do Wenecji", "CPH": "do Kopenhagi",
    "OSL": "do Oslo", "STO": "do Sztokholmu", "AMS": "do Amsterdamu", "BRU": "do Brukseli",
    "DUB": "do Dublina", "EDI": "do Edynburga", "MLA": "na Maltę", "LCA": "na Cypr (Larnaka)",
    "PFO": "na Cypr (Pafos)", "HER": "na Kretę (Heraklion)", "CHQ": "na Kretę (Chania)",
    "RHO": "na Rodos", "CFU": "na Korfu", "AGP": "do Malagi", "ALC": "do Alicante",
    "PMI": "na Majorkę", "VLC": "do Walencji", "SVQ": "do Sewilli", "OPO": "do Porto",
    "FAO": "do Faro", "FNC": "na Maderę", "LPA": "na Gran Canarię", "ACE": "na Lanzarote",
    "FUE": "na Fuerteventurę", "NCE": "do Nicei", "CTA": "na Sycylię (Katania)",
    "PMO": "do Palermo", "BRI": "do Bari", "SPU": "do Splitu", "DBV": "do Dubrownika",
    "TIA": "do Tirany", "SOF": "do Sofii", "BOJ": "do Burgas", "TBS": "do Tbilisi",
    "KUT": "do Kutaisi", "EVN": "do Erywania", "HRG": "do Hurghady", "SSH": "do Szarm el-Szejk",
    "CAI": "do Kairu", "AGA": "do Agadiru", "AMM": "do Ammanu", "TLV": "do Tel Awiwu",
    "KBV": "do Krabi", "SIN": "do Singapuru", "KUL": "do Kuala Lumpur", "HKG": "do Hongkongu",
    "CHI": "do Chicago", "LAX": "do Los Angeles", "YTO": "do Toronto", "PUJ": "na Dominikanę",
    "HAV": "na Kubę", "REK": "na Islandię", "BER": "do Berlina", "VIE": "do Wiednia",
    "BUD": "do Budapesztu", "PRG": "do Pragi", "WAW": "do Warszawy", "KRK": "do Krakowa",
    "MXP": "do Mediolanu", "BGY": "do Bergamo",
}
MONTHS_GEN = ["stycznia", "lutego", "marca", "kwietnia", "maja", "czerwca", "lipca",
              "sierpnia", "września", "października", "listopada", "grudnia"]
MONTHS_NOM = ["styczeń", "luty", "marzec", "kwiecień", "maj", "czerwiec", "lipiec",
              "sierpień", "wrzesień", "październik", "listopad", "grudzień"]


def slug(text):
    """Adres strony tylko z małych liter a-z, cyfr i myślników."""
    t = str(text).replace("ł", "l").replace("Ł", "L").replace("ß", "ss").replace("đ", "d").replace("Đ", "D").replace("ı", "i")
    t = unicodedata.normalize("NFKD", t).encode("ascii", "ignore").decode("ascii").lower()
    out = "".join(c if c.isalnum() else "-" for c in t)
    while "--" in out:
        out = out.replace("--", "-")
    return out.strip("-") or "x"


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
<nav class="nav"><a href="{root}kiedy/">Kiedy?</a><a href="{root}jak-dlugo/weekend/">Weekendy</a>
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

def collect(history, origins):
    """routes[(o,d)] = lista biletów (po miesiącach) posortowana po dacie."""
    latest = history.get("latest", {})
    routes = {}
    today = date.today().isoformat()
    for key, t in latest.items():
        try:
            o, d, y, m = key.split("-")
        except ValueError:
            continue
        if o not in origins or (t.get("departure_at") or "")[:10] < today:
            continue
        routes.setdefault((o, d), []).append(dict(t, month=f"{y}-{m}"))
    for v in routes.values():
        v.sort(key=lambda x: x["month"])
    return routes


def usual_price(history, o, d):
    vals = []
    for key, e in history.get("px", {}).items():
        if key.startswith(f"{o}-{d}-"):
            vals += e["p"]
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

    origins = cfg["origins"]
    city, link_for = cfg["city"], cfg["link_for"]
    routes = collect(history, origins)
    lists = cfg.get("lists", {})
    urls = []

    def write(path, title, desc, body, depth):
        f = out / path
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(page(cfg, path, title, desc, body, depth), encoding="utf-8")
        urls.append(path.replace("index.html", ""))

    def frm_of(o):
        return FROM_PHRASE.get(o, "z " + city(o))

    used_slugs = {}

    def dest_slug(o, d):
        key = (o, d)
        if key not in used_slugs:
            base = slug(city(d))
            if base == "x" or any(v == base for (oo, _), v in used_slugs.items() if oo == o):
                base = f"{base}-{d.lower()}" if base != "x" else d.lower()
            used_slugs[key] = base
        return used_slugs[key]

    def route_path(o, d):
        return f"{slug(frm_of(o))}/{dest_slug(o, d)}/index.html"

    def route_title(o, d):
        to = TO_PHRASE.get(d)
        return f"{frm_of(o)} {to}" if to else f"{frm_of(o)} – {city(d)}"

    def list_path(key, lst):
        kind = lst["kind"]
        if kind == "event":
            return f"wydarzenia/{slug(lst['name'])}/index.html"
        if kind == "month":
            return f"miesiace/{slug(lst['name'])}/index.html"
        return f"jak-dlugo/{lst['slug']}/index.html"

    # --- strony tras
    cheapest_by_route = {}
    for (o, d), tickets in routes.items():
        best = min(tickets, key=lambda x: x["price"])
        cheapest_by_route[(o, d)] = best
        usual = usual_price(history, o, d)
        rt = route_title(o, d)
        pair = f"{city(o)} – {city(d)}"
        rows = []
        for t in tickets:
            cls = ' class="best"' if t is best else ""
            y, m = t["month"].split("-")
            rows.append(f"<tr{cls}><td>{MONTHS_NOM[int(m) - 1].capitalize()} {y}</td>"
                        f"<td><b>{pln(t['price'])}</b></td><td>{esc(dates_txt(t))}</td>"
                        f"<td class='hide-m'>{'bez przesiadek' if t.get('transfers') == 0 else t.get('transfers', '?')}</td>"
                        f'<td><a href="{esc(link_for(t))}" rel="nofollow sponsored">Sprawdź →</a></td></tr>')
        bm = int(best["month"][5:7]) - 1
        intro = (f"Najtańszy lot na trasie {esc(pair)} w najbliższych miesiącach kosztuje od "
                 f"<b>{pln(best['price'])}</b> (termin: {esc(dates_txt(best))}).")
        if usual:
            intro += f" Zwykle ceny na tej trasie to ok. <b>{pln(usual)}</b>."
        faq = f"""<h2>Najczęstsze pytania</h2>
<p><b>Kiedy najtaniej lecieć na trasie {esc(pair)}?</b><br>Według naszych danych najniższe ceny są w miesiącu:
{MONTHS_NOM[bm]} {best['month'][:4]} – od {pln(best['price'])}.</p>
<p><b>Ile kosztuje lot {esc(pair)}?</b><br>W najbliższych miesiącach od {pln(best['price'])}
do {pln(max(x['price'] for x in tickets))} w obie strony, w zależności od terminu.</p>
<p><b>Jak nie przegapić promocji?</b><br>Dołącz do naszego kanału na Telegramie – wysyłamy alert,
gdy cena spada o 30% lub więcej.</p>"""
        body = f"""<div class="hero"><div class="wrap">
<h1>Tanie loty {esc(rt)}</h1><p>Od {pln(best['price'])} w obie strony · ceny sprawdzane 2× dziennie</p>
<a class="btn" href="{esc(link_for(best))}" rel="nofollow sponsored">Najtańszy termin →</a></div></div>
<section><div class="wrap">
<p class="crumbs"><a href="../../">Strona główna</a> › <a href="../">Loty {esc(frm_of(o))}</a></p>
<p>{intro}</p>
<h2>Ceny w kolejnych miesiącach</h2>
<div class="tbl"><table><tr><th>Miesiąc</th><th>Cena od</th><th>Termin</th><th class="hide-m">Przesiadki</th><th></th></tr>{''.join(rows)}</table></div>
<p class="note">Ceny z wyszukiwań z ostatnich 48 h. Mogą się zmienić – sprawdź przed zakupem.</p>
{extras_html(cfg, o, d, best)}
{faq}
</div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
        write(route_path(o, d), f"Tanie loty {rt} od {pln(best['price'])} | {SITE_NAME}",
              f"Tanie loty {rt} od {pln(best['price'])}. Sprawdź ceny w kolejnych miesiącach "
              f"i najtańsze terminy – aktualizowane 2× dziennie.", body, 2)

    region_order = ["Europa", "Azja", "Ameryka", "Afryka", "BliskiWschód", "Oceania", "Inne"]
    region_name = {"BliskiWschód": "Bliski Wschód", "Inne": "Pozostałe"}

    # --- strony lotnisk (kierunki pogrupowane po regionach)
    for o in origins:
        items = sorted([(d, t) for (oo, d), t in cheapest_by_route.items() if oo == o],
                       key=lambda x: x[1]["price"])
        if not items:
            continue
        frm = frm_of(o)
        groups = {}
        for d, t in items:
            groups.setdefault(cfg["region"](d) or "Inne", []).append((d, t))
        jump = " ".join(f'<a href="#{slug(r)}">{region_name.get(r, r)} ({len(groups[r])})</a>'
                        for r in region_order if r in groups)
        sections = ""
        for r in region_order:
            if r in groups:
                sections += (f'<h2 id="{slug(r)}">{region_name.get(r, r)}</h2><div class="grid">'
                             + "".join(route_card(cfg, o, d, t, link_for(t), href=f"{dest_slug(o, d)}/")
                                       for d, t in groups[r]) + "</div><br>")
        body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty {esc(frm)}</h1>
<p>{len(items)} kierunków · najtańszy od {pln(items[0][1]['price'])}</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../">Strona główna</a></p>
<div class="pills">{jump}</div>{sections}</div></section>{tg_box(cfg)}"""
        write(f"{slug(frm)}/index.html", f"Tanie loty {frm} – {len(items)} kierunków | {SITE_NAME}",
              f"Tanie loty {frm}: {len(items)} kierunków od {pln(items[0][1]['price'])}. "
              f"Europa, Azja, Ameryka – ceny aktualizowane codziennie.", body, 1)

    # --- listy: wydarzenia, miesiące, długość wyjazdu
    groups_meta = [
        ("event", "🎉 Wydarzenia", "Ferie, majówka, długie weekendy, święta"),
        ("month", "🗓 Miesiące", "Najtańsze loty w danym miesiącu"),
        ("length", "⏱ Na jak długo", "Weekend, tydzień albo dłuższy wyjazd"),
    ]
    tiles_by_kind = {"event": [], "month": [], "length": []}
    for key, lst in sorted(lists.items(), key=lambda x: (x[1]["kind"], x[1]["sort"])):
        path = list_path(key, lst)
        cheapest = min(i["t"]["price"] for i in lst["items"])
        sub = lst.get("sub", "")
        tiles_by_kind[lst["kind"]].append((path.replace("index.html", ""), lst["emoji"], lst["name"],
                                           (sub + " · " if sub else "") + f"od {pln(cheapest)}"))
        cards = "".join(route_card(cfg, i["o"], i["d"], i["t"], link_for(i["t"]),
                                   href="../../" + route_path(i["o"], i["d"]).replace("index.html", ""))
                        for i in lst["items"])
        if lst["kind"] == "event":
            h1, lead = f"Tanie loty: {lst['name']}", "Najtańsze loty w obie strony w tym terminie"
            desc = f"Najtańsze loty na {lst['name']} z Polski – {len(lst['items'])} kierunków, aktualizowane codziennie."
        elif lst["kind"] == "month":
            h1, lead = f"Tanie loty – {lst['name']}", "Najtańsze kierunki z wylotem w tym miesiącu"
            desc = f"Tanie loty z Polski – {lst['name']}: {len(lst['items'])} najtańszych kierunków w obie strony."
        else:
            h1, lead = f"Tanie loty: {lst['name']}", lst.get("sub", "")
            desc = f"Tanie loty na {lst['name'].lower()} z Polski – najtańsze kierunki, aktualizowane codziennie."
        body = f"""<div class="hero"><div class="wrap"><h1>{esc(lst['emoji'])} {esc(h1)}</h1>
<p>{esc(lead)}</p></div></div>
<section><div class="wrap"><p class="crumbs"><a href="../../">Strona główna</a> › <a href="../../kiedy/">Kiedy?</a></p>
<div class="grid">{cards}</div></div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
        write(path, f"{h1} | {SITE_NAME}", desc, body, 2)

    def tile(href, icon, title, sub):
        return (f'<a class="tile" href="{href}"><span class="ti">{icon}</span>'
                f'<span><b>{esc(title)}</b><br><span class="note">{esc(sub)}</span></span></a>')

    def kiedy_html(prefix):
        html_ = ""
        for kind, title, note in groups_meta:
            if tiles_by_kind[kind]:
                html_ += (f'<h3 style="margin:18px 0 6px">{title}</h3><p class="note" style="margin:0 0 10px">{note}</p>'
                          '<div class="tiles">' + "".join(tile(prefix + h, ic, n, sb)
                                                       for h, ic, n, sb in tiles_by_kind[kind]) + "</div>")
        return html_ or "<p>Wkrótce pierwsze zestawienia.</p>"

    body = f"""<div class="hero"><div class="wrap"><h1>🗓 Kiedy lecisz?</h1>
<p>Wybierz termin: wydarzenie, miesiąc albo długość wyjazdu</p></div></div>
<section><div class="wrap">{kiedy_html("../")}</div></section>{tg_box(cfg)}"""
    write("kiedy/index.html", f"Tanie loty – ferie, majówka, weekendy, miesiące | {SITE_NAME}",
          "Najtańsze loty na ferie, majówkę, weekend, tydzień lub dłużej – i w każdym miesiącu.", body, 1)
    # stare adresy -> przekierowanie
    for old, new in (("weekendy/index.html", "../jak-dlugo/weekend/"), ("wydarzenia/index.html", "../kiedy/")):
        f = out / old
        f.parent.mkdir(parents=True, exist_ok=True)
        f.write_text(f'<!DOCTYPE html><meta charset="utf-8"><meta http-equiv="refresh" content="0; url={new}">'
                     f'<link rel="canonical" href="{new}"><a href="{new}">Przejdź dalej</a>', encoding="utf-8")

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
        if len(by_region.setdefault(reg, [])) < 8 and all(dd != d for _, dd, _ in by_region[reg]):
            by_region[reg].append((o, d, t))
    region_html = ""
    for reg in region_order:
        if reg in by_region:
            region_html += f"<h2>{region_name.get(reg, reg)}: najtańsze teraz</h2><div class='grid'>" + "".join(
                route_card(cfg, o, d, t, link_for(t), href=route_path(o, d).replace("index.html", ""))
                for o, d, t in by_region[reg]) + "</div><br>"

    origin_tiles = ""
    for o in origins:
        prices = [t["price"] for (oo, _d), t in cheapest_by_route.items() if oo == o]
        sub = f"{len(prices)} kierunków · od {pln(min(prices))}" if prices else "wkrótce"
        origin_tiles += tile(f'{slug(frm_of(o))}/', "✈️", city(o), sub)
    n_dest = len({d for (_o, d) in cheapest_by_route})
    body = f"""<div class="hero"><div class="wrap"><h1>Tanie loty z Polski – {SITE_NAME}</h1>
<p>{TAGLINE} · {n_dest} kierunków</p><a class="btn" href="https://t.me/{esc(cfg['telegram'])}" rel="nofollow">🔔 Alerty na Telegramie</a></div></div>
<section><div class="wrap"><h2>✈️ Skąd lecisz?</h2><div class="tiles">{origin_tiles}</div></div></section>
<section class="alt"><div class="wrap"><h2>🗓 Kiedy?</h2>{kiedy_html("")}</div></section>
{f'<section><div class="wrap"><h2>🔥 Najnowsze okazje</h2><div class="grid">{deal_cards}</div></div></section>' if deal_cards else ''}
<section><div class="wrap">{region_html}</div></section>{airhelp_box(cfg)}{tg_box(cfg)}"""
    write("index.html", f"{SITE_NAME} – tanie loty z Polski, alerty i okazje",
          f"Tanie loty z Polski, Pragi, Berlina i okolic do {n_dest} kierunków. "
          "Okazje na ferie, majówkę, weekendy – ceny sprawdzane codziennie.", body, 0)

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
