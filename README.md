# Fallout GM — Discord RPG Bot

Bot na Discorda prowadzący tekstowe sesje RPG w klimacie klasycznego Fallouta (1 i 2). Łączy deterministyczny silnik mechaniczny w Pythonie (SPECIAL, umiejętności, testy `3k6`, PA, inicjatywa, statusy, ekwipunek, ekonomia) z dwuetapową warstwą AI (planowanie rzutów i zmian stanu + narracja) opartą na Google Gemini.

## Najważniejsze funkcje

* **Dwuetapowy Mistrz Gry (`gm.py`):**
  * **Planer (`PLAN_MODEL`):** analizuje deklaracje graczy, dobiera testy umiejętności, ataki, zagrożenia, handel, łupy, zmiany stanów i rozdzielanie grup, zwracając ustrukturyzowany JSON.
  * **Narrator (`NARRATE_MODEL`):** opisuje scenę wyłącznie na podstawie twardych wyników z silnika (`resolve_rolls`), prowadzi kronikę, stan sceny i prywatne wiadomości (`sekrety`).
  * **Automatyczny fallback:** obsługa zapasowego modelu oraz klucza API.
* **System rozgrywki (`game.py`, `creator.py`, `turns.py`):**
  * Kreator postaci z archetypami, punktami SPECIAL (suma 40), 3 umiejętnościami wiodącymi (`+20%`) i zbalansowanym ekwipunkiem startowym (budżet do 330 kapsli) oraz opcją propozycji z opisu.
  * Tryby gry: `eksploracja`, `napiecie` (stand-off z kolejką wg Inicjatywy, bez PA) i `akcja` (walka z PA i przenoszeniem niewykorzystanych PA na inicjatywę).
  * Rozbudowany system przedmiotów (`items.json` + dynamicznie tworzone przedmioty w trakcie gry), perków z wymaganiami SPECIAL/umiejętności, statusów (`krwawienie`, `ogluszenie`, `oslepienie`, `zatrucie`, `napromieniowanie`) i XP.
  * Mechanika tur z pomijaniem nocy (`Europe/Warsaw`, 23:00–07:00), oznaczaniem nieobecności (`/nieobecny`, `/wracam`) i głosowaniem drużyny za spóźnionych.
* **Rozdzielone grupy (Wariant B — hybryda):**
  * Automatyczne dzielenie i łączenie grup z narracji (tylko przy wyraźnym przejściu do innej lokacji) oraz ręczne komendy `/grupa` i `/polacz`.
  * Gdy drużyna jest rozdzielona, MG dostaje tagi `[GRUPA:...]` i izoluje testy, modyfikatory oraz obrażenia między grupami.
* **Sekrety i akcje skryte:**
  * Tajne backstory (`/sekret`) widoczne wyłącznie dla właściciela i MG — wplatane w fabułę z hamulcem przeciw spamowi (domyślnie puste, maks. 1 postać na scenę).
  * Akcje oznaczone jako `skrycie` są ukryte przed resztą drużyny, a przy sukcesie wynik trafia na DM.
* **Bezpiecznik ekonomii:**
  * Własne ceny proponowane przez planer są ograniczane do **±30%** względem ceny bazowej z `items.json`.

## Struktura projektu

* `bot.py` — logika Discorda, komendy slash, widoki przycisków, modale, obsługa tur i pętla deadline'ów.
* `game.py` — silnik mechaniki, rzuty, walka, handel, stany, perki, ładowanie i zapis `state.json`.
* `gm.py` — komunikacja z API Gemini, budowanie kompaktowego kontekstu, `PLAN_PROMPT` i `NARRATE_PROMPT`.
* `creator.py` — interaktywny kreator postaci oraz potwierdzenie uśmiercenia postaci.
* `turns.py` — liczenie aktywnego czasu tury (bez godzin nocnych), obecności i wyników głosowań.
* `lore.py` — wyszukiwanie fragmentów w `data/biblia.txt` (jeśli plik istnieje).
* `items.json` — baza broni, pancerzy, medykamentów, amunicji, narzędzi i unikatów.
* `prompt.md` — systemowe zasady prowadzenia sesji dla Mistrza Gry.
* `docker-compose.yml` / `Dockerfile` — uruchamianie bota w kontenerze Python 3.12 z montowaniem wolumenu `./data:/app/data`.

