# Tanie Loty Bot – instrukcja uruchomienia

Bot raz dziennie sprawdza ceny lotów z Warszawy i Krakowa do ok. 25 kierunków
na 6 miesięcy do przodu. Gdy cena spadnie o 30% poniżej zwykłej (mediany)
albo poniżej Twojego progu, wrzuca alert z linkiem partnerskim na kanał Telegram.

Pierwsze alerty „za spadek” pojawią się po ok. 7 dniach zbierania historii.
Wcześniej działają tylko ręczne progi z pliku `routes.json`.

---

## Część 1 – test na laptopie (ok. 20 min)

### 1. Zainstaluj Pythona
- Wejdź na python.org → Downloads → pobierz najnowszy Python dla Windows.
- W instalatorze **zaznacz „Add python.exe to PATH”** (na dole okna) → Install Now.

### 2. Rozpakuj projekt
- Rozpakuj `tanie-loty-bot.zip` np. na Pulpit.

### 3. Dodaj bota jako administratora kanału
- Telegram → Twój kanał → Administratorzy → Dodaj administratora → wyszukaj
  nazwę bota (np. `tanieloty_alerty_bot`) → zostaw uprawnienie „Publikowanie wiadomości”.

### 4. Utwórz plik `.env`
- Otwórz `.env.example` w Notatniku i uzupełnij:
  - `TP_TOKEN` – token API z Travelpayouts,
  - `TG_BOT_TOKEN` – token od @BotFather,
  - `TG_CHAT_ID` – adres kanału z małpą, np. `@tanieloty_alerty`.
- Kliknij **Plik → Zapisz jako**, wybierz „Typ: Wszystkie pliki” i nazwij plik `.env`
  (z kropką na początku, bez .txt). Zapisz w tym samym folderze.

### 5. Odpal test
- Otwórz folder projektu, kliknij w pasek adresu Eksploratora, wpisz `cmd` i Enter.
- Wpisz:
  ```
  python bot.py --test
  ```
- Powinieneś zobaczyć przykładową cenę, a na kanale wiadomość „✅ Bot działa!”.
- Jeśli cena to „brak danych” – w `.env` zmień `TP_MARKET=pl` na `TP_MARKET=` i spróbuj ponownie.

### 6. Pierwsze pełne uruchomienie
```
python bot.py --dry
```
Sprawdza wszystkie trasy (kilka minut) i pokazuje alerty tylko w konsoli.
Gdy wygląda dobrze – `python bot.py` wyśle je naprawdę.

---

## Część 2 – automatycznie codziennie (GitHub, za darmo)

1. Załóż konto na github.com → **New repository** → nazwa np. `tanie-loty-bot`
   → zaznacz **Private** → Create.
2. Kliknij **uploading an existing file** i przeciągnij **zawartość folderu**
   (w tym folder `.github`). **Nie wrzucaj pliku `.env`!** → Commit changes.
3. Wejdź w **Settings → Secrets and variables → Actions → New repository secret**
   i dodaj 5 sekretów (nazwa = wartość z Twojego `.env`):
   - `TP_TOKEN`
   - `TP_MARKER`
   - `TP_PROJECT_ID`
   - `TG_BOT_TOKEN`
   - `TG_CHAT_ID`
4. Zakładka **Actions** → włącz workflows → „Tanie loty – codzienne sprawdzanie”
   → **Run workflow**. Po ~5 minutach powinno być zielone ✅.

Od teraz bot odpala się sam codziennie rano i zapisuje historię cen w `history.json`.

---

## Jak zmieniać ustawienia

- **Trasy i progi:** plik `routes.json`
  - `origins` – lotniska wylotu (kody IATA, np. `GDN`, `WRO`, `KTW`),
  - `destinations` – kierunki,
  - `thresholds` – „alarm, gdy taniej niż X zł”, np. `"WAW-BKK": 1800`,
  - `one_way` – `true` dla lotów w jedną stronę.
- **Czułość alertów:** w `.env` / sekretach: `DROP=0.30` (30%), `MIN_HISTORY_DAYS=7`.

Na GitHubie edytujesz plik ołówkiem ✏️ bezpośrednio na stronie.

## Gdy coś nie działa
- „zły TP_TOKEN” – skopiuj token jeszcze raz z Travelpayouts → Aviasales → Tools → API.
- „chat not found” – bot nie jest administratorem kanału albo zły `TG_CHAT_ID`.
- Linki bez skróconej formy – sprawdź `TP_PROJECT_ID` w liście projektów Travelpayouts
  (link i tak zawiera Twój marker, więc prowizja się liczy).
- Każdy inny błąd: skopiuj go i wklej Claude..
