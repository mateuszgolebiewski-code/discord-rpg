"""Warstwa komunikacji z modelem (zoptymalizowana pod kątem zużycia tokenów i jakości)."""
import json, logging, os, re
from google import genai
from google.genai import types
import game, lore

NARRATE_MODEL = os.getenv("GEMINI_MODEL", "gemini-4-neon")
PLAN_MODEL = os.getenv("GEMINI_PLAN_MODEL", "gemini-3.5-flash")
FALLBACK_MODEL = os.getenv("GEMINI_FALLBACK_MODEL", "gemini-3.5-flash")
API_KEY = os.getenv("GEMINI_API_KEY") or os.getenv("GOOGLE_API_KEY")
client = genai.Client(api_key=API_KEY)

with open(os.getenv("PROMPT_FILE", "prompt.md"), encoding="utf-8") as f:
    SYSTEM_PROMPT = f.read().strip()

def parse(raw):
    raw = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    else:
        a, b = raw.find("{"), raw.rfind("}")
        if a != -1 and b != -1:
            raw = raw[a:b+1]
    cleaned = raw.strip()
    if cleaned.startswith("```"):
        cleaned = re.sub(r"^```(?:json)?\s*", "", cleaned)
        cleaned = re.sub(r"\s*```$", "", cleaned)
    try:
        return json.loads(cleaned)
    except json.JSONDecodeError:
        cleaned = re.sub(r"(?m)^\s*//.*$", "", cleaned)
        cleaned = re.sub(r",\s*([}\]])", r"\1", cleaned)
        m = re.search(r"\{.*\}", cleaned, re.S)
        if m:
            cleaned = m.group(0)
        return json.loads(cleaned)

def _build_config(expect_json, thinking_budget):
    kwargs = dict(
        system_instruction=SYSTEM_PROMPT,
        temperature=0.6 if expect_json else 0.85,
        response_mime_type="application/json" if expect_json else "text/plain",
        safety_settings=[
            types.SafetySetting(category="HARM_CATEGORY_HATE_SPEECH", threshold="BLOCK_NONE"),
            types.SafetySetting(category="HARM_CATEGORY_HARASSMENT", threshold="BLOCK_NONE"),
            types.SafetySetting(category="HARM_CATEGORY_DANGEROUS_CONTENT", threshold="BLOCK_NONE"),
            types.SafetySetting(category="HARM_CATEGORY_SEXUALLY_EXPLICIT", threshold="BLOCK_NONE"),
        ],
    )
    try:
        kwargs["thinking_config"] = types.ThinkingConfig(thinking_budget=thinking_budget)
    except Exception:
        pass
    return types.GenerateContentConfig(**kwargs)

async def ask(user_prompt, context_str, expect_json=True, primary_model=None, thinking_budget=1024):
    cfg = _build_config(expect_json, thinking_budget)
    full = f"{user_prompt}\n\n---\nKONTEKST GRY:\n{context_str}"
    first = primary_model or (PLAN_MODEL if expect_json else NARRATE_MODEL)
    models = (first, FALLBACK_MODEL) if first != FALLBACK_MODEL else (first, NARRATE_MODEL)
    for m in models:
        try:
            resp = await client.aio.models.generate_content(model=m, contents=full, config=cfg)
            if resp and resp.text:
                return resp.text
        except Exception:
            logging.exception("Błąd modelu %s", m)
    raise RuntimeError("Wszystkie modele Gemini zawiodły.")

