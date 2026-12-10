"""Zaangażowanie na Instagramie AleOdlot.

  python reels/ig_engage.py comments      -> odpowiada na komentarze "LOT": wiadomość prywatna z linkiem
                                             + krótka odpowiedź pod komentarzem
  python reels/ig_engage.py story-make    -> robi grafikę relacji "Okazja dnia" (out/story.jpg)
  python reels/ig_engage.py story-publish -> publikuje relację (adres obrazka w STORY_URL)

Sekrety: IG_TOKEN, IG_USER_ID (te same co dla rolek). Opcjonalnie PIXABAY_API_KEY (zdjęcie w tle relacji).
"""
import json, os, random, re, sys, time, urllib.error, urllib.parse, urllib.request
from datetime import date, datetime, timedelta, timezone

HERE = os.path.dirname(os.path.abspath(__file__))
GRAPH = f"https://{os.environ.get('IG_API_HOST', 'graph.facebook.com')}/v25.0"
SITE = os.environ.get("SITE_URL", "https://aleodlot.github.io/").rstrip("/") + "/"
DONE_FILE = os.path.join(HERE, "comments_done.json")
STORY_STATE = os.path.join(HERE, "story_state.json")
KEYWORD = os.environ.get("IG_KEYWORD", "lot")
PL_ORIGINS = {"WAW", "WMI", "KRK", "KTW", "GDN", "WRO", "POZ", "RZE", "SZZ", "LCJ", "LUZ", "BZG"}
UA = {"User-Agent": "AleOdlot/1.0"}


# ---------------------------------------------------------------- HTTP
def api(method, path, params=None, body=None):
    token = os.environ["IG_TOKEN"]
    url = f"{GRAPH}/{path}"
    if params:
        url += "?" + urllib.parse.urlencode(params)
    data, headers = None, {"Authorization": f"Bearer {token}", **UA}
    if body is not None:
        data = json.dumps(body).encode()
        headers["Content-Type"] = "application/json"
    req = urllib.request.Request(url, data=data, headers=headers, method=method)
    try:
        with urllib.request.urlopen(req, timeout=60) as r:
            return json.load(r)
    except urllib.error.HTTPError as e:
        raise RuntimeError(f"{e.code} {e.read().decode(errors='ignore')[:300]}") from None


def load(path, default):
    try:
        with open(path, encoding="utf-8") as f:
            return json.load(f)
    except FileNotFoundError:
        return default


def save(path, obj):
    with open(path, "w", encoding="utf-8") as f:
        json.dump(obj, f, ensure_ascii=False, indent=1)


# ---------------------------------------------------------------- 1. komentarze "LOT"
def is_keyword(text):
    """Cały komentarz to słowo LOT (wielkość liter, emoji i znaki interpunkcyjne bez znaczenia)."""
    t = re.sub(r"[\W_]+", " ", text or "").strip().lower()
    return t == KEYWORD or t in (KEYWORD + " " + KEYWORD, KEYWORD + " pls", KEYWORD + " prosze")


def link_for(caption):
    """Z opisu bierzemy linijkę '📍 Miasto' i linkujemy do wyszukiwarki na stronie."""
    m = re.search(r"📍\s*([^\n#]+)", caption or "")
    if not m:
        return SITE
    return SITE + "szukaj/?q=" + urllib.parse.quote(m.group(1).strip())


def dm_text(caption):
    m = re.search(r"📍\s*([^\n#]+)", caption or "")
    where = f" {m.group(1).strip()}" if m else ""
    return (f"Hej! 👋 Dzięki za komentarz. Oto aktualne tanie loty{(' – ' + where.strip()) if where else ''}:\n"
            f"{link_for(caption)}\n\n"
            "Ceny zmieniają się szybko, więc warto sprawdzić od razu ✈️\n"
            "Chcesz alerty o okazjach na telefon? Dołącz na Telegramie: https://t.me/tanielotypl")