## Komendy

### Dla graczy
* `/postac` — utwórz postać albo zobacz kartę i opis wybranej postaci.
* `/akcja` — zadeklaruj działanie (opcjonalnie: tryb skryty i wymuszenie konkretnej umiejętności).
* `/status` — stan drużyny, wyposażenie, tryb gry i aktywne efekty.
* `/karta`, `/ekwipunek` — podgląd karty postaci i przedmiotów.
* `/wyposaz` — zmiana broni lub pancerza z ekwipunku.
* `/stimpak`, `/uzyj` — użycie środka medycznego na sobie lub towarzyszu.
* `/sklep`, `/kup`, `/sprzedaj` — handel poza walką.
* `/daj` — przekazanie przedmiotu lub kapsli innemu graczowi.
* `/rozwin`, `/perk` — rozwój umiejętności i wybór perka (co 3 poziomy).
* `/grupa`, `/polacz` — podgląd/przejście do grupy lub połączenie wszystkich w grupie `glowna`.
* `/sekret` — dodanie lub podgląd tajnego backstory (widoczne tylko dla Ciebie i MG).
* `/opis` — dodanie lub podgląd publicznego opisu postaci.
* `/kronika` — podgląd zapisanych faktów z kampanii.
* `/nieobecny`, `/wracam` — przełączenie obecności w turach.
* `/usmierc` — trwałe usunięcie własnej postaci.
* `/pomoc` — lista dostępnych komend.

### Dla admina
* `/panel` — pełny podgląd stanu gry (ukryta odpowiedź).
* `/start`, `/reset` — rozpoczęcie lub pełny reset kampanii.
* `/tryb` — ręczne przełączenie `eksploracja` / `napiecie` / `akcja`.
* `/tura` — natychmiastowe rozstrzygnięcie bieżącej tury.
* `/cofnij` — cofnięcie ostatniej tury (`state.json.prev`).
* `/zagrozenie` — wymuszenie poziomu zagrożenia na najbliższą turę.
* `/usun_wroga`, `/koniec_walki` — ręczne zarządzanie przeciwnikami i zakończeniem walki.
* `/przyznaj`, `/zabierz`, `/xp`, `/handlarz` — administracyjne zarządzanie ekwipunkiem, XP i handlarzami.
* `/zapamietaj`, `/zapomnij`, `/wyczysc_kronike` — edycja kroniki.
* `/narrator`, `/podsumuj` — wstrzyknięcie wydarzenia narracyjnego lub podsumowanie dotychczasowej gry.

## Uruchomienie (Docker)

1. Sklonuj repozytorium i skopiuj plik szablonu zmiennych środowiskowych:
   ```bash
   cp .env.example .env
   ```
2. Uzupełnij w `.env` token Discorda (`DISCORD_TOKEN`), `GUILD_ID`, klucz API Gemini (`GEMINI_API_KEY`) oraz nazwy modeli (`GEMINI_MODEL`, `GEMINI_PLAN_MODEL`, `GEMINI_FALLBACK_MODEL`).
3. Zbuduj i uruchom kontener:
   ```bash
   docker compose up -d --build
   ```

## Codzienna aktualizacja na VPS

```bash
git pull && docker compose up -d --build
```

## Bezpieczeństwo i dane

Pliki `.env`, `data/` (w tym `data/state.json`) oraz `backups/` są wykluczone przez `.gitignore` i **nie powinny** trafiać do repozytorium. Zapis aktywnej kampanii warto okresowo archiwizować osobno.