def context(s, mode="narrate"):
    """Kompaktowy format tekstowy kontekstu (~45% mniej tokenów niż pełny JSON)."""
    lines = [f"TRYB: {s.get('mode', 'eksploracja')} | KLIMAT: {s.get('tone', 'mieszany')}"]

    egroups = s.get("enemy_groups") or {}
    active_groups = sorted({p.get("group") or "glowna" for p in s.get("players", {}).values() if p.get("alive")})
    split_mode = len(active_groups) > 1
    if split_mode:
        lines.append(f"UWAGA — DRUŻYNA ROZDZIELONA ({', '.join(active_groups)}): NIE mieszaj testów, modyfikatorów, obrażeń ani efektów społecznych między różnymi grupami!")

    if s.get("enemies"):
        def _efmt(name, hp):
            est = (s.get("enemy_statuses") or {}).get(name) or {}
            st_s = " [" + ",".join(f"{k}:{v}t" for k, v in est.items()) + "]" if est else ""
            grp = f" [GRUPA:{egroups[name]}]" if (split_mode and name in egroups) else ""
            return f"{name}({hp} HP{st_s}{grp})"
        enemies_str = ", ".join(_efmt(k, v) for k, v in s["enemies"].items())
        lines.append(f"WROGOWIE: {enemies_str}")
    traders = game.get_traders(s)
    if traders:
        t_str = " | ".join(f"{t['nazwa']} [{', '.join(t.get('towary', []))}]" for t in traders)
        lines.append(f"HANDLARZE: {t_str}")
        mod_parts = []
        for _p in s.get("players", {}).values():
            if not _p.get("alive"):
                continue
            _m, _r = game.get_price_modifier(s, _p)
            if _m != 1.0:
                mod_parts.append(f"{_p['name']}: x{_m:.2f} ({_r})")
        if mod_parts:
            lines.append("MNOŻNIKI CEN ZAKUPU (używaj przy wycenie w transakcje): " + "; ".join(mod_parts))

    lines.append("GRACZE:")
    for uid, p in s.get("players", {}).items():
        if not p.get("alive"):
            continue
        eq = {**p.get("items", {}), **p.get("story", {})}
        eq_str = ",".join(f"{k}:{v}" for k, v in eq.items() if v) or "brak"
        grp_tag = f" [GRUPA:{p.get('group') or 'glowna'}]" if split_mode else ""
        base = (
            f"- {p['name']}{grp_tag} | HP:{p['hp']}/{p['max_hp']} | Stan:{game.format_statuses(p)} | "
            f"Ini:{game.initiative(p)} | PA:{game.max_ap(p)} | Broń:{p.get('weapon')} | "
            f"Pancerz:{p.get('armor') or 'brak'} | Eq:[{eq_str}]"
        )
        if mode == "plan":
            tagged = set(p.get("tagged", []))
            sk = ",".join(f"{k}:{v}" for k, v in p.get("skills", {}).items() if v >= 30 or k in tagged)
            base += f" | Um:[{sk}]"
        elif p.get("opis"):
            base += f" | Opis:{p['opis'][:500]}"
        if uid in (s.get("away") or []):
            base += " | NIEOBECNY (postać pasywna — trzyma się z tyłu i robi to, co dotychczas)"
        if p.get("perks"):
            base += f" | Perki:{','.join(p['perks'])}"
        if p.get("known"):
            base += f" | Wie:[{'; '.join(str(x)[:120] for x in p['known'][-4:])}]"
        lines.append(base)

    bs_lines = []
    for _uid, _p in s.get("players", {}).items():
        _bs = _p.get("backstory_secrets")
        if _p.get("alive") and _bs:
            _bs_list = _bs if isinstance(_bs, list) else [_bs]
            _joined = " | ".join(str(x)[:1000] for x in _bs_list[-8:] if str(x).strip())
            if _joined:
                bs_lines.append(f"* {_p['name']}: {_joined}")
    if bs_lines:
        lines.append("TAJNE BACKSTORY (WYŁĄCZNIE DO WIEDZY MG — NIE UJAWNIAJ WPROST INNYM GRACZOM):\n" + "\n".join(bs_lines))

    if s.get("scene_state"):
        lines.append("STAN SCENY:\n" + "\n".join(f"* {x}" for x in s["scene_state"][:10]))
    k_parts = [
        f"{p['name']}: {int(p.get('karma', 0)):+d} ({game.karma_label(p.get('karma', 0))} — {game.karma_hint(p.get('karma', 0))})"
        for p in (s.get("players") or {}).values()
        if p.get("alive")
    ]
    if k_parts:
        lines.append("KARMA POSTACI (prywatne — nie ujawniaj punktów ani etykiet wprost w publicznej scenie): " + "; ".join(k_parts))
    rep = s.get("reputation") or {}
    if rep:
        rep_line = "; ".join(
            f"{k}: {v.get('wynik', 0)} ({game.rep_label(v.get('wynik', 0))})"
            for k, v in list(rep.items())[:10]
        )
        lines.append(f"REPUTACJA FRAKCJI: {rep_line}")
    active_q = [q for q in (s.get("quests") or []) if q.get("status") == "aktywne"]
    if active_q:
        lines.append("AKTYWNE ZADANIA:\n" + "\n".join(
            f"* {q['tytul']}" + (f": {q['opis']}" if q.get("opis") else "")
            for q in active_q[:12]
        ))
    if s.get("chronicle"):
        lines.append("KRONIKA:\n" + "\n".join(f"* {x}" for x in s["chronicle"][-20:]))
    if s.get("summary"):
        lines.append(f"TŁO: {s['summary']}")

    hist = s.get("history", [])
    if hist:
        if mode == "plan":
            last = hist[-1]
            lines.append(f"OSTATNIA SCENA: {last.get('scena', '')[:600]}")
        else:
            recent = []
            for h in hist[-3:]:
                dekl = "; ".join(f"{k}: {v}" for k, v in (h.get("deklaracje") or {}).items())
                recent.append(f"Deklaracje: {dekl}\nScena: {h.get('scena', '')}")
            lines.append("OSTATNIE TURY:\n" + "\n---\n".join(recent))

    used_items = set()
    for _p in s.get("players", {}).values():
        if _p.get("alive"):
            used_items.update(_p.get("items", {}).keys())
            used_items.update(_p.get("story", {}).keys())
    for _t in traders:
        used_items.update(_t.get("towary", []))
    desc_lines = [f"* {k}: {game.ITEM_DESC[k]}" for k in sorted(used_items) if k in getattr(game, "ITEM_DESC", {})]
    if desc_lines:
        lines.append("OPISY PRZEDMIOTÓW (z items.json):\n" + "\n".join(desc_lines[:50]))

    # Podpowiedzi dla MG z aktywnych perków fabularnych
    _rp_perks = {
        "czujnosc": "ujawniaj tej postaci dokładne HP, statusy i widoczne słabości wrogów w scenie",
        "empatia": "opisuj tej postaci intencje, nastrój i emocje rozmówców",
        "kult_osobowosci": "NPC-e są do tej postaci z góry nastawieni przychylnie",
        "uwodziciel": "uwzględniaj łatwiejszy urok osobisty i przychylność w flirtach/rozmowach",
        "ostroznosc": "ta postać trudniej daje się zaskoczyć i szybciej wyczuwa zasadzki",
    }
    _rp_notes = []
    for _p in s.get("players", {}).values():
        if not _p.get("alive"):
            continue
        _hits = [f"{pk} ({_rp_perks[pk]})" for pk in _p.get("perks", []) if pk in _rp_perks]
        if _hits:
            _rp_notes.append(f"* {_p['name']}: " + "; ".join(_hits))
    if _rp_notes:
        lines.append("PERKI FABULARNE GRACZY (uwzględniaj w narracji):\n" + "\n".join(_rp_notes))
    _ev = s.get("pending_events") or []
    if _ev:
        lines.append("ZDARZENIA PRZED TURĄ (z komend graczy — wpleć naturalnie w narrację):\n" + "\n".join(f"* {e}" for e in _ev))
    return "\n".join(lines)

