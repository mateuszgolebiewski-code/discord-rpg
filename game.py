import unicodedata, re
import copy, json, os, random

PATH = os.getenv("STATE_PATH", "data/state.json")
GURPS = True

SPECIAL = ("ST", "PE", "EN", "CH", "IN", "AG", "LK")
STATS = SPECIAL

SKILLS = {
    "bron_lekka": ("AG", 2),
    "bron_ciezka": ("ST", 1),
    "bron_energetyczna": ("PE", 2),
    "walka_wrecz": ("ST", 2),
    "bron_biala": ("ST", 2),
    "rzucanie": ("AG", 2),
    "pierwsza_pomoc": ("PE", 2),
    "medycyna": ("IN", 2),
    "skradanie": ("AG", 2),
    "wytrychy": ("PE", 1),
    "kradziez": ("AG", 2),
    "pulapki": ("PE", 1),
    "nauka": ("IN", 3),
    "naprawa": ("IN", 2),
    "retoryka": ("CH", 3),
    "handel": ("CH", 2),
    "hazard": ("LK", 3),
    "przetrwanie": ("EN", 2),
}

ITEMS_PATH = os.getenv("ITEMS_PATH", "items.json")

def load_items():
    if not os.path.exists(ITEMS_PATH):
        return {}
    with open(ITEMS_PATH, encoding="utf-8") as f:
        return json.load(f)

ITEMS = load_items()
WEAPONS = {
    k: (v["umiejetnosc"], int(v["kosci"]), int(v.get("mod", 0)), int(v.get("koszt_pa", 4)), v.get("stan", "krwawienie"), v.get("amunicja"))
    for k, v in ITEMS.items() if v.get("typ") == "bron"
}
ARMOR = {
    k: int(v["redukcja"])
    for k, v in ITEMS.items() if v.get("typ") == "pancerz"
}
MEDICAL = {
    k: (v["efekt"], v["wartosc"])
    for k, v in ITEMS.items() if v.get("typ") == "medykament"
}
PRICES = {
    k: int(v["cena"])
    for k, v in ITEMS.items() if int(v.get("cena", 0)) > 0 and k != "kapsle"
}
ITEM_DESC = {
    k: str(v.get("opis", "")).strip()
    for k, v in ITEMS.items() if v.get("opis")
}
UNIQUE_ITEMS = {
    k for k, v in ITEMS.items() if v.get("unikat")
}

def anyone_has_item(s, item):
    for _p in s.get("players", {}).values():
        if _p.get("items", {}).get(item, 0) > 0 or _p.get("story", {}).get(item, 0) > 0:
            return True
    return False

PERKS = {
    # Dotychczasowe (kompatybilne ze starymi zapisami)
    "twardziel": "+1 redukcji obrażeń",
    "szybki": "+2 maksymalne PA",
    "snajper": "+10% do celności broni",
    "zywotny": "+8 maksymalnego HP",
    # Fallout 2 — dostosowane do silnika
    "czlowiek_akcji": "[poz.12, AG 5] +1 maksymalne PA w walce",
    "adrenalina": "[poz.6, ST<10] +2 obr. wręcz/białą, gdy HP < 50%",
    "czujnosc": "[poz.3, PE 5] MG ujawnia dokładne HP, statusy i słabości wrogów",
    "lepsze_krytyki": "[poz.9, PE 6, AG 4, LK 6] Krytyki zadają x2.0 zamiast x1.5",
    "szybka_piesc": "[poz.15, AG 6] Ataki wręcz i białą kosztują -1 PA",
    "silny_cios": "[poz.3, ST 6, AG 6] +2 obr. wręcz i bronią białą",
    "bystre_oko": "[poz.6, AG 6, LK 6] +2 obr. bronią dystansową",
    "szybkostrzelnosc": "[poz.15, PE 6, IN 6, AG 7] Ataki dystansowe kosztują -1 PA",
    "ostroznosc": "[poz.3, PE 6] +2 do Inicjatywy i czujność przy zasadzkach",
    "kult_osobowosci": "[poz.12, CH 10] NPC-e nastawieni przychylnie (fabularnie)",
    "saper": "[poz.9, AG 4, pulapki 60%] +3 obr. z broni rzucanych",
    "unik": "[poz.9, AG 6] -10% do szansy trafienia przez wrogów",
    "szybka_reakcja": "[poz.3, PE 6] +2 do Inicjatywy",
    "wyksztalcony": "[poz.6, IN 6] +2 dodatkowe pkt umiejętności przy awansie",
    "empatia": "[poz.6, PE 7, IN 5] MG opisuje emocje i nastawienie rozmówców",
    "szybkie_leczenie": "[poz.3, EN 6] +4 HP więcej ze środków leczących HP",
    "szczesciarz": "[poz.6, LK 8] +25% więcej kapsli z łupów",
    "hazardzista": "[poz.6, hazard 50%] Jednorazowo +20% do hazard",
    "duch": "[poz.6, skradanie 60%] Jednorazowo +15% do skradanie",
    "nieszkodliwy": "[poz.6, kradziez 50%] Jednorazowo +20% do kradziez",
    "uzdrowiciel": "[poz.3, PE 7, IN 5, AG 6, pierwsza_pomoc 40%] +6 HP ze środków leczących",
    "tu_i_teraz": "[poz.3] Natychmiastowy awans o 1 poziom",
    "uwodziciel": "[poz.3, EN 5, AG 5] Większa szansa na sukcesy w uwodzeniu (fabularnie)",
    "dlugowieczny": "[poz.12, EN 4] +4 dodatkowe max HP przy każdym awansie",
    "lekki_krok": "[poz.9, AG 5, LK 5] Jednorazowo +15% do pulapki",
    "zywa_anatomia": "[poz.12, medycyna 60%] +10% do medycyna i +3 obr. w walce",
    "mistrz_zlodziei": "[poz.12, wytrychy 50%, kradziez 50%] +15% do wytrychy i kradziez",
    "mistrz_handlu": "[poz.12, CH 7, handel 65%] -25% do cen zakupów u handlarzy",
    "medyk": "[poz.12, pierwsza_pomoc 40% lub medycyna 40%] +10% do pierwsza_pomoc i medycyna",
    "wiecej_krytykow": "[poz.6, LK 6] Łatwiejszy krytyk (3k6 <= 5 przy trafieniu)",
    "zlota_raczka": "[poz.12, nauka 40% lub naprawa 40%] +10% do nauka i naprawa",
    "negocjator": "[poz.6, handel 50%, retoryka 50%] +10% do handel i retoryka",
    "odpornosc_rad": "[poz.6, EN 6, IN 4] -1 obr. od stanu napromieniowanie",
    "piroman": "[poz.9, bron_ciezka 60%] +4 obr. z miotacz_ognia i koktajl_molotowa",
    "sprzedawca": "[poz.6, handel 50%] Jednorazowo +20% do handel",
    "cicha_smierc": "[poz.18, AG 9, skradanie 70%, walka_wrecz 70%] +50% obr. wręcz/białą (styl skrytobójcy)",
    "odpornosc_jad": "[poz.6, EN 3] -2 obr. od stanu zatrucie",
    "mowca": "[poz.9, retoryka 50%] Jednorazowo +20% do retoryka",
    "przetrwaniec": "[poz.3, EN 6, IN 6, przetrwanie 40%] Jednorazowo +20% do przetrwanie",
    "pojetny_uczen": "[poz.3, IN 4] +10% bonusowego XP",
    "zlodziej": "[poz.3] +10% do skradanie, wytrychy, kradziez i pulapki",
    "pancerz_skory": "[poz.3, EN 6, LK 6] +1 redukcji obrażeń",
}

