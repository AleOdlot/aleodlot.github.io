"""Publikuje out/reel.mp4.

Tryby (zmienna PUBLISH_MODE):
  telegram  – wysyła gotową rolkę + opis na Twój czat w Telegramie (do ręcznego wrzucenia; zero konfiguracji Meta)
  instagram – publikuje na Instagramie przez oficjalne API (Instagram API with Instagram Login)

Instagram pobiera wideo z publicznego adresu: workflow najpierw wrzuca plik na GitHub Pages,
a tutaj podajemy ten adres w VIDEO_URL.
"""
import json, os, sys, time, urllib.parse, urllib.request, uuid

OUT = sys.argv[1] if len(sys.argv) > 1 else "out"
# Nowe aplikacje Meta używają "Instagram API with Unified Login": token systemowy (nie wygasa),
# zapytania idą przez graph.facebook.com. Dla starszego wariantu ustaw IG_API_HOST=graph.instagram.com
GRAPH = f"https://{os.environ.get('IG_API_HOST', 'graph.facebook.com')}/v25.0"


def post(url, data):
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
        return json.load(r)


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def wait_public(url, minutes=8):
    """Czeka, aż GitHub Pages zacznie serwować plik."""
    for _ in range(minutes * 4):
        try:
            req = urllib.request.Request(url, method="HEAD")
            with urllib.request.urlopen(req, timeout=20) as r:
                if r.status == 200:
                    return True
        except Exception:
            pass
        time.sleep(15)
    return False


def instagram(caption):
    uid, token, video_url = os.environ["IG_USER_ID"], os.environ["IG_TOKEN"], os.environ["VIDEO_URL"]
    if not wait_public(video_url):
        sys.exit(f"Plik nie jest dostępny publicznie: {video_url}")
    c = post(f"{GRAPH}/{uid}/media", {"media_type": "REELS", "video_url": video_url, "caption": caption,
                                       "share_to_feed": "true", "access_token": token})
    cid = c["id"]
    print("Kontener:", cid)
    for _ in range(20):                       # do ~10 minut
        time.sleep(30)
        s = get(f"{GRAPH}/{cid}?fields=status_code,status&access_token={token}")
        print("Status:", s.get("status_code"))
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            sys.exit(f"Instagram odrzucił wideo: {s}")
    else:
        sys.exit("Przetwarzanie trwało za długo")
    r = post(f"{GRAPH}/{uid}/media_publish", {"creation_id": cid, "access_token": token})
    print("Opublikowano rolkę:", r)


def telegram(caption, path):
    token, chat = os.environ["TELEGRAM_BOT_TOKEN"], os.environ["TELEGRAM_REVIEW_CHAT_ID"]
    boundary = uuid.uuid4().hex
    with open(path, "rb") as f:
        video = f.read()
    parts = []
    for k, v in {"chat_id": chat, "caption": caption[:1024], "supports_streaming": "true"}.items():
        parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="{k}"\r\n\r\n{v}\r\n'.encode())
    parts.append(f'--{boundary}\r\nContent-Disposition: form-data; name="video"; filename="reel.mp4"\r\n'
                 f'Content-Type: video/mp4\r\n\r\n'.encode() + video + b"\r\n")
    parts.append(f"--{boundary}--\r\n".encode())
    req = urllib.request.Request(f"https://api.telegram.org/bot{token}/sendVideo", data=b"".join(parts),
                                 headers={"Content-Type": f"multipart/form-data; boundary={boundary}"})
    with urllib.request.urlopen(req, timeout=300) as r:
        print("Wysłano na Telegram:", json.load(r).get("ok"))
    if len(caption) > 1024:   # pełny opis osobno, żeby łatwo skopiować
        post(f"https://api.telegram.org/bot{token}/sendMessage", {"chat_id": chat, "text": caption})


def refresh_token():
    """Przedłuża długoterminowy token (ważny ~60 dni). Wypisuje nowy token – workflow zapisuje go jako sekret."""
    token = os.environ["IG_TOKEN"]
    r = get(f"https://graph.instagram.com/refresh_access_token?grant_type=ig_refresh_token&access_token={token}")
    print(r["access_token"])


if __name__ == "__main__":
    mode = os.environ.get("PUBLISH_MODE", "telegram")
    if mode == "refresh":
        refresh_token(); sys.exit()
    with open(os.path.join(OUT, "caption.txt"), encoding="utf-8") as f:
        cap = f.read()
    if mode == "instagram":
        instagram(cap)
    elif mode == "telegram":
        telegram(cap, os.path.join(OUT, "reel.mp4"))
    else:
        print("PUBLISH_MODE=none – nic nie publikuję")