PLAN_PROMPT = """Przeanalizuj deklaracje graczy i zaplanuj mechaniczne rzuty oraz zmiany stanu.
Zwróć WYŁĄCZNIE poprawny JSON:
{
  "tryb_akcji": false,
  "tryb_napiecia": false,
  "nowi_wrogowie": [{"nazwa": "Bandzior", "hp": 18}],
  "testy": [{"gracz": "Imię", "umiejetnosc": "retoryka", "bron": null, "cel": null, "modyfikator": 0, "koszt_pa": 0}],
  "zagrozenia": [{"nazwa": "Bandzior", "wrog": true, "cel": "Imię", "szansa": 45, "kosci": 1, "inicjatywa": 9, "naklada_stan": null}],
  "leczenie_sojusznika": [{"kto": "ImięDawcy", "komu": "ImięBiorcy", "przedmiot": "stimpak"}],
  "leczenie_npc": [{"gracz": "Imię", "hp": 15}],
  "transakcje": [{"gracz": "Imię", "typ": "kup", "przedmiot": "stimpak", "ilosc": 1, "cena": null}],
  "przekazania": [{"od": "ImięDawcy", "do": "ImięOdbiorcy", "przedmiot": "klucz_przedmiotu", "ilosc": 1}],
  "utracone_przedmioty": [{"gracz": "Imię", "przedmiot": "kapsle", "ilosc": 20}],
  "lupy": [{"gracz": "Imię", "przedmiot": "kapsle", "ilosc": 15, "typ": null, "klasa": "zwykla", "opis": null, "cena": null, "unikat": false}],
  "nowe_stany": [{"gracz": "Imię", "stan": "krwawienie", "czas": 3}],
  "usun_stany": [{"gracz": "Imię", "stan": "krwawienie"}],
  "hasla": ["krótka wskazówka narracyjna"]
}

ZASADY:
1. DEESKALACJA: Jeśli gracz negocjuje, blefuje, przekupuje lub skrada się (`retoryka`, `handel`, `skradanie`), zaplanuj jego test, ale NIE GENERUJ `zagrozenia` (ataku NPC) przeciwko niemu w tej samej turze. Ustaw `tryb_akcji: true` TYLKO gdy trwa otwarta walka lub pościg.
2. INICJATYWA: Wyższa `Ini` = działa wcześniej. Jeśli szybszy gracz negocjuje (`retoryka`, `handel`), a wolniejszy atakuje ten sam cel — zaplanuj oba testy (silnik sam wstrzyma strzał wolniejszego przy sukcesie negocjacji). Jeśli szybszy strzela pierwszy, negocjacje wolniejszego dostają modyfikator `-20`.
3. LEKI: Użycie dowolnego leku z listy (__MED_LIST__) z ekwipunku (na sobie lub towarzyszu) wpisuj ZAWSZE do `leczenie_sojusznika` — NIGDY nie rób testu `pierwsza_pomoc` na leki i NIGDY nie wpisuj ich do `utracone_przedmioty`. Jeśli to NPC (np. lekarz, medyk, handlarz) albo odpoczynek leczy gracza, wpisz to do `"leczenie_npc": [{"gracz": "Imię", "hp": 15}]` (a ewentualne stany zdejmij przez `usun_stany`).
4. UMIEJĘTNOŚCI: bron_lekka, bron_ciezka, bron_energetyczna, walka_wrecz, bron_biala, rzucanie, pierwsza_pomoc, medycyna, skradanie, wytrychy, kradziez, pulapki, nauka, naprawa, retoryka, handel, hazard, przetrwanie.
5. BRONIE: __WPN_LIST__.
6. STANY: __ST_LIST__.
7. PROSTE CZYNNOŚCI: Nie wymyślaj rzutów dla prostych, bezpiecznych czynności.
7b. WALKA I ATAKI (KRYTYCZNE): Każdy strzał, seria, ogień zaporowy czy cios MUSI trafiać do tablicy `"testy"` i ZAWSZE zawierać jednocześnie: `"gracz"` (imię), `"umiejetnosc"` (`bron_lekka`/`bron_ciezka`/`bron_energetyczna`/`walka_wrecz`/`bron_biala`/`rzucanie`), `"bron"` (dokładny klucz broni z listy/ekwipunku gracza, np. `pistolet_10mm`, `strzelba`, `pistolet_obserwatora`) ORAZ `"cel"` (dokładna nazwa wroga z `wrogowie`, np. `Strażnik Stajni #1`). Brak `"bron"` lub `"cel"` sprawi, że silnik nie odejmie HP! NIE wymyślaj ataków dla postaci, która w swojej deklaracji w tej turze nie atakowała.
8. OKAZJE DIALOGOWE I ROZMOWA: Jeśli gracz nawiązuje do OKAZJI DIALOGOWYCH Z OSTATNIEJ SCENY lub próbuje kogoś przekonać, zastraszyć, blefować, targować się albo użyć wiedzy w rozmowie (np. `retoryka`, `handel`, `nauka`, `medycyna`, `naprawa`, `przetrwanie`), OBOWIĄZKOWO zaplanuj dla niego test tej umiejętności w `testy`!
9. HANDEL, PACZKI I PRZEKAZYWANIE PRZEDMIOTÓW (OBOWIĄZKOWO): Gdy gracz w deklaracji kupuje, bierze, zamawia lub sprzedaje towar u handlarza (np. „kupuję stimpaka”, „biorę 20 nabojów”), ZAWSZE wpisuj to do tablicy `"transakcje"`! W `transakcje` podawaj opcjonalne pole `"cena"` (całkowity wynegocjowany koszt w kapslach, np. `{"gracz":"Imię","typ":"kup","przedmiot":"srut","ilosc":12,"cena":4}`). Gdy gracz oddaje lub podaje przedmiot/kapsle innemu graczowi (również tuż po zakupie!), dodaj wpis do `"przekazania": [{"od":"ImięDawcy","do":"ImięOdbiorcy","przedmiot":"klucz_przedmiotu","ilosc":1}]`. Odbiór wygranej u bukmachera lub zapłaty za zlecenie to NIE jest handel — wpisuj go do `"lupy"`, nigdy do `"transakcje"`.
10. TRYB NAPIĘCIA (`"tryb_napiecia": true/false`): Gdy sytuacja robi się gęsta i stresowa (np. zamknięta brama, dłonie na kaburach, skradanie obok strażnika, przesłuchanie, negocjacje na ostrzu noża), ale NIKT jeszcze nie zaatakował (`tryb_akcji: false`), ustaw `"tryb_napiecia": true`. W stanie napięcia KAŻDY blef, zastraszenie, negocjacja pod presją lub ryzykowny manewr MUSI mieć zaplanowany rzut w `testy` (`retoryka`, `handel`, `skradanie`, `wytrychy`). Gdy napięcie opadnie, ustaw `"tryb_napiecia": false`.
11. HAZARD VS HANDEL: Wszystkie gry losowe, kasyno, karty, kości, ruletka, automaty, obstawianie walk, zakłady i bukmacherka ZAWSZE używają umiejętności `hazard` (NIGDY `handel`!). Umiejętność `handel` stosuj wyłącznie do kupna/sprzedaży towarów, negocjowania cen, wyceny łupów i stawek za zlecenia.
12. KAPSLE, WYGRANE I ROZRÓŻNIENIE `utracone_przedmioty` vs `lupy`:
- Gdy gracz DAJE, WRĘCZA, RZUCA, PŁACI lub STAWIA kapsle/przedmioty NPC-owi (łapówka, napiwek, zakład, darowizna), wpisuj je WYŁĄCZNIE do `"utracone_przedmioty"` — NIGDY do `"lupy"`!
- Do `"lupy"` wpisuj WYŁĄCZNIE to, co gracz DOSTAJE, ZDOBYWA lub ZNAJDUJE.
- Wygrane u bukmachera, w kasynie, kartach, kościach, hazardzie oraz prywatne zlecenia należą WYŁĄCZNIE do TEGO gracza, który obstawiał / grał / wykonywał akcję. NIGDY nie dziel ich między resztę drużyny!
- Wpisy `{"gracz":"Imię","przedmiot":"kapsle","ilosc":KWOTA}` w `"lupy"` dodawaj TYLKO dla osób, które fizycznie odbierają kasę. Na całą drużynę dziel wypłatę tylko wtedy, gdy zleceniodawca wyraźnie płaci wszystkim albo sami gracze w deklaracjach dzielą łup.
- Przed przyjęciem zakładu u bukmachera, w hazardzie lub zapłaty sprawdź aktualną liczbę kapsli gracza w kontekście — NIGDY nie pozwól postawić ani wydać więcej, niż ma w ekwipunku.
- Przy faktycznej wypłacie nagrody za zlecenie, jeśli konkretna kwota nie padła wcześniej w rozmowie, ustal uczciwą stawkę (np. 100–250 kapsli za transport/eskortę) i wpisz ją w `"lupy"`.
13. ZAKAZ SPAMOWANIA TYCH SAMYCH PRÓB: Jeśli gracz w kolejnej turze usilnie powtarza dokładnie tę samą nieudaną czynność z ostatniej sceny bez zmiany warunków otoczenia, narzędzi lub podejścia (np. kolejne czytanie tego samego notesu w tym samym miejscu, ponowne szarpanie tych samych drzwi), NIE dawaj mu zwykłego rzutu! Ustaw surowy modyfikator `-40` albo całkowicie pomiń test i w `hasla` / `utracone_przedmioty` / `zagrozenia` wymuś konkretną komplikację lub porażkę (np. strata czasu, hałas alarmujący NPC-a, złamany przedmiot, drobne obrażenia). Jeśli gracz zmienił warunki (inne miejsce, nowe narzędzie, pomoc towarzysza), rzut przebiega normalnie.
14. DYNAMICZNE NOWE PRZEDMIOTY: Gdy w fabule pojawia się nowy, nietypowy przedmiot spoza `items.json` (np. unikatowy samopał, dziwny stymulant, przedwojenna kurtka), w `lupy` podaj `"typ"` (`bron`/`pancerz`/`medykament`/`narzedzie`/`inne`), krótki `"opis"`, `"cena"`, `"unikat": true/false` oraz statystyki (`kosci`, `umiejetnosc`, `amunicja` dla broni; `redukcja` dla pancerza; `efekt`+`wartosc` dla medykamentu). Silnik sam go zarejestruje w grze.
15. CELE ATAKÓW (ZAKAZ PODMIANY): Jeśli gracz wyraźnie atakuje NPC-a, którego nie ma jeszcze w `WROGOWIE` (np. cywila, technika, więźnia, neutralnego strażnika), OBOWIĄZKOWO dodaj tego NPC-a do `nowi_wrogowie` (sensowne HP, np. 8–12 dla cywila/technika) i w `testy` ustaw `cel` na jego DOKŁADNĄ nazwę. NIGDY nie podmieniaj celu gracza na innego wroga z listy `WROGOWIE` (zwłaszcza z innego poziomu, pokoju lub korytarza). Jeśli wskazany cel faktycznie nie istnieje w scenie, nie wpisuj ataku do `testy`.

16. PYTANIE O CENĘ / CENNIK (BEZ TESTU): Jeśli gracz pyta jedynie o cenę, cennik, ofertę, dostępność towaru lub prostą informację (np. „ile to kosztuje?”, „co masz na sprzedaż?”, „pokaż cennik”), NIE dodawaj testu `handel`, `retoryka` ani żadnego rzutu społecznego do `testy`. Rzut na `handel`/`retoryka` dodawaj TYLKO wtedy, gdy gracz wyraźnie próbuje obniżyć cenę, wynegocjować lepsze warunki, przekonać rozmówcę albo coś wymusić.

17. ROZDZIELONE GRUPY (IZOLACJA I AUTO-PODZIAŁ): Jeśli gracze mają różne tagi `[GRUPA:...]`, traktuj ich jak osobne sceny — testy, sukcesy/porażki, modyfikatory, efekty społeczne i obrażenia jednej grupy NIE MOGĄ wpływać na inną grupę ani na wrogów z innej grupy. Opcjonalnie możesz dodać w JSON pole `"grupy"` (słownik `{"Imię postaci lub wroga": "nazwa_grupy"}`) lub `"polacz_wszystkich": true` — rób to TYLKO wtedy, gdy postać wyraźnie przechodzi do innego pomieszczenia/lokacji (nie przy zwykłym staniu obok siebie) albo gdy wszyscy wracają w jedno miejsce.

18. WĄTKI Z TAJNYCH BACKSTORY (RZADKO, BEZ SPAMU): Gdy bieżąca scena naturalnie styka się z czyimś `TAJNE BACKSTORY`, możesz rzadko (maks. 1 postać na scenę, nigdy co turę) podsunąć w `hasla` subtelny trop, reakcję NPC-a lub drobny haczyk fabularny — nawet jeśli akcja jest jawna. Nie wciskaj sekretów na siłę i nigdy nie każ ujawniać ich treści wprost.

19. AKCJE SKRYTE (`[TAJNA AKCJA - SKRYCIE]`): Prefiks ten oznacza wyłącznie dyskrecję przed innymi graczami. Dobieraj umiejętność w `testy` wyłącznie do faktycznej czynności (np. `kradziez`, `wytrychy`, `pulapki`, `retoryka`, `naprawa`). Używaj `skradanie` TYLKO wtedy, gdy postać faktycznie się skrada, ukrywa lub przemyka niezauważona.
"""