def comments():
    uid = os.environ["IG_USER_ID"]
    done = set(load(DONE_FILE, []))
    me = api("GET", uid, {"fields": "username"}).get("username", "")
    since = datetime.now(timezone.utc) - timedelta(days=6)   # prywatna odpowiedź możliwa do 7 dni
    media = api("GET", f"{uid}/media", {"fields": "id,caption,timestamp", "limit": 20}).get("data", [])
    new, sent, failed = 0, 0, 0
    for m in media:
        ts = datetime.strptime(m["timestamp"], "%Y-%m-%dT%H:%M:%S%z")
        if ts < since:
            continue
        cs = api("GET", f"{m['id']}/comments", {"fields": "id,text,username,timestamp", "limit": 50}).get("data", [])
        for c in cs:
            if c["id"] in done or c.get("username") == me or not is_keyword(c.get("text")):
                continue
            new += 1
            done.add(c["id"])   # zapisujemy od razu, żeby nigdy nie wysłać komuś 2 razy
            try:
                api("POST", f"{uid}/messages", body={"recipient": {"comment_id": c["id"]},
                                                     "message": {"text": dm_text(m.get("caption"))}})
                sent += 1
                reply = random.choice(["Wysłane! 📩 Sprawdź wiadomości", "Poszło na priv! 📩",
                                       "Link już czeka w wiadomościach ✈️📩"])
                reply += " (jeśli nie widzisz, zajrzyj do folderu „Prośby”)"
            except RuntimeError as e:
                failed += 1
                print(f"  [DM] nie wysłano do @{c.get('username')}: {e}")
                reply = "Link do okazji znajdziesz w bio 👆✈️"
            try:
                api("POST", f"{c['id']}/replies", {"message": reply})
            except RuntimeError as e:
                print(f"  [odpowiedź] błąd: {e}")
            time.sleep(2)
    save(DONE_FILE, sorted(done)[-3000:])
    print(f"Nowe komentarze '{KEYWORD.upper()}': {new}, wysłane wiadomości: {sent}, błędy: {failed}")


# ---------------------------------------------------------------- 2. relacja "Okazja dnia"
def http_json(url):
    with urllib.request.urlopen(urllib.request.Request(url, headers=UA), timeout=60) as r:
        return json.load(r)


def pick_deal(state):
    D = http_json(SITE + "data/search.json")
    today = date.today()
    recent = {x["d"] for x in state.get("history", [])[-7:]}
    cands = []
    for o, d, a, b, p, tr, path, dc in D["t"]:
        try:
            dep = date.fromisoformat(a)
        except ValueError:
            continue
        if o not in PL_ORIGINS or (dep - today).days < 5 or d in recent or d not in D["d"]:
            continue
        cands.append((-(dc or 0), p, o, d, a, b, p, tr, dc))
    if not cands:
        return None
    cands.sort()
    _, _, o, d, a, b, p, tr, dc = cands[0]
    return {"o": o, "d": d, "a": a, "b": b, "p": p, "tr": tr, "dc": dc,
            "from": D["o"][o][1], "city": D["d"][d][0], "en": D["d"][d][1]}


def background(deal, W, H):
    from PIL import Image, ImageEnhance, ImageFilter
    key = os.environ.get("PIXABAY_API_KEY")
    if key:
        try:
            q = urllib.parse.urlencode({"key": key, "q": deal["en"], "image_type": "photo",
                                        "orientation": "vertical", "safesearch": "true", "per_page": 20})
            hits = http_json("https://pixabay.com/api/?" + q).get("hits", [])
            hits = [h for h in hits if deal["en"].split()[0].lower() in h.get("tags", "").lower()] or hits
            if hits:
                import io
                h = random.choice(hits[:6])
                raw = urllib.request.urlopen(urllib.request.Request(h["largeImageURL"], headers=UA), timeout=60).read()
                im = Image.open(io.BytesIO(raw)).convert("RGB")
                s = max(W / im.width, H / im.height)
                im = im.resize((int(im.width * s) + 1, int(im.height * s) + 1), Image.LANCZOS)
                l, t = (im.width - W) // 2, (im.height - H) // 2
                im = im.crop((l, t, l + W, t + H)).filter(ImageFilter.GaussianBlur(1.5))
                return ImageEnhance.Brightness(im).enhance(0.55), h.get("user", "")
        except Exception as e:  # noqa: BLE001
            print("  [tło] brak zdjęcia:", e)
    import numpy as np
    y, x = np.mgrid[0:H, 0:W]
    t = np.clip((x / W * .5 + y / H * .7) / 1.2, 0, 1)[..., None]
    c1, c2, c3 = np.array([79, 70, 229]), np.array([124, 58, 237]), np.array([219, 39, 119])
    col = np.where(t < .5, c1 + (c2 - c1) * (t / .5), c2 + (c3 - c2) * ((t - .5) / .5))
    return Image.fromarray(col.astype("uint8"), "RGB"), ""


