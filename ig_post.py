#!/usr/bin/env python3
"""
Publikuje na Instagramie posty z okazjami przygotowane przez bot.py (plik ig_queue.json).

Uruchamiany w workflow PO kroku "Opublikuj stronę": grafiki leżą wtedy pod adresem
https://aleodlot.github.io/ig/..., skąd Instagram je pobiera.

Potrzebne sekrety: IG_TOKEN (token systemowy z Unified Login), IG_USER_ID.
Bez nich skrypt nic nie robi (nie psuje reszty workflow).
"""
import json
import os
import sys
import time
import urllib.parse
import urllib.request
from pathlib import Path

BASE = Path(__file__).resolve().parent
QUEUE = BASE / "ig_queue.json"
GRAPH = f"https://{os.environ.get('IG_API_HOST', 'graph.facebook.com')}/v25.0"
SITE = os.environ.get("SITE_URL", "https://aleodlot.github.io/").rstrip("/") + "/"


def post(url, data):
    body = urllib.parse.urlencode(data).encode()
    with urllib.request.urlopen(urllib.request.Request(url, data=body), timeout=60) as r:
        return json.load(r)


def get(url):
    with urllib.request.urlopen(url, timeout=60) as r:
        return json.load(r)


def wait_public(url, minutes=6):
    for _ in range(minutes * 4):
        try:
            with urllib.request.urlopen(urllib.request.Request(url, method="HEAD"), timeout=20) as r:
                if r.status == 200:
                    return True
        except Exception:  # noqa: BLE001
            pass
        time.sleep(15)
    return False


def publish_image(uid, token, image_url, caption):
    c = post(f"{GRAPH}/{uid}/media", {"image_url": image_url, "caption": caption, "access_token": token})
    cid = c["id"]
    for _ in range(12):
        s = get(f"{GRAPH}/{cid}?fields=status_code&access_token={token}")
        if s.get("status_code") == "FINISHED":
            break
        if s.get("status_code") in ("ERROR", "EXPIRED"):
            raise RuntimeError(f"Instagram odrzucił obrazek: {s}")
        time.sleep(5)
    return post(f"{GRAPH}/{uid}/media_publish", {"creation_id": cid, "access_token": token})


def main():
    uid, token = os.environ.get("IG_USER_ID"), os.environ.get("IG_TOKEN")
    if not (uid and token):
        print("[instagram] brak IG_USER_ID / IG_TOKEN - pomijam")
        return
    if not QUEUE.exists():
        print("[instagram] brak kolejki - nic do publikacji")
        return
    queue = json.loads(QUEUE.read_text(encoding="utf-8"))
    if not queue:
        print("[instagram] kolejka pusta - brak nowych okazji")
        return
    failed = 0
    for item in queue:
        url = SITE + item["img"]
        if not wait_public(url):
            print(f"[instagram] obrazek niedostępny: {url}")
            failed += 1
            continue
        try:
            r = publish_image(uid, token, url, item["caption"])
            print(f"[instagram] opublikowano post: {r}")
            time.sleep(10)
        except Exception as e:  # noqa: BLE001
            print(f"[instagram] błąd publikacji: {e}")
            failed += 1
    QUEUE.write_text("[]", encoding="utf-8")
    if failed:
        sys.exit(1)


if __name__ == "__main__":
    main()
