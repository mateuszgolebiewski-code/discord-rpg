# Fallout bot: uruchomienie

## 1. Discord
1. Wejdź na https://discord.com/developers/applications → **New Application**.
2. **Bot** → **Reset Token** → skopiuj token.
3. **OAuth2 → URL Generator**: zakresy `bot` i `applications.commands`; uprawnienia **View Channels** i **Send Messages**. Otwórz link i dodaj bota na serwer.
4. W Discordzie włącz Ustawienia → Zaawansowane → Tryb dewelopera. Prawy klik na serwer → **Kopiuj ID**.

## 2. Klucz API
Na https://platform.claude.com załóż konto, doładuj kilka dolarów, ustaw limit wydatków i utwórz klucz.

## 3. VPS (Docker)
Na swoim komputerze:

    scp fallout-bot.zip UZYTKOWNIK@IP_SERWERA:~

Na serwerze:

    sudo apt install unzip      # jeśli brak
    unzip fallout-bot.zip && cd fallout-bot
    cp .env.example .env && nano .env    # wpisz token, ID serwera i klucz
    chmod 600 .env
    docker compose up -d --build
    docker compose logs -f

Domena, Nginx i otwarte porty nie są potrzebne. Nie wrzucaj `.env` do publicznego katalogu strony.

## 4. Gra
1. Każdy: `/postac` (SPECIAL o sumie 40, np. 6 6 6 5 6 7 4; umiejętności np. `bron_lekka,skradanie,retoryka`).
2. Admin na kanale gry: `/start przygoda: napad na karawanę pod Shady Sands`.
3. Gracze: `/akcja`. Tura rusza, gdy wszyscy żywi odpiszą, po 24 h albo po `/tura`.
4. Pomocnicze: `/status`, `/stimpak`. Po śmierci: nowe `/postac`.

Włączcie wiadomości prywatne od członków serwera (sekrety idą na DM).

## Kłopoty
- Brak komend: sprawdź GUILD_ID i zakres `applications.commands`, zrestartuj Discorda.
- Błąd tury: `docker compose logs --tail=50` (klucz, saldo, uprawnienia kanału).
- Po zmianach w plikach: `docker compose up -d --build`.
- Kopia zapasowa: plik `data/state.json`.

## Wersja 2
Nowe: punkty akcji (liczba ataków), inicjatywa, broń i amunicja, łupy, XP i poziomy.
Komendy: `/ekwipunek`, `/wyposaz`, `/rozwin`.

Aktualizacja z v1: zrób kopię `data/state.json`, w katalogu nadrzędnym `unzip -o fallout-bot-v2.zip`,
potem `cd fallout-bot && docker compose up -d --build`. `.env` i zapis gry zostają.

Nadal brak: panelu WWW, mapy i zasięgów, cech, perków, pancerza i handlu. Zasady są uproszczone względem gry.

## Wersja 3
`/sklep`, `/kup`, `/sprzedaj`, `/daj`, `/perk`, `/cofnij`; pancerze zakładasz przez `/wyposaz`.
Stan gry zmieniony między turami (np. zakupy po ostatniej turze) też się cofa przy `/cofnij`.
Aktualizacja: jak w v2, ale plik `fallout-bot-v3.zip`.

Próba przed sesją: `/postac`, `/start`, `/akcja` z atakiem, `/ekwipunek`, `/kup 10mm 5`, `/cofnij`.

## Wersja 4: kronika
`/kronika`, `/zapamietaj`, `/zapomnij`. MG sam dopisuje ważne fakty (limit 150). Aktualizacja jak poprzednio, plik `fallout-bot-v4.zip`.

## Wersja 5: Fallout Bible
Plik tekstowy UTF-8: `fallout-bot/data/biblia.txt`. Bez pliku bot działa normalnie.