async def plan(s):
    ctx = context(s, mode="plan")
    hidden_set = set(s.get("hidden", []))
    acts = {
        s["players"][u]["name"]: (f"[TAJNA AKCJA - SKRYCIE] {a}" if u in hidden_set else a)
        for u, a in s["actions"].items() if u in s["players"]
    }
    last_hist = (s.get("history") or [{}])[-1]
    last_opps = last_hist.get("okazje_dialogowe") or last_hist.get("okazje") or []
    opp_note = f"\nOKAZJE DIALOGOWE Z OSTATNIEJ SCENY (użycie wymaga zaplanowania testu umiejętności!): {json.dumps(last_opps, ensure_ascii=False)}" if last_opps else ""
    fd = s.get("forced_danger")
    danger_map = {
        "male": (
            "PRIORYTET ABSOLUTNY (NADPISUJE ZASADĘ 1) — WYMUSZONE ZAGROŻENIE MAŁE: "
            "W tej turze MUSI dojść do nagłej komplikacji lub pułapki (np. kradzież, urwany pasek plecaka, awaria/zacięcie sprzętu, żrący wyciek). "
            "OBOWIĄZKOWO wpisz utratę 1 przedmiotu lub kapsli w 'utracone_przedmioty' (albo zaplanuj trudny test ratunkowy z modyfikatorem -20)!"
        ),
        "srednie": (
            "PRIORYTET ABSOLUTNY (NADPISUJE ZASADĘ 1) — WYMUSZONE ZAGROŻENIE ŚREDNIE: "
            "W tej turze MUSI dojść do nagłego ataku, zasadzki lub wypadku (np. ostrzał z ukrycia, atak mutanta, zawalenie stropu)! "
            "OBOWIĄZKOWO ustaw 'tryb_akcji': true ORAZ dodaj wpis w 'zagrozenia' zadający realne obrażenia HP jednemu lub kilku graczom w tej turze!"
        ),
        "duze": (
            "PRIORYTET ABSOLUTNY (NADPISUJE ZASADĘ 1) — WYMUSZONE ZAGROŻENIE DUŻE (ŚMIERTELNE): "
            "W tej turze MUSI dojść do śmiertelnie groźnego zdarzenia (np. snajper, eksplozja miny/granatu, elitarny wróg, zawalenie budynku)! "
            "OBOWIĄZKOWO ustaw 'tryb_akcji': true ORAZ dodaj w 'zagrozenia' potężny atak lub śmiertelną pułapkę o wysokich obrażeniach, która może zabić lub ciężko ranić postać!"
        ),
    }
    danger_note = f"\n{danger_map[fd]}" if fd in danger_map else ""
    fs_map = {
        s["players"][u]["name"]: sk
        for u, sk in (s.get("forced_skill") or {}).items()
        if u in s["players"] and u in s["actions"] and sk and sk != "auto"
    }
    fs_note = (
        f"\nSUGEROWANE UMIEJĘTNOŚCI GRACZY (użyj wskazanej umiejętności, O ILE ma sens w kontekście akcji; jeśli to absurd, np. otwieranie skrzyni retoryką, dobierz właściwą umiejętność): {json.dumps(fs_map, ensure_ascii=False)}"
        if fs_map else ""
    )
    pp = (
        PLAN_PROMPT
        .replace("__MED_LIST__", ", ".join(f"`{k}`" for k in sorted(game.MEDICAL)))
        .replace("__WPN_LIST__", ", ".join(sorted(game.WEAPONS)))
        .replace("__ST_LIST__", ", ".join(game.STATUSES))
    )
    prompt = f"{pp}{opp_note}{danger_note}{fs_note}\n\nDEKLARACJE GRACZY:\n{json.dumps(acts, ensure_ascii=False)}"
    for _attempt in range(2):
        raw = await ask(prompt, ctx, expect_json=True, primary_model=PLAN_MODEL, thinking_budget=768)
        try:
            return parse(raw)
        except json.JSONDecodeError:
            if _attempt == 1:
                raise