PERK_REQS = {
    "twardziel": {"lvl": 3},
    "szybki": {"lvl": 3},
    "snajper": {"lvl": 3},
    "zywotny": {"lvl": 3},
    "czlowiek_akcji": {"lvl": 12, "sp": {"AG": 5}},
    "adrenalina": {"lvl": 6, "sp_lt": {"ST": 10}},
    "czujnosc": {"lvl": 3, "sp": {"PE": 5}},
    "lepsze_krytyki": {"lvl": 9, "sp": {"PE": 6, "AG": 4, "LK": 6}},
    "szybka_piesc": {"lvl": 15, "sp": {"AG": 6}},
    "silny_cios": {"lvl": 3, "sp": {"ST": 6, "AG": 6}},
    "bystre_oko": {"lvl": 6, "sp": {"AG": 6, "LK": 6}},
    "szybkostrzelnosc": {"lvl": 15, "sp": {"PE": 6, "IN": 6, "AG": 7}},
    "ostroznosc": {"lvl": 3, "sp": {"PE": 6}},
    "kult_osobowosci": {"lvl": 12, "sp": {"CH": 10}},
    "saper": {"lvl": 9, "sp": {"AG": 4}, "sk": {"pulapki": 60}},
    "unik": {"lvl": 9, "sp": {"AG": 6}},
    "szybka_reakcja": {"lvl": 3, "sp": {"PE": 6}},
    "wyksztalcony": {"lvl": 6, "sp": {"IN": 6}},
    "empatia": {"lvl": 6, "sp": {"PE": 7, "IN": 5}},
    "szybkie_leczenie": {"lvl": 3, "sp": {"EN": 6}},
    "szczesciarz": {"lvl": 6, "sp": {"LK": 8}},
    "hazardzista": {"lvl": 6, "sk": {"hazard": 50}},
    "duch": {"lvl": 6, "sk": {"skradanie": 60}},
    "nieszkodliwy": {"lvl": 6, "sk": {"kradziez": 50}},
    "uzdrowiciel": {"lvl": 3, "sp": {"PE": 7, "IN": 5, "AG": 6}, "sk": {"pierwsza_pomoc": 40}},
    "tu_i_teraz": {"lvl": 3},
    "uwodziciel": {"lvl": 3, "sp": {"EN": 5, "AG": 5}},
    "dlugowieczny": {"lvl": 12, "sp": {"EN": 4}},
    "lekki_krok": {"lvl": 9, "sp": {"AG": 5, "LK": 5}},
    "zywa_anatomia": {"lvl": 12, "sk": {"medycyna": 60}},
    "mistrz_zlodziei": {"lvl": 12, "sk": {"wytrychy": 50, "kradziez": 50}},
    "mistrz_handlu": {"lvl": 12, "sp": {"CH": 7}, "sk": {"handel": 65}},
    "medyk": {"lvl": 12, "sk_any": {"pierwsza_pomoc": 40, "medycyna": 40}},
    "wiecej_krytykow": {"lvl": 6, "sp": {"LK": 6}},
    "zlota_raczka": {"lvl": 12, "sk_any": {"nauka": 40, "naprawa": 40}},
    "negocjator": {"lvl": 6, "sk": {"handel": 50, "retoryka": 50}},
    "odpornosc_rad": {"lvl": 6, "sp": {"EN": 6, "IN": 4}},
    "piroman": {"lvl": 9, "sk": {"bron_ciezka": 60}},
    "sprzedawca": {"lvl": 6, "sk": {"handel": 50}},
    "cicha_smierc": {"lvl": 18, "sp": {"AG": 9}, "sk": {"skradanie": 70, "walka_wrecz": 70}},
    "odpornosc_jad": {"lvl": 6, "sp": {"EN": 3}},
    "mowca": {"lvl": 9, "sk": {"retoryka": 50}},
    "przetrwaniec": {"lvl": 3, "sp": {"EN": 6, "IN": 6}, "sk": {"przetrwanie": 40}},
    "pojetny_uczen": {"lvl": 3, "sp": {"IN": 4}},
    "zlodziej": {"lvl": 3},
    "pancerz_skory": {"lvl": 3, "sp": {"EN": 6, "LK": 6}},
}

def can_take_perk(p, name):
    if name not in PERKS or name in p.get("perks", []):
        return False
    if len(p.get("perks", [])) >= p.get("level", 1) // 3:
        return False
    req = PERK_REQS.get(name, {})
    if p.get("level", 1) < req.get("lvl", 3):
        return False
    sp = p.get("special", {})
    sk = p.get("skills", {})
    for k, v in req.get("sp", {}).items():
        if sp.get(k, 0) < v:
            return False
    for k, v in req.get("sp_lt", {}).items():
        if sp.get(k, 0) >= v:
            return False
    for k, v in req.get("sk", {}).items():
        if sk.get(k, 0) < v:
            return False
    sk_any = req.get("sk_any")
    if sk_any and not any(sk.get(k, 0) >= v for k, v in sk_any.items()):
        return False
    return True

STATUSES = {
    "krwawienie": {"nazwa": "Krwawienie", "ikona": "🩸", "dot": 2},
    "ogluszenie": {"nazwa": "Ogłuszenie", "ikona": "💫", "dot": 0},
    "oslepienie": {"nazwa": "Oślepienie", "ikona": "🙈", "dot": 0},
    "zatrucie": {"nazwa": "Zatrucie", "ikona": "☠️", "dot": 3},
    "napromieniowanie": {"nazwa": "Napromieniowanie", "ikona": "☢️", "dot": 2},
}

DEFAULT_STATE = {
    "channel": None,
    "tone": "mieszany",
    "players": {},
    "enemies": {},
    "xp_value": {},
    "actions": {},
    "since": None,
    "history": [],
    "archive": [],
    "summary": "",
    "chronicle": [],
    "scene_state": [],
    "achieved": [],
    "quests": [],
    "reputation": {},
    "trader": None,
    "traders": [],
    "enemy_statuses": {},
    "votes": {},
    "vote_since": 0,
    "skip": [],
    "away": [],
    "hidden": [],
    "custom": {},
    "mode": "eksploracja",
    "turn_order": [],
}

def load():
    if not os.path.exists(PATH):
        os.makedirs(os.path.dirname(PATH) or ".", exist_ok=True)
        save(copy.deepcopy(DEFAULT_STATE))
    with open(PATH, encoding="utf-8") as f:
        s = json.load(f)
    for k, v in DEFAULT_STATE.items():
        s.setdefault(k, copy.deepcopy(v))
    sync_custom_items(s)
    return s

def save(s, path=PATH):
    os.makedirs(os.path.dirname(path) or ".", exist_ok=True)
    tmp = path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(s, f, ensure_ascii=False, indent=1)
    os.replace(tmp, path)

def living(s):
    return {uid: p for uid, p in s.get("players", {}).items() if p.get("alive")}

def max_ap(p):
    ag = p["special"]["AG"]
    base = 5 + ag // 2 + (2 if "szybki" in p.get("perks", []) else 0) + (1 if "czlowiek_akcji" in p.get("perks", []) else 0)
    if "ogluszenie" in p.get("statuses", {}):
        base = max(2, base - 3)
    return base

def initiative(p):
    pe = p["special"]["PE"]
    ag = p["special"]["AG"]
    bonus = (2 if "szybka_reakcja" in p.get("perks", []) else 0) + (2 if "ostroznosc" in p.get("perks", []) else 0)
    return pe * 2 + ag // 2 + p.get("pa_carry", 0) + bonus

def compute_turn_order(s):
    alive = living(s)
    return sorted(alive.keys(), key=lambda u: (initiative(alive[u]), alive[u]["special"]["AG"]), reverse=True)

def make_player(name, special, tagged):
    sp = {k: max(1, min(10, int(special.get(k, 5)))) for k in SPECIAL}
    skills = {}
    for sk, (stat, mult) in SKILLS.items():
        val = 15 + sp[stat] * mult + sp["LK"] // 2
        if sk in tagged:
            val += 20
        skills[sk] = min(95, val)
    hp = 15 + sp["ST"] + sp["EN"] * 2
    return {
        "name": name,
        "alive": True,
        "special": sp,
        "skills": skills,
        "tagged": list(tagged),
        "hp": hp,
        "max_hp": hp,
        "xp": 0,
        "level": 1,
        "points": 0,
        "perks": [],
        "weapon": "pistolet_10mm",
        "armor": "kurtka_skorzana",
        "items": {"kapsle": 50, "stimpak": 2, "bandaz": 1, "pistolet_10mm": 1, "naboje_10mm": 24, "kurtka_skorzana": 1},
        "story": {},
        "statuses": {},
        "known": [],
        "opis": "",
        "ap_spent": 0,
        "pa_carry": 0,
    }

