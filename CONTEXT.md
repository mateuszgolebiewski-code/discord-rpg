# fallout-bot — kontekst projektu

## Środowisko i deploy
- Ścieżka na VPS: `/home/ubuntu/fallout-bot`
- Stack: Python 3.12-slim + Discord bot (`bot.py`) + Gemini API (`gm.py`)
- Docker: `docker-compose.yml` buduje obraz z `Dockerfile` (`COPY . .`), wolumen tylko `./data:/app/data`
- Kontener: `fallout-bot-bot-1` (`restart: unless-stopped`)
- Deploy po zmianach w kodzie: `docker compose up -d --build`
- Ważne: zwykłe `docker compose restart` NIE wczyta zmian w plikach `.py` / `prompt.md`, bo są wbudowane w obraz.

## Główne pliki
- `bot.py` — komendy Discord (`/karta`, `/status`, `/sklep`, `/kup`, `/sprzedaj`, `/reputacja`, `/rep`, `/zadania`, `/zadanie`, `/handlarz`, itp.), obsługa tur, DM-ów i embedów
- `game.py` — mechanika gry, ekwipunek, handel (`trade`), karma (`karma_label`, `update_karma`), reputacja (`rep_label`, `update_reputation`), zadania, stany, `resolve_rolls`
- `gm.py` — budowanie kontekstu MG (`context()`), `PLAN_PROMPT`, `NARRATE_PROMPT`, `plan()`, `narrate()`, `summarize()`
- `prompt.md` — główne zasady prowadzenia narracji przez MG (świat klasycznego Fallouta 1 i 2)
- `creator.py`, `turns.py`, `lore.py`, `bug_fixer.py` — kreator postaci, zarządzanie turami, wyszukiwanie lore, auto-zgłaszanie/naprawa bugów
- `items.json` — baza przedmiotów i cen bazowych
- `./data/` — trwałe dane sesji (montowane jako wolumen)

## Ostatnie wdrożone funkcje (z `git log`)
- `fd45161` — prywatna karma postaci (`/karta` + DM przy zmianie)
- `07082e7` — rozdzielenie narracji tury od mechaniki (szary embed)
- `7399d24` — system reputacji frakcji (`/reputacja`, `/rep`) z integracją w MG
- `4092636` / `deb58d6` — publiczny dziennik zadań (`/zadania`, `/zadanie`) z filtrowaniem sekretów
- `6825121` — auto-raportowanie wyjątków `resolve()` z tracebackiem na `#bugi`
- `d288a6a` — kolorowe embedy dla `/status` i `/karta` z paskami HP/XP
- `d4b7fc2` — wstrzykiwanie pasujących fragmentów z `lore.py` do `gm.narrate()`
- `f16371e` — wrzucanie changelogu po restarcie po zmergowanych PR-ach

## Zasady współpracy z AI
- Zawsze dawaj gotowe komendy bash/Python do wklejenia na VPS-ie (z backupem `.bak` przed edycją plików), nie ręczne instrukcje typu „podmień linię X".
- Po zmianach w kodzie przypominaj o `docker compose up -d --build`.