NARRATE_PROMPT = """Opisz przebieg tury na podstawie kontekstu, deklaracji graczy i DOKŁADNYCH WYNIKÓW Z SILNIKA.
Zwróć WYŁĄCZNIE poprawny JSON:
{
  "scena": "Opis tury po polsku (2-3 zwięzłe akapity) + krótkie pytanie na koniec.",
  "stan_sceny": ["aktualny, prawdziwy fakt o otoczeniu i NPC-ach, maks 10 pozycji"],
  "kronika": ["ważny, trwały fakt fabularny, maks 2 pozycje"],
  "cel_osiagniety": null,
  "handlarze": [],
  "okazje_dialogowe": [],
  "zadania": [],
  "zmiana_reputacji": [],
  "zmiana_karmy": {},
  "sekrety": {}
}

ZASADY:
1. SUKCES TO SUKCES: Przy udanym `retoryka` lub `handel` NPC MUSI zareagować pozytywnie (wstrzymać ogień, opuścić broń, zawrzeć układ). Nigdy nie strzela po udanym teście retoryki!
2. HIERARCHIA HP I STANÓW: Jeśli w `GRACZE` postać ma `HP > 0` i `Stan: zdrowy`, jest przytomna i na nogach. Usuń ze `stan_sceny` stare wpisy o jej nieprzytomności lub wykrwawianiu się.
3. SZANUJ WYNIKI: Opisz dokładnie to, co zaszło w `wyniki_silnika` (trafienia, pudła, wstrzymanie ognia i ubezpieczanie na muszce, śmierć wroga zanim zaatakował, leczenie, przedmioty).
4. `cel_osiagniety`: `{"opis": "...", "waga": "male|srednie|duze"}` lub `null`.
5. `handlarze`: lista wszystkich aktywnych handlarzy/sklepów w scenie (np. gdy drużyna się rozdzieliła!), każdy jako `{"nazwa": "Imię", "towary": ["stimpak", "bandaz"]}` (tylko nazwy z cennika). Pusta lista `[]` jeśli brak.
6. EKSPLORACJA I ROZGLĄDANIE SIĘ: Gdy gracz deklaruje, że się rozgląda, szuka, bada teren lub obserwuje okolicę, NIE zbywaj go ogólnikiem! Opisz szczegółowo otoczenie i wymień w narracji konkretne 2-3 elementy do interakcji: ciekawe miejscówki/przejścia, przedmioty/ślady oraz widoczne osoby lub sylwetki, dając graczom jasne opcje dalszego działania.
7. SPÓJNOŚĆ Z WYNIKAMI SILNIKA: Nie opisuj otrzymania konkretnej zapłaty, przedmiotów ani wyleczenia, jeśli nie ma ich w "wyniki_silnika" (chyba że dopiero padła słowna obietnica bez przekazania do ręki).
8. TAJNE BACKSTORY GRACZY (SILNIK FABULARNY Z HAMULCEM): Wpisy w `TAJNE BACKSTORY` działają przez całą grę (również w zwykłych, jawnych turach), ale **nie używaj ich na siłę w każdej scenie**. Domyślnie zostawiaj `"sekrety": {}`. Nawiązuj do sekretu (maks. 1 postać na scenę) wyłącznie wtedy, gdy bieżąca lokacja, NPC lub sytuacja naprawdę naturalnie go dotyka. W publicznej `scena` pokazuj tylko zewnętrzny trop/napięcie (bez ujawniania treści sekretu), a prywatne rozpoznanie wysyłaj wyłącznie właścicielowi w `sekrety` (DM). Pełne ujawnienie może nastąpić tylko wtedy, gdy sam gracz je wyjawi lub wyniknie to wprost z fabuły.
9. `okazje_dialogowe`: domyślnie pusta lista `[]`. Wyjątkowo (rzadko!) dodaj maks. 1 wpis w formacie `"Imię [istniejąca umiejętność]: krótka podpowiedź"` (dozwolone: bron_lekka, bron_ciezka, bron_energetyczna, walka_wrecz, bron_biala, rzucanie, pierwsza_pomoc, medycyna, skradanie, wytrychy, kradziez, pulapki, nauka, naprawa, retoryka, handel, hazard, przetrwanie — NIGDY Spostrzegawczość!).
10. `zadania`: domyślnie `[]`. Dodaj lub zaktualizuj wpis `{"tytul": "Krótka nazwa", "status": "aktywne|ukonczone|nieudane", "opis": "1 krótkie zdanie"}` TYLKO gdy drużyna dostaje realne zlecenie/trop lub faktycznie je kończy/zawala (maks. 2 wpisy na turę, bez duplikowania drobiazgów). NIGDY nie wpisuj do `zadania` prywatnych celów z `TAJNE BACKSTORY` ani rzeczy ujawnionych wyłącznie w `sekrety` (DM) — zadanie może trafić na listę dopiero wtedy, gdy narrator jawnie ujawni je w publicznej `scena`.
11. `zmiana_reputacji`: domyślnie `[]`. Dodaj `{"frakcja": "Nazwa", "delta": -10..10, "powod": "krótki powód"}` TYLKO gdy jawne czyny drużyny realnie zmieniły nastawienie frakcji/rodziny/osady (zakres maks. -25 do +25). NIE zmieniaj reputacji za akcje skryte, jeśli nie wyszły na jaw.
12. `zmiana_karmy`: domyślnie `{}`. Podaj `{"Imię postaci": {"delta": -10..10, "powod": "krótki powód"}}` TYLKO za wyraźne moralne czyny (bezinteresowna pomoc, litość, kradzież, okrucieństwo, zdrada; zakres maks. -15 do +15). W przeciwieństwie do reputacji karma liczy się ZAWSZE — również za czyny skryte bez świadków. Nie wspominaj o punktach karmy w publicznej `scena`. NPC-e nie znają ukrytej karmy postaci — reagują na nią wyłącznie pośrednio (tonem, nieufnością lub szacunkiem) przy skrajnych wartościach albo gdy czyn miał świadków."""

