# Automatyczne rolki AleOdlot

Ten mechanizm 5 razy dziennie robi rolkę o wybranym kierunku i ją publikuje. Ujęcia pobiera z Pixabay (albo Pexels), montuje je, dodaje własny podkład lo-fi i opis, a potem wysyła na Telegram albo publikuje na Instagramie.

## Co jest w paczce
| Plik | Co robi |
|---|---|
| `reels/make_reel.py` | wybiera kierunek, pobiera ujęcia z Pixabay/Pexels i składa rolkę |
| `reels/engine.py` | montaż: przejścia, napisy, Ken Burns, plansza końcowa |
| `reels/music.py` | własny podkład lo-fi, za każdym razem trochę inny |
| `reels/destinations.json` | 23 kierunki: napisy, wyszukiwania ujęć, hashtagi, kody lotnisk |
| `reels/publish.py` | wysyłka na Telegram albo publikacja na Instagramie |
| `reels/state.json` | historia, żeby kierunki i ujęcia się nie powtarzały |
| `.github/workflows/reels.yml` | harmonogram: 5 rolek dziennie |
| `.github/workflows/ig-token.yml` | odświeża token Instagrama co 2 tygodnie |

## Etap 1: start bez Instagrama (rolki przychodzą na Telegram)
1. **Klucz Pixabay:** załóż darmowe konto na pixabay.com i wejdź na pixabay.com/api/docs. Klucz API jest na tej stronie, w sekcji *Parameters* przy `key`. (Pexels wstrzymał wydawanie nowych kluczy; jeśli kiedyś go dostaniesz, ustaw sekret `PEXELS_API_KEY` zamiast Pixabay.)
2. Wgraj folder `reels/` i oba pliki z `.github/workflows/` do repo **Tanieloty**.
3. W repo wejdź w **Settings → Secrets and variables → Actions → New repository secret** i dodaj:
   - `PIXABAY_API_KEY`: klucz z Pixabay
   - `TELEGRAM_BOT_TOKEN`: token Twojego bota (ten sam, którego już używasz)
   - `TELEGRAM_REVIEW_CHAT_ID`: Twój prywatny czat z botem, a nie kanał. ID sprawdzisz, pisząc do @userinfobot.
4. Wejdź w **Actions → Rolki Instagram → Run workflow**. Po 2–4 minutach rolka z gotowym opisem przyjdzie na Telegram.

## Etap 2: pełna automatyzacja na Instagramie
1. Przełącz konto Instagram na profesjonalne (Twórca albo Firma).
2. Na developers.facebook.com utwórz aplikację typu Business i dodaj produkt **Instagram** (API setup with Instagram login).
3. Wygeneruj token z uprawnieniami `instagram_business_basic` i `instagram_business_content_publish`, a potem wymień go na długoterminowy.
4. Dodaj sekrety `IG_USER_ID` i `IG_TOKEN`. Dodaj też `GH_PAT`, czyli fine-grained token GitHub z dostępem *Secrets: read & write* do tego repo. Jest potrzebny do automatycznego odświeżania tokenu Instagrama.
5. Dodaj **zmienne** (zakładka Variables):
   - `PUBLISH_MODE` = `instagram`
   - `PAGES_DIR` = folder w repo, który jest publikowany przez GitHub Pages, np. `reels_pub` albo `docs/reels_pub`
   - `PAGES_URL` = adres tego folderu w internecie, np. `https://aleodlot.github.io/Tanieloty/reels_pub`

   Instagram pobiera wideo z publicznego adresu, dlatego rolka na chwilę trafia na GitHub Pages. Stare pliki są usuwane po dobie.

## Etap 3: ceny ze strony
Ustaw zmienne `USE_PRICES` = `1` oraz `PRICES_URL` = adres pliku JSON z okazjami. Plik ma zawierać listę obiektów z polami `to` (kod lotniska, np. `ZNZ`), `price` (liczba) i opcjonalnie `from_city` (np. `Warszawy`). Jeśli dla danego kierunku jest cena, w rolce pojawia się licząca się cena, a w opisie dopisek o dacie ceny.

## Zmiany
- **Godziny/częstotliwość:** linia `cron` w `reels.yml` (godziny UTC).
- **Nowy kierunek:** dopisz obiekt w `destinations.json`. Pierwsza scena to hak, a `q` to wyszukiwanie po angielsku.
- **Test konkretnego kierunku:** Run workflow → pole `dest` (np. `lizbona`), tryb `telegram`.