def roll(n, sides):
    return sum(random.randint(1, sides) for _ in range(n))

def level(pct):
    return max(3, min(16, round(3 + (pct / 100) * 13)))

def check(p, skill_val, mod=0):
    if "oslepienie" in p.get("statuses", {}):
        mod -= 25
    target_pct = max(5, min(95, skill_val + mod))
    if GURPS:
        r = roll(3, 6)
        lvl = level(target_pct)
        ok = r <= lvl
        crit_hi = 5 if "wiecej_krytykow" in p.get("perks", []) else 4
        crit = (r <= crit_hi or r <= lvl - 10) if ok else (r >= 17 or r >= lvl + 10)
        return ok, crit, f"3k6={r} vs {lvl}"
    r = random.randint(1, 100)
    ok = r <= target_pct
    crit = (r <= max(1, target_pct // 10)) if ok else (r >= max(96, 100 - (100 - target_pct) // 10))
    return ok, crit, f"k100={r} vs {target_pct}%"

def format_statuses(p):
    st = p.get("statuses", {})
    if not st:
        return "zdrowy"
    return ", ".join(f"{STATUSES[k]['ikona']} {STATUSES[k]['nazwa']} ({v}t)" for k, v in st.items() if k in STATUSES)

def add_status(p, st, dur=3):
    if st not in STATUSES:
        return False
    cur = p.setdefault("statuses", {}).get(st, 0)
    p["statuses"][st] = max(cur, dur)
    return True

def remove_status(p, st):
    return p.setdefault("statuses", {}).pop(st, None) is not None

def tick_statuses(p, log):
    st = p.get("statuses", {})
    for k in list(st.keys()):
        info = STATUSES.get(k)
        if not info:
            st.pop(k, None)
            continue
        if info["dot"] > 0 and p["alive"]:
            dot = info["dot"]
            if k == "zatrucie" and "odpornosc_jad" in p.get("perks", []):
                dot = max(1, dot - 2)
            elif k == "napromieniowanie" and "odpornosc_rad" in p.get("perks", []):
                dot = max(1, dot - 1)
            p["hp"] = max(0, p["hp"] - dot)
            log.append(f"{info['ikona']} {p['name']} traci -{dot} HP od: {info['nazwa']} (zostaje {p['hp']})")
            if p["hp"] == 0:
                p["alive"] = False
                log.append(f"☠️ {p['name']} umiera od ran/zatrucia.")
        st[k] -= 1
        if st[k] <= 0:
            st.pop(k, None)
            if p["alive"]:
                log.append(f"✨ {p['name']}: ustępuje stan {info['nazwa']}.")

def use_medical(p, item):
    if item not in MEDICAL or p["items"].get(item, 0) < 1:
        return None
    kind, val = MEDICAL[item]
    if kind == "hp":
        if p["hp"] >= p["max_hp"]:
            return None
        bonus = (4 if "szybkie_leczenie" in p.get("perks", []) else 0) + (6 if "uzdrowiciel" in p.get("perks", []) else 0)
        healed = min(val + bonus, p["max_hp"] - p["hp"])
        p["hp"] += healed
        remove_item(p, item, 1)
        if item == "nuka_cola":
            give_item(p, "kapsle", 1)
            return f"odzyskuje +{healed} HP ({p['hp']}/{p['max_hp']}) i chowa +1 kapsel"
        return f"odzyskuje +{healed} HP ({p['hp']}/{p['max_hp']})"
    if kind == "status":
        if not remove_status(p, val):
            return None
        remove_item(p, item, 1)
        return f"leczy stan: {STATUSES[val]['nazwa']}"
    return None

def fix_equipped(p):
    if p.get("weapon") != "piesci" and p["items"].get(p.get("weapon"), 0) < 1:
        p["weapon"] = "piesci"
    if p.get("armor") and p["items"].get(p["armor"], 0) < 1:
        p["armor"] = None

def give_item(p, item, qty=1):
    if item in ITEMS or item in PRICES or item in WEAPONS or item in ARMOR or item in MEDICAL or item == "kapsle" or item.startswith(("naboje_", "srut_", "ogniwo")):
        p["items"][item] = p["items"].get(item, 0) + qty
    else:
        p.setdefault("story", {})[item] = p.get("story", {}).get(item, 0) + qty

def remove_item(p, item, qty=1):
    if p["items"].get(item, 0) > 0:
        taken = min(qty, p["items"][item])
        p["items"][item] -= taken
        if p["items"][item] <= 0:
            p["items"].pop(item, None)
        fix_equipped(p)
        return taken
    story = p.get("story", {})
    if story.get(item, 0) > 0:
        taken = min(qty, story[item])
        story[item] -= taken
        if story[item] <= 0:
            story.pop(item, None)
        return taken
    return 0

def _safe_int(val, default=0, lo=None, hi=None):
    if isinstance(val, bool) or val is None:
        n = default
    elif isinstance(val, (int, float)):
        n = int(val)
    else:
        m = re.search(r"-?\d+", str(val))
        n = int(m.group(0)) if m else default
    if n is None:
        return None
    if lo is not None:
        n = max(lo, n)
    if hi is not None:
        n = min(hi, n)
    return n

def _apply_item_def(k, v):
    ITEMS[k] = v
    if v.get("opis"):
        ITEM_DESC[k] = str(v["opis"]).strip()
    price = _safe_int(v.get("cena"), 0, 0)
    if price > 0 and k != "kapsle":
        PRICES[k] = price
    if v.get("unikat"):
        UNIQUE_ITEMS.add(k)
    typ = v.get("typ")
    if typ == "bron" and v.get("umiejetnosc") in SKILLS:
        WEAPONS[k] = (
            v["umiejetnosc"],
            _safe_int(v.get("kosci"), 2, 1, 6),
            _safe_int(v.get("mod"), 0, -2, 5),
            _safe_int(v.get("koszt_pa"), 4, 2, 8),
            v.get("stan") if v.get("stan") in STATUSES else "krwawienie",
            v.get("amunicja"),
        )
    elif typ == "pancerz":
        ARMOR[k] = _safe_int(v.get("redukcja"), 2, 1, 10)
    elif typ == "medykament" and v.get("efekt") in ("hp", "status"):
        MEDICAL[k] = (v["efekt"], v.get("wartosc"))

def reset_custom_items():
    base = load_items()
    ITEMS.clear(); ITEMS.update(base)
    WEAPONS.clear(); ARMOR.clear(); MEDICAL.clear()
    PRICES.clear(); ITEM_DESC.clear(); UNIQUE_ITEMS.clear()
    for k, v in base.items():
        _apply_item_def(k, v)

def sync_custom_items(s):
    for k, v in (s.get("custom") or {}).items():
        if isinstance(v, dict):
            _apply_item_def(_norm_item_key(k), v)

def create_item(s, l):
    raw = str(l.get("przedmiot") or "").strip()
    if not raw:
        return ""
    key = _norm_item_key(raw)
    if key in ITEMS:
        return key
    typ = str(l.get("typ") or "").strip().lower()
    opis = str(l.get("opis") or "").strip()
    if not typ and not opis:
        return raw
    entry = {
        "nazwa": raw.replace("_", " ").capitalize(),
        "typ": typ or "inne",
        "cena": _safe_int(l.get("cena"), 0, 0, 5000),
        "opis": opis[:300] or "Niezwykły przedmiot znaleziony na pustkowiach.",
    }
    if l.get("unikat") or l.get("klasa") == "unikat":
        entry["unikat"] = True
    if entry["typ"] == "bron":
        entry["umiejetnosc"] = l.get("umiejetnosc") if l.get("umiejetnosc") in SKILLS else "bron_lekka"
        entry["kosci"] = _safe_int(l.get("kosci"), 2, 1, 6)
        entry["mod"] = _safe_int(l.get("mod"), 1, -2, 5)
        entry["koszt_pa"] = _safe_int(l.get("koszt_pa"), 4, 2, 8)
        entry["stan"] = l.get("stan") if l.get("stan") in STATUSES else "krwawienie"
        ammo_raw = l.get("amunicja")
        entry["amunicja"] = _norm_item_key(ammo_raw) if ammo_raw else None
    elif entry["typ"] == "pancerz":
        entry["redukcja"] = _safe_int(l.get("redukcja"), 2, 1, 10)
    elif entry["typ"] == "medykament":
        ef = l.get("efekt") if l.get("efekt") in ("hp", "status") else "hp"
        entry["efekt"] = ef
        if ef == "hp":
            entry["wartosc"] = _safe_int(l.get("wartosc"), 15, 1, 100)
        else:
            st_val = str(l.get("wartosc") or "").strip().lower()
            entry["wartosc"] = st_val if st_val in STATUSES else "krwawienie"
    s.setdefault("custom", {})[key] = entry
    _apply_item_def(key, entry)
    return key

def give_xp(p, amount, log):
    if "pojetny_uczen" in p.get("perks", []):
        amount = int(round(amount * 1.1))
    p["xp"] = p.get("xp", 0) + amount
    while p["xp"] >= p["level"] * 500:
        p["xp"] -= p["level"] * 500
        p["level"] += 1
        pts = 15 + (2 if "wyksztalcony" in p.get("perks", []) else 0)
        hp_gain = 3 + (4 if "dlugowieczny" in p.get("perks", []) else 0)
        p["points"] += pts
        p["max_hp"] += hp_gain
        p["hp"] = min(p["max_hp"], p["hp"] + hp_gain)
        log.append(f"⭐ {p['name']} awansuje na poziom {p['level']}! (+{pts} pkt umiejętności, +{hp_gain} HP)")
        if p["level"] % 3 == 0 and len(p.get("perks", [])) < p["level"] // 3:
            avail = [k for k in PERKS if can_take_perk(p, k)]
            sample = ", ".join(avail[:12]) + ("..." if len(avail) > 12 else "")
            log.append(f"🎁 {p['name']} odblokowuje nowy perk! Użyj /perk (dostępnych: {len(avail)}, np. {sample}).")

def add_perk(p, name):
    if not can_take_perk(p, name):
        return False
    p.setdefault("perks", []).append(name)
    sk = p.setdefault("skills", {})
    def _boost(k, amt):
        if k in sk:
            sk[k] = min(95, sk[k] + amt)
    if name == "zywotny":
        p["max_hp"] += 8
        p["hp"] += 8
    elif name == "hazardzista":
        _boost("hazard", 20)
    elif name == "duch":
        _boost("skradanie", 15)
    elif name == "nieszkodliwy":
        _boost("kradziez", 20)
    elif name == "lekki_krok":
        _boost("pulapki", 15)
    elif name == "zywa_anatomia":
        _boost("medycyna", 10)
    elif name == "mistrz_zlodziei":
        _boost("wytrychy", 15); _boost("kradziez", 15)
    elif name == "medyk":
        _boost("pierwsza_pomoc", 10); _boost("medycyna", 10)
    elif name == "zlota_raczka":
        _boost("nauka", 10); _boost("naprawa", 10)
    elif name == "negocjator":
        _boost("handel", 10); _boost("retoryka", 10)
    elif name == "sprzedawca":
        _boost("handel", 20)
    elif name == "mowca":
        _boost("retoryka", 20)
    elif name == "przetrwaniec":
        _boost("przetrwanie", 20)
    elif name == "zlodziej":
        for k in ("skradanie", "wytrychy", "kradziez", "pulapki"):
            _boost(k, 10)
    elif name == "tu_i_teraz":
        p["level"] += 1
        pts = 15 + (2 if "wyksztalcony" in p.get("perks", []) else 0)
        hp_gain = 3 + (4 if "dlugowieczny" in p.get("perks", []) else 0)
        p["points"] += pts
        p["max_hp"] += hp_gain
        p["hp"] = min(p["max_hp"], p["hp"] + hp_gain)
    return True

def tick_enemy_statuses(s, log):
    est_all = s.get("enemy_statuses", {})
    for ename in list(est_all.keys()):
        if ename not in s["enemies"]:
            est_all.pop(ename, None)
            continue
        st = est_all[ename]
        for k in list(st.keys()):
            info = STATUSES.get(k)
            if not info:
                st.pop(k, None)
                continue
            if info["dot"] > 0 and ename in s["enemies"]:
                s["enemies"][ename] = max(0, s["enemies"][ename] - info["dot"])
                log.append(f"{info['ikona']} {ename} traci -{info['dot']} HP od: {info['nazwa']} (zostaje {s['enemies'][ename]} HP)")
                if s["enemies"][ename] == 0:
                    s["enemies"].pop(ename, None)
                    est_all.pop(ename, None)
                    xp_gain = s.get("xp_value", {}).pop(ename, 50)
                    log.append(f"☠️ {ename} wyeliminowany przez {info['nazwa']}! (+{xp_gain} XP dla drużyny)")
                    for ally in living(s).values():
                        give_xp(ally, xp_gain, log)
                    break
            st[k] -= 1
            if st[k] <= 0:
                st.pop(k, None)
                if ename in s["enemies"]:
                    log.append(f"✨ {ename}: ustępuje stan {info['nazwa']}.")
        if ename in est_all and not est_all[ename]:
            est_all.pop(ename, None)

def attack(s, p, w, target, mod, log, in_action=False, killed_this_turn=None):
    sk, dice, bonus, ap_cost, st_chance, ammo = WEAPONS[w]
    perks = p.get("perks", [])
    if sk in ("walka_wrecz", "bron_biala") and "szybka_piesc" in perks:
        ap_cost = max(2, ap_cost - 1)
    elif sk in ("bron_lekka", "bron_ciezka", "bron_energetyczna") and "szybkostrzelnosc" in perks:
        ap_cost = max(2, ap_cost - 1)
    if "snajper" in p.get("perks", []) and sk in ("bron_lekka", "bron_ciezka", "bron_energetyczna"):
        mod += 10
    if in_action and p.get("ap_spent", 0) > 0 and p["ap_spent"] + ap_cost > max_ap(p):
        log.append(f"⏳ {p['name']}: za mało PA na kolejny atak `{w}` (wymaga {ap_cost} PA).")
        return
    if ammo:
        if p["items"].get(ammo, 0) < 1:
            log.append(f"{p['name']}: brak amunicji ({ammo}) do {w}!")
            return
        remove_item(p, ammo, 1)
    if sk == "rzucanie" and not ammo:
        remove_item(p, w, 1)
        fix_equipped(p)
    p["ap_spent"] = p.get("ap_spent", 0) + ap_cost
    ok, crit, shown = check(p, p["skills"][sk], mod)
    if not ok:
        miss_txt = " [KRYTYCZNA PORAŻKA!]" if crit else ""
        log.append(f"{p['name']} pudłuje ({w}, {shown}){miss_txt} w: {target}")
        return
    dmg = roll(dice, 6) + bonus
    if sk in ("walka_wrecz", "bron_biala"):
        if "silny_cios" in perks: dmg += 2
        if "adrenalina" in perks and p["hp"] * 2 < p["max_hp"]: dmg += 2
        if "cicha_smierc" in perks: dmg = int(dmg * 1.5)
    elif sk in ("bron_lekka", "bron_ciezka", "bron_energetyczna"):
        if "bystre_oko" in perks: dmg += 2
    elif sk == "rzucanie" and "saper" in perks:
        dmg += 3
    if w in ("miotacz_ognia", "koktajl_molotowa") and "piroman" in perks:
        dmg += 4
    if "zywa_anatomia" in perks:
        dmg += 3
    if crit:
        mult = 2.0 if "lepsze_krytyki" in perks else 1.5
        dmg = int(dmg * mult)
    s["enemies"][target] = max(0, s["enemies"][target] - dmg)
    crit_txt = " [KRYTYK!]" if crit else ""
    log.append(f"💥 {p['name']} trafia {target} ({w}, {shown}){crit_txt} za {dmg} obr. (zostaje {s['enemies'][target]} HP)")
    if s["enemies"][target] == 0:
        s["enemies"].pop(target, None)
        s.get("enemy_statuses", {}).pop(target, None)
        if killed_this_turn is not None:
            killed_this_turn.add(target)
        xp_gain = s.get("xp_value", {}).pop(target, 50)
        log.append(f"☠️ {target} wyeliminowany! (+{xp_gain} XP dla drużyny)")
        for ally in living(s).values():
            give_xp(ally, xp_gain, log)
    elif st_chance in STATUSES and (crit or random.random() < 0.30):
        est = s.setdefault("enemy_statuses", {}).setdefault(target, {})
        est[st_chance] = max(est.get(st_chance, 0), 3)
        st_info = STATUSES[st_chance]
        log.append(f"{st_info['ikona']} {target} otrzymuje stan: {st_info['nazwa']}!")

def _norm_item_key(raw):
    t = unicodedata.normalize("NFKD", str(raw).lower().strip()).encode("ascii", "ignore").decode("ascii")
    t = re.sub(r"[^a-z0-9]+", "_", t).strip("_")
    aliases = {"srut": "srut_12", "pudelko_srutu": "srut_12", "paczka_srutu": "srut_12", "naboje_srut": "srut_12", "nozyk": "noz"}
    return aliases.get(t, t)

def trade(p, item, qty, buy, custom_total=None, price_mod=None):
    item = _norm_item_key(item)
    if item not in PRICES:
        return False
    price = PRICES[item]
    if buy:
        base_cost = max(0, int(custom_total)) if custom_total is not None else price * qty
        if price_mod is None:
            cost = int(base_cost * 0.75) if "mistrz_handlu" in p.get("perks", []) else base_cost
        else:
            cost = max(1, round(base_cost * price_mod)) if base_cost > 0 else 0
        if p["items"].get("kapsle", 0) < cost:
            return False
        p["items"]["kapsle"] = p["items"].get("kapsle", 0) - cost
        if p["items"]["kapsle"] <= 0:
            p["items"].pop("kapsle", None)
        give_item(p, item, qty)
        return True
    if p["items"].get(item, 0) < qty:
        return False
    remove_item(p, item, qty)
    gain = max(0, int(custom_total)) if custom_total is not None else (price * qty) // 2
    p["items"]["kapsle"] = p["items"].get("kapsle", 0) + gain
    return True

def get_traders(s):
    ts = s.get("traders")
    if isinstance(ts, list) and ts:
        return ts
    t = s.get("trader")
    return [t] if isinstance(t, dict) and t.get("nazwa") else []

def set_trader(s, data):
    items = data if isinstance(data, list) else ([data] if isinstance(data, dict) else [])
    valid = []
    for d in items:
        if not isinstance(d, dict) or not d.get("nazwa"):
            continue
        goods = list(dict.fromkeys(_norm_item_key(x) for x in d.get("towary", []) if _norm_item_key(x) in PRICES and _norm_item_key(x) not in UNIQUE_ITEMS))
        if goods:
            valid.append({"nazwa": str(d["nazwa"])[:40], "towary": goods})
    s["traders"] = valid
    s["trader"] = valid[0] if valid else None

def remember(s, facts):
    added = False
    for f in facts:
        f = str(f).strip()[:200]
        if f and f not in s["chronicle"] and len(s["chronicle"]) < 100:
            s["chronicle"].append(f)
            added = True
    return added

def award(s, goal, extra):
    if not goal or not isinstance(goal, dict):
        return
    desc = str(goal.get("opis") or "").strip()
    if not desc or desc in s.get("achieved", []):
        return
    s.setdefault("achieved", []).append(desc)
    w = {"male": 100, "srednie": 250, "duze": 500}.get(goal.get("waga"), 150)
    extra.append(f"🎯 Cel osiągnięty: {desc} (+{w} XP)")
    for p in living(s).values():
        give_xp(p, w, extra)

def earned_secrets(s, secrets, log=None):
    if not isinstance(secrets, dict):
        return {}
    valid = {p["name"] for p in living(s).values()}
    return {k: str(v)[:1800] for k, v in secrets.items() if k in valid and v}

def card(p):
    sp = " ".join(f"{k}:{p['special'][k]}" for k in SPECIAL)
    carry = p.get("pa_carry", 0)
    ini_txt = f"{initiative(p)} (+{carry} PA)" if carry else f"{initiative(p)}"
    items = ", ".join(f"{k} x{v}" for k, v in {**p["items"], **p.get("story", {})}.items() if v) or "brak"
    sk = ", ".join(f"{k}:{v}%" for k, v in sorted(p["skills"].items()) if v >= 30 or k in p.get("tagged", []))
    perks = ", ".join(p.get("perks", [])) or "brak"
    return (
        f"**{p['name']}** (Poz. {p['level']}, XP: {p['xp']}/{p['level']*500}, Wolne pkt: {p['points']})\n"
        f"HP: {p['hp']}/{p['max_hp']} | PA: {max_ap(p)} | Inicjatywa: {ini_txt} | Stan: {format_statuses(p)}\n"
        f"SPECIAL: {sp}\n"
        f"Broń: `{p['weapon']}` | Pancerz: `{p['armor'] or 'brak'}` | Perki: {perks}\n"
        f"Ekwipunek: {items}\n"
        f"Kluczowe umiejętności: {sk}"
    )

def resolve_rolls(s, plan):
    log = []
    for e in plan.get("nowi_wrogowie", [])[:6]:
        name = str(e.get("nazwa") or "").strip()
        if not name:
            continue
        hp = _safe_int(e.get("hp"), 15, 1, 200)
        s["enemies"][name] = hp
        s["xp_value"][name] = hp * 5
        log.append(f"Pojawia się: {name}")

    ids = {p["name"]: i for i, p in living(s).items() if i in s["actions"]}
    turns, seen_tests, p_tests, hit = [], set(), {}, set()

    for t in plan.get("testy", []):
        n = t.get("gracz")
        if n not in ids:
            continue
        t_key = (n, t.get("umiejetnosc"), _norm_item_key(t.get("bron") or ""), str(t.get("cel") or ""))
        if t_key in seen_tests or p_tests.get(n, 0) >= 2:
            continue
        seen_tests.add(t_key)
        p_tests[n] = p_tests.get(n, 0) + 1
        p = s["players"][ids[n]]
        turns.append((initiative(p), 1, random.random(), "gracz", t))

    for z in plan.get("zagrozenia", []):
        key = (z.get("nazwa"), z.get("cel"))
        if z.get("cel") in ids and key not in hit:
            hit.add(key)
            turns.append((_safe_int(z.get("inicjatywa"), 8, 0, 50), 0, random.random(), "wrog", z))

    in_action = s.get("mode") == "akcja" or bool(s["enemies"]) or bool(plan.get("tryb_akcji"))
    peace_achieved = False
    peace_maker = None
    killed_this_turn = set()
    combat_skills = ("bron_lekka", "bron_ciezka", "bron_energetyczna", "walka_wrecz", "bron_biala", "rzucanie")

    for *_, kind, t in sorted(turns, key=lambda x: x[:3], reverse=True):
        if kind == "gracz":
            p = s["players"][ids[t["gracz"]]]
            if not p["alive"]:
                continue
            mod = _safe_int(t.get("modyfikator"), 0, -60, 40)
            skill = t.get("umiejetnosc")
            raw_w = t.get("bron")
            w = _norm_item_key(raw_w) if raw_w else None
            cel = str(t.get("cel") or "").strip() or None
            if cel and cel not in s["enemies"]:
                matched = next((en for en in s["enemies"] if en.lower() == cel.lower()), None)
                if matched:
                    cel = matched
            if skill in combat_skills and (not w or w not in WEAPONS) and cel:
                eq_w = p.get("weapon", "piesci")
                if eq_w in WEAPONS:
                    w = eq_w

            is_attack = (w in WEAPONS and cel in s["enemies"]) or (bool(cel) and (skill in combat_skills or w in WEAPONS))

            if peace_achieved and is_attack:
                p["pa_carry"] = min(6, p.get("pa_carry", 0) + 3)
                log.append(f"🎯 {p['name']} wstrzymuje ogień po udanych negocjacjach ({peace_maker}) i ubezpiecza cel na muszce (+3 Ini w nast. turze).")
                continue

            if is_attack:
                if cel not in s["enemies"]:
                    if cel in killed_this_turn:
                        log.append(f"💀 {p['name']} nie strzela — {cel} został już wcześniej wyeliminowany.")
                    else:
                        log.append(f"⚠️ {p['name']}: nie znaleziono celu '{cel}' na liście wrogów.")
                    continue
                if w not in WEAPONS:
                    log.append(f"⚠️ {p['name']}: nierozpoznana broń '{raw_w}'.")
                    continue
                if w != "piesci" and p["items"].get(w, 0) < 1:
                    log.append(f"{p['name']} nie ma: {w}")
                    continue
                attack(s, p, w, cel, mod, log, in_action=in_action, killed_this_turn=killed_this_turn)
            elif skill in SKILLS:
                if skill == "wytrychy":
                    has_picks = (p.get("items", {}).get("wytrychy", 0) + p.get("story", {}).get("wytrychy", 0)) >= 1
                    has_pins = (p.get("items", {}).get("spinki_do_wlosow", 0) + p.get("story", {}).get("spinki_do_wlosow", 0)) >= 1
                    if not has_picks and not has_pins:
                        ok, crit, shown = False, False, "brak wytrychów (i spinek do włosów) w ekwipunku"
                    else:
                        used_pin = not has_picks and has_pins
                        ok, crit, shown = check(p, p["skills"][skill], mod + (-15 if used_pin else 0))
                        if used_pin:
                            shown += " (spinka -15%)"
                        if not ok and crit:
                            if used_pin:
                                remove_item(p, "spinki_do_wlosow", 1)
                                shown += " — spinka się złamała!"
                            else:
                                remove_item(p, "wytrychy", 1)
                                shown += " — wytrych się złamał!"
                else:
                    ok, crit, shown = check(p, p["skills"][skill], mod)
                if ok:
                    result = "krytyczny sukces" if crit else "sukces"
                else:
                    result = "krytyczna porażka" if crit else "porażka"
                log.append(f"{p['name']}, {skill}: {shown} → {result}")
                if ok and skill in ("retoryka", "handel"):
                    peace_achieved = True
                    peace_maker = p["name"]
        else:
            p = s["players"][ids[t["cel"]]]
            enemy_name = str(t.get("nazwa") or "Wróg")
            if not p["alive"]:
                continue
            if t.get("wrog") and enemy_name not in s["enemies"]:
                log.append(f"💀 {enemy_name} pada martwy, zanim zdąży zaatakować!")
                continue
            if peace_achieved:
                log.append(f"✋ {enemy_name} wstrzymuje atak po udanych negocjacjach ({peace_maker}).")
                continue

            chance = _safe_int(t.get("szansa"), 40, 5, 90)
            e_st = s.get("enemy_statuses", {}).get(enemy_name, {})
            if "ogluszenie" in e_st:
                chance -= 15
            if "oslepienie" in e_st:
                chance -= 25
            if "unik" in p.get("perks", []):
                chance -= 10
            chance = max(5, min(90, chance))
            if (roll(3, 6) <= level(chance)) if GURPS else random.randint(1, 100) <= chance:
                dmg = roll(_safe_int(t.get("kosci"), 1, 1, 4), 6)
                red = ARMOR.get(p["armor"], 0) + int("twardziel" in p["perks"]) + int("pancerz_skory" in p["perks"])
                dmg = max(1, dmg - red)
                p["hp"] = max(0, p["hp"] - dmg)
                log.append(f"{enemy_name} rani: {p['name']} -{dmg} HP (zostaje {p['hp']})")
                inflict = t.get("naklada_stan")
                if inflict in STATUSES and p["alive"] and add_status(p, inflict, 3):
                    log.append(f"{STATUSES[inflict]['ikona']} {p['name']} otrzymuje stan: {STATUSES[inflict]['nazwa']}!")
                if not p["hp"]:
                    p["alive"] = False
                    log.append(f"☠️ {p['name']} ginie na stałe.")

    # Niezawodne leczenie siebie lub towarzysza z ekwipunku (bez rzutów na pierwszą pomoc)
    name_to_uid = {p["name"]: i for i, p in living(s).items()}
    for med in plan.get("leczenie_sojusznika", [])[:6]:
        giver_uid = name_to_uid.get(med.get("kto"))
        recv_uid = name_to_uid.get(med.get("komu")) or giver_uid
        item = _norm_item_key(med.get("przedmiot") or "")
        if not giver_uid or not recv_uid or item not in MEDICAL:
            continue
        giver, recv = s["players"][giver_uid], s["players"][recv_uid]
        if giver["items"].get(item, 0) < 1:
            log.append(f"💉 {giver['name']} nie ma w ekwipunku: {item}.")
            continue
        if in_action:
            if giver.get("ap_spent", 0) + 3 > max_ap(giver):
                log.append(f"💉 {giver['name']}: za mało PA na podanie {item} (wymaga 3 PA).")
                continue
            giver["ap_spent"] = giver.get("ap_spent", 0) + 3
        if giver_uid != recv_uid:
            giver["items"][item] -= 1
            if giver["items"][item] <= 0:
                giver["items"].pop(item, None)
            recv["items"][item] = recv["items"].get(item, 0) + 1
        res = use_medical(recv, item)
        if res:
            who = "sobie" if giver_uid == recv_uid else f"graczowi {recv['name']}"
            log.append(f"💉 {giver['name']} aplikuje {item} ({who}) → {recv['name']} {res}")
        else:
            if giver_uid != recv_uid:
                recv["items"][item] -= 1
                if recv["items"][item] <= 0:
                    recv["items"].pop(item, None)
                giver["items"][item] = giver["items"].get(item, 0) + 1
            if in_action:
                giver["ap_spent"] = max(0, giver.get("ap_spent", 0) - 3)
            log.append(f"💉 {recv['name']} nie potrzebuje teraz środka: {item}.")

    # Leczenie fabularne przez NPC-a / odpoczynek / lekarza
    for heal in plan.get("leczenie_npc", [])[:6]:
        uid = name_to_uid.get(heal.get("gracz"))
        if not uid:
            continue
        p = s["players"][uid]
        if not p["alive"] or p["hp"] >= p["max_hp"]:
            continue
        raw_hp = heal.get("hp")
        amount = _safe_int(raw_hp, p["max_hp"], 1, 100) if raw_hp is not None else p["max_hp"]
        healed = min(amount, p["max_hp"] - p["hp"])
        p["hp"] += healed
        log.append(f"🩹 {p['name']} zostaje uleczony przez NPC/odpoczynek (+{healed} HP, teraz {p['hp']}/{p['max_hp']}).")

    # Zdejmowanie i nakładanie stanów z decyzji MG
    for rem in plan.get("usun_stany", []):
        uid = name_to_uid.get(rem.get("gracz"))
        st = rem.get("stan")
        if uid and st in STATUSES and remove_status(s["players"][uid], st):
            log.append(f"🩹 {rem['gracz']}: usunięto stan {STATUSES[st]['nazwa']}.")

    for ns in plan.get("nowe_stany", []):
        uid = name_to_uid.get(ns.get("gracz"))
        st = ns.get("stan")
        dur = _safe_int(ns.get("czas"), 3, 1, 99)
        if uid and st in STATUSES and add_status(s["players"][uid], st, dur):
            log.append(f"{STATUSES[st]['ikona']} {ns['gracz']} wpada w stan: {STATUSES[st]['nazwa']}!")

    # Transakcje handlowe zadeklarowane bezpośrednio w /akcja
    traders = get_traders(s)
    all_goods = {_norm_item_key(x) for t in traders for x in t.get("towary", [])}
    for tr in plan.get("transakcje", [])[:8]:
        n = tr.get("gracz")
        uid = name_to_uid.get(n)
        kind = str(tr.get("typ", "")).lower().strip()
        item = _norm_item_key(tr.get("przedmiot", ""))
        qty = _safe_int(tr.get("ilosc"), 1, 1, 200)
        raw_cost = tr.get("cena")
        custom_cost = _safe_int(raw_cost, None, 0) if raw_cost is not None else None
        if custom_cost is not None and item in PRICES:
            base_total = (PRICES[item] * qty) if kind == "kup" else ((PRICES[item] * qty) // 2)
            if base_total > 0 and not (0.7 * base_total <= custom_cost <= 1.3 * base_total):
                custom_cost = None
        if not uid or not item or kind not in ("kup", "sprzedaj"):
            continue
        p = s["players"][uid]
        if s.get("mode") in ("akcja", "napiecie") or s["enemies"] or not traders:
            log.append(f"🛒 {n}: handel niemożliwy (brak handlarza lub trwa walka).")
            continue
        if kind == "kup":
            if item in UNIQUE_ITEMS:
                log.append(f"🛒 {n}: unikatu `{item}` nie można kupić u handlarza.")
            elif item not in all_goods or item not in PRICES:
                log.append(f"🛒 {n}: żaden z handlarzy nie ma na sprzedaż: {item}.")
            elif trade(p, item, qty, True, custom_total=custom_cost, price_mod=get_price_modifier(s, p)[0]):
                _mod, _ = get_price_modifier(s, p)
                _base = custom_cost if custom_cost is not None else PRICES[item] * qty
                cost = max(1, round(_base * _mod)) if _base > 0 else 0
                log.append(f"🛒 {n} kupuje: {item} x{qty} (-{cost} kapsli, zostało {p['items'].get('kapsle', 0)})")
            else:
                need = custom_cost if custom_cost is not None else PRICES.get(item, 0) * qty
                log.append(f"🛒 {n}: za mało kapsli na {item} x{qty} (koszt: {need}).")
        else:
            if trade(p, item, qty, False, custom_total=custom_cost):
                gain = custom_cost if custom_cost is not None else (PRICES[item] * qty) // 2
                log.append(f"🛒 {n} sprzedaje: {item} x{qty} (+{gain} kapsli, ma {p['items'].get('kapsle', 0)})")
            else:
                log.append(f"🛒 {n}: nie może sprzedać {item} x{qty} (brak towaru lub handlarz nie skupuje).")

    # Przekazywanie przedmiotów (items + story) i kapsli między graczami
    for gv in plan.get("przekazania", [])[:10]:
        g_uid = name_to_uid.get(gv.get("od"))
        r_uid = name_to_uid.get(gv.get("do"))
        item = _norm_item_key(gv.get("przedmiot", ""))
        qty = _safe_int(gv.get("ilosc"), 1, 1, 5000 if item in ("kapsle", "banknot_rnk") else 500)
        if not g_uid or not r_uid or g_uid == r_uid or not item:
            continue
        gp, rp = s["players"][g_uid], s["players"][r_uid]
        have_items = gp.get("items", {}).get(item, 0)
        have_story = gp.get("story", {}).get(item, 0)
        have = have_items + have_story
        if have <= 0:
            continue
        moved = min(have, qty)
        rem = moved
        if have_items > 0:
            take_i = min(have_items, moved)
            remove_item(gp, item, take_i)
            give_item(rp, item, take_i)
            rem -= take_i
        if rem > 0:
            remove_item(gp, item, rem)
            rp.setdefault("story", {})[item] = rp.get("story", {}).get(item, 0) + rem
        log.append(f"🤝 {gp['name']} przekazuje {rp['name']}: {item} x{moved}")

    # Utrata / oddanie przedmiotów w wyniku fabuły
    for lost in plan.get("utracone_przedmioty", [])[:12]:
        uid = name_to_uid.get(lost.get("gracz"))
        item = _norm_item_key(lost.get("przedmiot", ""))
        qty = _safe_int(lost.get("ilosc"), 1, 1, 10000)
        if not uid or not item:
            continue
        if item == "kapsle":
            have = max(0, int(s["players"][uid].get("items", {}).get("kapsle", 0)))
            if qty > have:
                log.append(f"⚠️ {lost['gracz']}: próba wydania/postawienia {qty} kapsli (ma tylko {have}) — ucięto do {have}.")
                qty = have
            if qty <= 0:
                continue
        taken = remove_item(s["players"][uid], item, qty)
        if taken > 0:
            log.append(f"📦 {lost['gracz']} traci/oddaje: {item} x{taken}")

    # Łupy (najpierw walidacja gracza i unikatów, potem rejestracja customa)
    for l in plan.get("lupy", [])[:8]:
        n = l.get("gracz")
        if n not in ids or not s["players"][ids[n]]["alive"]:
            continue
        p = s["players"][ids[n]]
        raw_name = str(l.get("przedmiot") or "").strip()
        if not raw_name:
            continue
        pre_key = _norm_item_key(raw_name)
        is_uniq = pre_key in UNIQUE_ITEMS or bool(l.get("unikat") or l.get("klasa") == "unikat")
        if is_uniq and anyone_has_item(s, pre_key):
            log.append(f"⚠️ Unikat {pre_key} już istnieje w drużynie — pominięto duplikat.")
            continue
        item = create_item(s, l)
        if not item:
            continue
        is_stack = item in ("kapsle", "banknot_rnk") or ITEMS.get(item, {}).get("typ") in ("amunicja", "waluta")
        max_q = 5000 if is_stack else 100
        qty = 1 if is_uniq else _safe_int(l.get("ilosc"), 1, 1, max_q)
        if item == "kapsle" and "szczesciarz" in p.get("perks", []):
            qty = int(round(qty * 1.25))
        if item == "stimpak":
            qty = min(qty, 3)
        give_item(p, item, qty)
        log.append(f"{n} zdobywa: {item} x{qty}")

    # Rozliczenie DoT na koniec tury (gracze + wrogowie) i przeniesienie niewykorzystanych PA
    tick_enemy_statuses(s, log)
    want_action = (bool(plan.get("tryb_akcji")) or bool(s["enemies"])) and not peace_achieved
    old_mode = s.get("mode", "eksploracja")
    raw_tension = plan.get("tryb_napiecia")
    want_tension = (
        not want_action
        and (
            (peace_achieved and bool(s["enemies"]))
            or (not peace_achieved and (bool(raw_tension) if raw_tension is not None else old_mode == "napiecie"))
        )
    )
    for uid, p in living(s).items():
        tick_statuses(p, log)
        unused_pa = max(0, max_ap(p) - p.get("ap_spent", 0))
        if want_action and uid in s["actions"] and unused_pa > 0:
            p["pa_carry"] = unused_pa
        elif not want_action and not want_tension:
            p["pa_carry"] = 0
        p["ap_spent"] = 0

    # Automatyczne przełączanie trybu Eksploracja <-> Napięcie <-> Akcja
    if want_action and old_mode != "akcja":
        s["mode"] = "akcja"
        s["turn_order"] = compute_turn_order(s)
        order_names = " → ".join(s["players"][u]["name"] for u in s["turn_order"] if u in s["players"])
        log.append(f"⚔️ TRYB AKCJI! Kolejność wg Inicjatywy: {order_names}")
    elif want_tension and old_mode != "napiecie":
        s["mode"] = "napiecie"
        s["turn_order"] = compute_turn_order(s)
        order_names = " → ".join(s["players"][u]["name"] for u in s["turn_order"] if u in s["players"])
        log.append(f"⚠️ STAN NAPIĘCIA! Kolejność działań wg Inicjatywy: {order_names}")
    elif not want_action and not want_tension and old_mode in ("akcja", "napiecie"):
        s["mode"] = "eksploracja"
        s["turn_order"] = []
        log.append("🧭 Napięcie opadło – powrót do trybu EKSPLORACJI.")
    elif s["mode"] in ("akcja", "napiecie"):
        s["turn_order"] = compute_turn_order(s)

    return log


def log_event(s, text):
    """Zapisuje zdarzenie z komendy (np. /daj, /uzyj, /wyposaz), aby MG uwzględnił je w następnej turze."""
    ev = s.setdefault("pending_events", [])
    text = str(text).strip()
    if text:
        ev.append(text)
    if len(ev) > 20:
        del ev[:-20]

def update_quests(s, items):
    """Aktualizuje listę zadań na podstawie JSON-a z narracji i zwraca komunikaty."""
    if not isinstance(items, list) or not items:
        return []
    quests = s.setdefault("quests", [])
    notes = []
    valid_statuses = ("aktywne", "ukonczone", "nieudane")
    for raw in items[:5]:
        if not isinstance(raw, dict):
            continue
        title = str(raw.get("tytul") or "").strip()[:80]
        if not title:
            continue
        status = str(raw.get("status") or "aktywne").strip().lower()
        if status not in valid_statuses:
            status = "aktywne"
        opis = str(raw.get("opis") or "").strip()[:220]
        found = next((q for q in quests if q.get("tytul", "").lower() == title.lower()), None)
        if found:
            old_status = found.get("status")
            found["status"] = status
            if opis:
                found["opis"] = opis
            if old_status != status:
                if status == "ukonczone":
                    notes.append(f"✅ Zadanie ukończone: **{found['tytul']}**")
                elif status == "nieudane":
                    notes.append(f"❌ Zadanie nieudane: **{found['tytul']}**")
                else:
                    notes.append(f"📜 Zadanie wznowione: **{found['tytul']}**")
        else:
            quests.append({"tytul": title, "status": status, "opis": opis})
            if status == "aktywne":
                notes.append(f"📜 Nowe zadanie: **{title}**" + (f" — {opis}" if opis else ""))
            elif status == "ukonczone":
                notes.append(f"✅ Zadanie ukończone: **{title}**")
    if len(quests) > 40:
        active = [q for q in quests if q.get("status") == "aktywne"]
        done = [q for q in quests if q.get("status") != "aktywne"][-max(0, 40 - len(active)):]
        s["quests"] = active + done
    return notes

def rep_label(score):
    s = int(score)
    if s >= 60: return "Bohater"
    if s >= 25: return "Lubiany"
    if s > -25: return "Neutralny"
    if s > -60: return "Nielubiany"
    return "Wróg"

def update_reputation(s, items):
    """Aktualizuje reputację frakcji (delta ograniczona do -25..+25 na turę) i zwraca komunikaty."""
    if not isinstance(items, list) or not items:
        return []
    rep = s.setdefault("reputation", {})
    notes = []
    for raw in items[:4]:
        if not isinstance(raw, dict):
            continue
        name = str(raw.get("frakcja") or "").strip()[:60]
        if not name:
            continue
        delta = _safe_int(raw.get("delta"), 0, -25, 25)
        powod = str(raw.get("powod") or "").strip()[:160]
        if delta == 0 and not powod:
            continue
        key = next((k for k in rep if k.lower() == name.lower()), name)
        entry = rep.get(key) or {"wynik": 0, "opis": ""}
        old_val = int(entry.get("wynik", 0))
        new_val = max(-100, min(100, old_val + delta))
        entry["wynik"] = new_val
        if powod:
            entry["opis"] = powod
        rep[key] = entry
        if delta != 0:
            sign = "+" if delta > 0 else ""
            ico = "📈" if delta > 0 else "📉"
            notes.append(f"{ico} Reputacja **{key}**: `{sign}{delta}` → **{new_val}** ({rep_label(new_val)})" + (f" — {powod}" if powod else ""))
    return notes

def karma_label(score):
    s = int(score)
    if s >= 60: return "Święty"
    if s >= 25: return "Obrońca"
    if s > -25: return "Wędrowiec"
    if s > -60: return "Łajdak"
    return "Plaga Pustkowi"

KARMA_HINTS = {
    "Święty": "ludzie łatwo ci ufają i proszą o pomoc; dranie mogą cię lekceważyć",
    "Obrońca": "wzbudzasz szacunek u zwykłych ludzi i ostrożną sympatię",
    "Wędrowiec": "neutralne wrażenie — nikt nie zakłada z góry, kim jesteś",
    "Łajdak": "strażnicy patrzą podejrzliwie, ale w półświatku łatwiej się dogadać",
    "Plaga Pustkowi": "otwarta niechęć lub strach u cywilów; ryzyko zaczepki łowców nagród",
}

def karma_hint(score):
    return KARMA_HINTS.get(karma_label(score), "")

_KARMA_WHISPERS_UP = [
    "Gdzieś pod żebrami zrobiło się odrobinę lżej.",
    "Pustkowia rzadko pamiętają dobro — ale ty jeszcze pamiętasz.",
    "Na moment poczułeś, że nie jesteś tu tylko kolejną hieną.",
]
_KARMA_WHISPERS_DOWN = [
    "Sumienie milczy. To nawet bardziej niepokojące niż wyrzuty.",
    "W New Reno za takie rzeczy płaci się później — i z odsetkami.",
    "Zrobiłeś, co zrobiłeś. Pustynia nie zapomina.",
]

def get_price_modifier(s, p, trader_faction=None):
    """Zwraca (mnożnik, krótki_opis) dla zakupów. Uwzględnia perk, karmę i opcjonalną reputację."""
    mod = 1.0
    reasons = []
    if "mistrz_handlu" in p.get("perks", []):
        mod *= 0.75
        reasons.append("Mistrz Handlu")

    k = int(p.get("karma", 0))
    if k >= 60:
        mod *= 0.92
        reasons.append("dobra sława")
    elif k <= -60:
        mod *= 1.10
        reasons.append("zła sława")

    if trader_faction:
        rep_entry = (s.get("reputation") or {}).get(trader_faction) or {}
        r = int(rep_entry.get("wynik", 0))
        if r >= 60:
            mod *= 0.85; reasons.append(f"bohater: {trader_faction}")
        elif r >= 25:
            mod *= 0.92; reasons.append(f"znajomy: {trader_faction}")
        elif r <= -60:
            mod *= 1.25; reasons.append(f"wróg: {trader_faction}")
        elif r <= -25:
            mod *= 1.12; reasons.append(f"niechęć: {trader_faction}")

    mod = max(0.65, min(1.40, round(mod, 2)))
    return mod, ", ".join(reasons)

def update_karma(s, items):
    """Aktualizuje prywatną karmę postaci (delta -15..+15). Zwraca {uid: tekst_DM}."""
    if not isinstance(items, dict) or not items:
        return {}
    dms = {}
    players = s.get("players") or {}
    for pname, raw in items.items():
        if not pname:
            continue
        pl = str(pname).strip().lower()
        target = next(((uid, p) for uid, p in players.items() if p.get("name", "").lower() == pl), None)
        if not target:
            continue
        uid, p = target
        if isinstance(raw, dict):
            delta = _safe_int(raw.get("delta"), 0, -15, 15)
            powod = str(raw.get("powod") or "").strip()[:160]
        else:
            delta = _safe_int(raw, 0, -15, 15)
            powod = ""
        if delta == 0:
            continue
        old_val = int(p.get("karma", 0))
        new_val = max(-100, min(100, old_val + delta))
        p["karma"] = new_val
        sign = "+" if delta > 0 else ""
        ico = "✨" if delta > 0 else "🩸"
        whisper = random.choice(_KARMA_WHISPERS_UP if delta > 0 else _KARMA_WHISPERS_DOWN)
        dms[uid] = (
            f"{ico} **Karma:** `{sign}{delta}` → **{new_val:+d}/100** (*{karma_label(new_val)}*)"
            + (f" — {powod}" if powod else "")
            + f"\n_{whisper}_"
        )
    return dms