async def narrate(s, log, hasla=None):
    ctx = context(s, mode="narrate")
    lore_txt = lore.search(hasla, top=2) if hasla else ""
    if lore_txt:
        ctx += f"\nLORE (z biblii świata):\n{lore_txt}"
    hidden_set = set(s.get("hidden", []))
    acts = {
        s["players"][u]["name"]: (f"[TAJNA AKCJA - SKRYCIE] {a}" if u in hidden_set else a)
        for u, a in s["actions"].items() if u in s["players"]
    }
    secret_players = [s["players"][u]["name"] for u in hidden_set if u in s["players"]]
    payload = {"deklaracje": acts, "wyniki_silnika": log, "wskazowki": hasla or []}
    prompt = f"{NARRATE_PROMPT}\n\nDANE TURY:\n{json.dumps(payload, ensure_ascii=False)}"
    for _attempt in range(2):
        raw = await ask(prompt, ctx, expect_json=True, primary_model=NARRATE_MODEL, thinking_budget=768)
        try:
            return parse(raw)
        except json.JSONDecodeError:
            if _attempt == 1:
                raise

async def summarize(s):
    data = {
        "stare_streszczenie": s.get("summary", ""),
        "kronika": s.get("chronicle", [])[-15:],
        "sceny": [h.get("scena", "") for h in s.get("history", [])[:-10]],
    }
    return await ask(
        "Streść dotychczasowy przebieg kampanii w JEDNYM zwięzłym akapicie po polsku (maks. 100 słów), zachowując kluczowe imiona, długi, sojusze i aktualny cel.",
        json.dumps(data, ensure_ascii=False),
        expect_json=False,
        primary_model=PLAN_MODEL,
        thinking_budget=256,
    )