def story_make():
    from PIL import Image, ImageDraw, ImageFont
    sys.path.insert(0, HERE)
    import engine as E
    state = load(STORY_STATE, {"history": []})
    deal = pick_deal(state)
    if not deal:
        print("Brak okazji na relację")
        return
    W, H = 1080, 1920
    img, author = background(deal, W, H)
    img = img.convert("RGBA")
    days = ["pon", "wt", "śr", "czw", "pt", "sob", "nd"]
    a, b = date.fromisoformat(deal["a"]), date.fromisoformat(deal["b"])
    E.place(img, E.pill("OKAZJA DNIA", 46, (255, 214, 64, 255), (40, 20, 80)), 380, 1, rise=0)
    E.place(img, E.text_block([(deal["from"][:1].upper() + deal["from"][1:], "Bold", 64, E.WHITE, 10),
                               ("→ " + deal["city"], "Black", 120, E.WHITE, 0)]), 640, 1, rise=0)
    E.place(img, E.text_block([(f"{deal['p']:,}".replace(",", " ") + " zł", "Black", 220, E.YELLOW, 0)]), 930, 1, rise=0)
    E.place(img, E.text_block([("w obie strony", "Bold", 54, E.WHITE, 0)]), 1080, 1, rise=0)
    when = f"{days[a.weekday()]} {a:%d.%m} – {days[b.weekday()]} {b:%d.%m.%Y}"
    trs = "bez przesiadek" if deal["tr"] == 0 else f"przesiadki: {deal['tr']}"
    E.place(img, E.text_block([(when, "Bold", 54, E.WHITE, 8), (trs, "Bold", 46, E.WHITE, 0)]), 1220, 1, rise=0)
    if (deal["dc"] or 0) >= 10:
        E.place(img, E.pill(f"{deal['dc']}% taniej niż typowo w roku", 40, (219, 39, 119, 255), E.WHITE), 1370, 1, rise=0)
    E.place(img, E.text_block([("Link do lotu w bio  ↑", "Black", 60, E.WHITE, 10),
                               ("AleOdlot · tanie loty z Polski", "Bold", 40, E.WHITE, 0)]), 1520, 1, rise=0)
    if author:
        d = ImageDraw.Draw(img)
        d.text((40, H - 70), f"Zdjęcie: {author} / Pixabay", font=E.font("Bold", 26), fill=(255, 255, 255, 170))
    os.makedirs("out", exist_ok=True)
    img.convert("RGB").save("out/story.jpg", "JPEG", quality=92)
    state["history"].append({"d": deal["d"], "date": date.today().isoformat()})
    state["history"] = state["history"][-60:]
    save(STORY_STATE, state)
    print(f"Relacja: {deal['from']} → {deal['city']} {deal['p']} zł")


def story_publish():
    uid, url = os.environ["IG_USER_ID"], os.environ["STORY_URL"]
    for _ in range(24):   # czekamy, aż plik będzie publiczny
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    break
        except Exception:  # noqa: BLE001
            pass
        time.sleep(10)
    c = api("POST", f"{uid}/media", {"media_type": "STORIES", "image_url": url})
    for _ in range(20):
        s = api("GET", c["id"], {"fields": "status_code"})
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            sys.exit(f"Instagram odrzucił relację: {s}")
        time.sleep(6)
    print("Opublikowano relację:", api("POST", f"{uid}/media_publish", {"creation_id": c["id"]}))


if __name__ == "__main__":
    {"comments": comments, "story-make": story_make, "story-publish": story_publish}[sys.argv[1]]()
