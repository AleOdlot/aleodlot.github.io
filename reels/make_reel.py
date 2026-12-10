"""Tworzy jedną rolkę: wybiera kierunek, pobiera ujęcia z Pexels, montuje, dodaje muzykę i opis.

Użycie:
  python reels/make_reel.py                     # losowy kierunek; ujęcia z Pixabay (PIXABAY_API_KEY) albo Pexels (PEXELS_API_KEY)
  python reels/make_reel.py --dest zanzibar     # konkretny kierunek
  python reels/make_reel.py --local KATALOG     # test na własnych plikach (bez internetu)
Wynik: out/reel.mp4, out/caption.txt, out/meta.json
"""
import argparse, json, os, random, sys, tempfile, time, urllib.error, urllib.parse, urllib.request
from datetime import datetime, timezone

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))
import engine as E
from music import make_lofi

HERE = os.path.dirname(os.path.abspath(__file__))
STATE = os.path.join(HERE, "state.json")
UA = {"User-Agent": "AleOdlot-reels/1.0"}


# ---------------- stan (żeby się nie powtarzać) ----------------
def load_state():
    try:
        with open(STATE) as f:
            return json.load(f)
    except FileNotFoundError:
        return {"history": [], "used_media": []}


def save_state(st):
    st["history"] = st["history"][-200:]
    st["used_media"] = st["used_media"][-1500:]
    with open(STATE, "w") as f:
        json.dump(st, f, ensure_ascii=False, indent=1)


def pick_destination(dests, st, forced=None):
    if forced:
        return next(d for d in dests if d["id"] == forced)
    recent = [h["dest"] for h in st["history"][-max(1, len(dests) // 2):]]
    pool = [d for d in dests if d["id"] not in recent] or dests
    return random.choice(pool)


# ---------------- Pexels ----------------
def http_json(url, headers):
    req = urllib.request.Request(url, headers={**UA, **headers})
    with urllib.request.urlopen(req, timeout=30) as r:
        return json.load(r)


def download(url, path):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=120) as r, open(path, "wb") as f:
        while chunk := r.read(1 << 20):
            f.write(chunk)
    return path


class Pexels:
    def __init__(self, key, used):
        self.h = {"Authorization": key}
        self.used = set(used)

    def _video_search(self, q):
        params = urllib.parse.urlencode({"query": q, "orientation": "portrait", "size": "medium", "per_page": 30})
        for base in ("https://api.pexels.com/videos/search", "https://api.pexels.com/v1/videos/search"):
            try:
                return http_json(f"{base}?{params}", self.h).get("videos", [])
            except urllib.error.HTTPError as e:
                if e.code != 404:
                    raise
        return []

    def video(self, q, min_dur=4):
        cands = []
        for v in self._video_search(q):
            if f"v{v['id']}" in self.used or v.get("duration", 0) < min_dur:
                continue
            files = [f for f in v["video_files"] if f.get("file_type") == "video/mp4" and f.get("height")
                     and f["height"] >= 1280 and f["height"] > f["width"]]
            if files:
                best = min(files, key=lambda f: abs(f["height"] - 1920))
                cands.append((v, best))
        if not cands:
            return None
        v, f = random.choice(cands[:10])
        return {"id": f"v{v['id']}", "url": f["link"], "kind": "video", "author": v["user"]["name"], "page": v["url"]}

    def photo(self, q):
        params = urllib.parse.urlencode({"query": q, "orientation": "portrait", "per_page": 30})
        photos = http_json(f"https://api.pexels.com/v1/search?{params}", self.h).get("photos", [])
        photos = [p for p in photos if f"p{p['id']}" not in self.used and p["height"] >= 1600]
        if not photos:
            return None
        p = random.choice(photos[:12])
        url = p["src"]["original"] + "?auto=compress&cs=tinysrgb&h=2600"
        return {"id": f"p{p['id']}", "url": url, "kind": "photo", "author": p["photographer"], "page": p["url"]}

    def get(self, queries, prefer):
        order = ["video", "photo"] if prefer == "video" else ["photo", "video"]
        for q in queries:
            for kind in order:
                m = self.video(q) if kind == "video" else self.photo(q)
                if m:
                    self.used.add(m["id"])
                    return m
        return None


class Pixabay:
    """Darmowe API Pixabay. Wyniki zapytań trzymamy 24 h (wymóg Pixabay).
    Ujęcie bierzemy tylko wtedy, gdy jego tagi zawierają WSZYSTKIE słowa z zapytania
    (np. "crete beach" -> tagi muszą mieć i "crete", i "beach"). Dzięki temu nie trafi się
    jezioro z Ekwadoru jako "Laguna Balos"."""
    STOP = {"the", "a", "of", "in", "on", "and", "with"}

    def __init__(self, key, used, cache):
        self.key, self.used, self.cache = key, set(used), cache

    def _query(self, kind, q):
        ck = f"{kind}:{q}"
        hit = self.cache.get(ck)
        if hit and time.time() - hit["t"] < 86400 and all("tags" in m for m in hit["r"]):
            return hit["r"]
        base = "https://pixabay.com/api/videos/" if kind == "video" else "https://pixabay.com/api/"
        p = {"key": self.key, "q": q[:100], "per_page": 80, "safesearch": "true"}
        if kind == "photo":
            p.update({"image_type": "photo", "orientation": "vertical", "min_height": 1200})
        else:
            p.update({"video_type": "film", "min_height": 1080})
        hits = http_json(base + "?" + urllib.parse.urlencode(p), {}).get("hits", [])
        r = []
        for h in hits:
            tags = h.get("tags", "").lower()
            if kind == "video":
                files = [v for v in h.get("videos", {}).values() if v.get("url") and v.get("height")]
                good = [v for v in files if v["height"] >= 1280 and (v["height"] > v["width"] or v["width"] >= 3800)]
                if good and h.get("duration", 0) >= 4:
                    v = min(good, key=lambda v: v["width"] * v["height"])
                    r.append({"id": f"xv{h['id']}", "url": v["url"], "kind": "video", "tags": tags,
                              "author": h.get("user", ""), "page": h.get("pageURL", "")})
            else:
                r.append({"id": f"xp{h['id']}", "url": h["largeImageURL"], "kind": "photo", "tags": tags,
                          "author": h.get("user", ""), "page": h.get("pageURL", "")})
        self.cache[ck] = {"t": time.time(), "r": r}
        return r

    @classmethod
    def matches(cls, q, tags):
        toks = [t for t in tags.replace(",", " ").split() if t]
        words = [w for w in q.lower().split() if w not in cls.STOP]
        return all(any(t.startswith(w[:5]) or w.startswith(t[:5]) and len(t) >= 4 for t in toks) for w in words)

    def get(self, queries, prefer):
        for q in queries:
            for kind in ("video", "photo"):        # wideo ostrzejsze; zdjęcie, gdy brak pasującego wideo
                cands = [m for m in self._query(kind, q) if m["id"] not in self.used and self.matches(q, m["tags"])]
                if cands:
                    m = dict(random.choice(cands[:5]))   # z 5 najpopularniejszych pasujących
                    self.used.add(m["id"])
                    print(f"  ✓ {q!r} -> {m['kind']} [{m['tags']}]")
                    return m
            print(f"  ✗ brak pasującego ujęcia dla {q!r}")
        return None


# ---------------- ceny (etap 2) ----------------
def get_price(dest):
    """Czyta PRICES_URL (JSON). Obsługuje listę obiektów z polami np.
    {"to"/"destination"/"iata": "ZNZ", "price": 2199, "from_city"/"origin_name": "Warszawa"}.
    Zwraca (cena, miasto_wylotu) albo None."""
    url = os.environ.get("PRICES_URL")
    if not url or os.environ.get("USE_PRICES", "0") != "1":
        return None
    try:
        data = http_json(url, {})
    except Exception as e:
        print("Nie udało się pobrać cen:", e)
        return None
    items = data if isinstance(data, list) else data.get("deals") or data.get("items") or []
    best = None
    for it in items:
        to = str(it.get("to") or it.get("destination") or it.get("iata") or "").upper()
        if to not in dest.get("iata", []):
            continue
        try:
            price = int(float(it.get("price") or it.get("value")))
        except (TypeError, ValueError):
            continue
        if best is None or price < best[0]:
            best = (price, it.get("from_city") or it.get("origin_name") or it.get("from_name") or "")
    return best


# ---------------- budowa rolki ----------------
def choose_scenes(dest, rnd, shuffle=True):
    rest = dest["scenes"][1:]
    if shuffle:
        rest = rest[:]
        rnd.shuffle(rest)
    return [dest["scenes"][0]] + rest[:4]              # hak + 4 sceny


def build(dest, scenes_cfg, media, workdir, price=None, seed=0):
    """scenes_cfg[i] i media[i] odpowiadają sobie (media[i] może być None = scena pominięta)."""
    rnd = random.Random(seed)
    hook = rnd.choice(dest["hooks"])
    pairs = [(c, m) for c, m in zip(scenes_cfg, media) if m]
    if pairs[0][0] is not scenes_cfg[0]:
        pairs[0] = (scenes_cfg[0], pairs[0][1])
    scenes_cfg = [c for c, _ in pairs]
    media = [m for _, m in pairs]

    def src(m, dur, i):
        if m["kind"] == "video":
            return E.VideoSrc(m["path"], dur + E.XF + 0.2, workdir)
        z = [(1.0, 1.12, .4, .55), (1.12, 1.0, .5, .45), (1.04, 1.14, .6, .5)][i % 3]
        return E.PhotoSrc(m["path"], dur + E.XF, *z)

    scenes = []
    # 1) hak
    d0 = 3.3
    t1 = E.text_block([(hook[0], "Black", 112, E.WHITE, 10), (hook[1], "Black", 112, E.YELLOW, 0)])
    t2 = E.text_block([(hook[2], "Bold", 58, E.WHITE, 0)])
    tag = E.pill(dest["tag"], 34, (255, 255, 255, 235), (20, 30, 60), padx=28, h=66)
    scenes.append(E.Scene(src(media[0], d0, 0), d0, texts=[(t1, 560, .15), (t2, 800, .9)], tag=tag))
    # 2) sceny
    for i, sc in enumerate(scenes_cfg[1:], start=1):
        dur = 2.4
        lines = [(sc["big"], "Black", 108, E.WHITE, 6)]
        if sc.get("small"):
            lines.append((sc["small"], "Bold", 58, E.YELLOW, 0))
        scenes.append(E.Scene(src(media[i], dur, i), dur, texts=[(E.text_block(lines), 480, .1)]))
    # 3) cena (opcjonalnie)
    last = media[0]
    if price:
        p, city = price
        l1 = E.text_block([(f"Loty {('z ' + city) if city else ''}".strip(), "Bold", 62, E.WHITE, 0)])
        l3 = E.text_block([("aktualna okazja · cena z " + datetime.now().strftime("%d.%m"), "Bold", 44, E.WHITE, 0)])
        scenes.append(E.Scene(src(last, 2.8, 5), 2.8, kind="price", data={"price": p, "l1": l1, "l3": l3}))
    # 4) plansza końcowa
    end = {
        "title": E.text_block([("Znajdź swój lot", "Black", 100, E.WHITE, 6), (dest["cta"], "Black", 118, E.YELLOW, 0)]),
        "pill": E.pill("AleOdlot", 64, (255, 122, 48, 255), E.WHITE),
        "sub": E.text_block([("link w bio  ↑", "Bold", 58, E.WHITE, 0)]),
    }
    scenes.append(E.Scene(src(last if not price else media[0], 3.6, 7), 3.6, kind="end", data=end))
    return scenes


def caption(dest, media, price, rnd, source_name="Pexels"):
    intro = rnd.choice(dest.get("captions") or [dest["name"] + " 🌍"])
    lines = [intro, ""]
    if price:
        p, city = price
        lines.append(f"✈️ Loty {('z ' + city + ' ') if city else ''}od {p} zł (cena z {datetime.now().strftime('%d.%m')}, może się zmienić)")
    lines.append(rnd.choice([
        "Tanie loty znajdziesz na AleOdlot ✈️ link w bio!",
        "Okazje lotnicze codziennie na AleOdlot ✈️ link w bio",
        "Szukasz taniego lotu? Sprawdź AleOdlot ✈️ link w bio",
    ]))
    lines.append("💬 Napisz LOT w komentarzu, a wyślę Ci link do tanich lotów!")
    lines.append(f"📍 {dest.get('q', dest['name'])}")
    lines.append("")
    authors = sorted({m["author"] for m in media if m.get("author")})
    if authors:
        lines.append(f"📷 {source_name}: " + ", ".join(authors))
    tags = dest.get("hashtags", []) + ["#tanieloty", "#tanielatanie", "#podróże", "#aleodlot"]
    lines.append(" ".join(dict.fromkeys(tags)))
    return "\n".join(lines)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--dest")
    ap.add_argument("--local", help="katalog z plikami (wideo/zdjęcia) do testu bez Pexels")
    ap.add_argument("--out", default="out")
    ap.add_argument("--no-state", action="store_true")
    a = ap.parse_args()

    with open(os.path.join(HERE, "destinations.json"), encoding="utf-8") as f:
        dests = json.load(f)
    st = load_state()
    dest = pick_destination(dests, st, a.dest)
    seed = int(time.time()) % 100000
    rnd = random.Random(seed)
    os.makedirs(a.out, exist_ok=True)
    work = tempfile.mkdtemp()
    print("Kierunek:", dest["name"])

    media = []
    source_name = "Pexels"
    if a.local:
        cfg = choose_scenes(dest, rnd, shuffle=False)
        files = sorted(os.listdir(a.local))
        for fn in files[:len(cfg)]:
            kind = "video" if fn.lower().endswith((".mp4", ".mov")) else "photo"
            media.append({"id": fn, "kind": kind, "path": os.path.join(a.local, fn), "author": ""})
    else:
        st.setdefault("cache", {})
        st["cache"] = {k: v for k, v in st["cache"].items() if time.time() - v["t"] < 86400}
        if os.environ.get("PIXABAY_API_KEY"):
            px = Pixabay(os.environ["PIXABAY_API_KEY"], st["used_media"], st["cache"])
            source_name = "Pixabay"
        else:
            px = Pexels(os.environ["PEXELS_API_KEY"], st["used_media"])
            source_name = "Pexels"
        tried = set()
        for attempt in range(4):                      # jeśli kierunek ma za mało dobrych ujęć -> inny kierunek
            if attempt:
                tried.add(dest["id"])
                dest = random.choice([d for d in dests if d["id"] not in tried])
                print("Zmieniam kierunek na:", dest["name"])
            cfg = choose_scenes(dest, rnd)
            # więcej kandydatów niż potrzeba: weź pierwsze 5 scen, które mają pasujące ujęcie
            pool = [dest["scenes"][0]] + [c for c in dest["scenes"][1:] if c in cfg[1:]] + \
                   [c for c in dest["scenes"][1:] if c not in cfg]
            cfg, media = [], []
            for i, sc in enumerate(pool):
                if len(cfg) >= 5:
                    break
                m = px.get([sc["q"]] + sc.get("alt", []), "video")
                if not m and i == 0:
                    m = px.get(dest.get("fallback", []) + [sc["q"].split()[0]], "video")
                if not m:
                    if i == 0:
                        break                             # bez dobrego haka nie ma rolki
                    continue
                ext = ".mp4" if m["kind"] == "video" else ".jpg"
                m["path"] = download(m["url"], os.path.join(work, f"m{len(media)}{ext}"))
                cfg.append(sc); media.append(m)
            if len(media) >= 4:
                break
        else:
            sys.exit("Za mało pasujących ujęć – przerywam (spróbuje przy następnym uruchomieniu)")
    price = get_price(dest)
    scenes = build(dest, cfg, media, work, price, seed)
    media = [m for m in media if m]
    dur = sum(s.dur for s in scenes)
    wav = make_lofi(os.path.join(work, "music.wav"), dur, seed)
    out = os.path.join(a.out, "reel.mp4")
    E.render(scenes, out, wav)
    cap = caption(dest, media, price, rnd, source_name)
    with open(os.path.join(a.out, "caption.txt"), "w", encoding="utf-8") as f:
        f.write(cap)
    meta = {"dest": dest["id"], "time": datetime.now(timezone.utc).isoformat(), "price": price,
            "media": [m["id"] for m in media], "seed": seed}
    with open(os.path.join(a.out, "meta.json"), "w") as f:
        json.dump(meta, f, ensure_ascii=False)
    if not a.no_state and not a.local:
        st["history"].append({"dest": dest["id"], "time": meta["time"]})
        st["used_media"] += meta["media"]
        save_state(st)
    print(cap)


if __name__ == "__main__":
    main()
