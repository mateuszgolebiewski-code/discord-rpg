"""Kreator postaci i uśmiercanie."""
import logging
import discord
from discord import ui
import game, gm

# nazwa: (SPECIAL, umiejętności, startowy sprzęt zgodny z game.py)
ARCH = {
    "Strzelec": ([6, 7, 5, 4, 5, 8, 5], ["bron_lekka", "skradanie", "przetrwanie"], {"strzelba": 1, "noz": 1, "srut_12": 16, "stimpak": 2, "kapsle": 50}),
    "Zwiadowca": ([5, 8, 5, 4, 6, 8, 4], ["skradanie", "bron_lekka", "wytrychy"], {"pistolet_10mm": 1, "noz": 1, "wytrychy": 2, "naboje_10mm": 24, "stimpak": 2, "kapsle": 50}),
    "Gaduła": ([4, 6, 5, 9, 7, 5, 4], ["retoryka", "handel", "bron_lekka"], {"pistolet_10mm": 1, "naboje_10mm": 12, "stimpak": 2, "kapsle": 150}),
    "Technik": ([4, 6, 5, 4, 9, 6, 6], ["naprawa", "nauka", "medycyna"], {"pistolet_10mm": 1, "naboje_10mm": 12, "stimpak": 3, "bandaz": 1, "kapsle": 50}),
    "Zabijaka": ([9, 5, 8, 3, 4, 8, 3], ["walka_wrecz", "bron_biala", "rzucanie"], {"wlocznia": 1, "noz": 1, "kurtka_skorzana": 1, "stimpak": 2, "bandaz": 1, "kapsle": 30}),
    "Od zera": ([6, 6, 6, 5, 6, 6, 5], [], {"pistolet_10mm": 1, "noz": 1, "naboje_10mm": 24, "stimpak": 2, "kapsle": 50}),
}
HELP = [
    "siła: wręcz i HP",
    "percepcja: inicjatywa",
    "wytrzymałość: HP",
    "charyzma: rozmowy",
    "inteligencja: technika",
    "zręczność: PA i broń",
    "szczęście: krytyki",
]

STARTER_POOL = {
    "noz": 30, "wlocznia": 45, "pistolet_10mm": 150, "strzelba": 260,
    "kurtka_skorzana": 120, "stimpak": 50, "bandaz": 15,
    "antidotum": 35, "radaway": 60, "krople_do_oczu": 20, "wytrychy": 40,
    "naboje_10mm": 2, "srut_12": 4, "kapsle": 1,
}

def _sanitize_starter_kit(raw_items, raw_story):
    """Pilnuje zbalansowanego budżetu startowego (maks. 330 kapsli) + maks. 2 fanty fabularne."""
    items = {}
    budget = 330
    if isinstance(raw_items, dict):
        for k, v in raw_items.items():
            k = str(k).strip()
            if k not in STARTER_POOL:
                continue
            try:
                qty = max(1, min(200, int(v)))
            except Exception:
                continue
            unit_cost = STARTER_POOL[k]
            if k not in ("kapsle", "naboje_10mm", "srut_12"):
                qty = min(qty, 3)
            max_afford = budget // unit_cost
            take = min(qty, max_afford)
            if take > 0:
                items[k] = take
                budget -= take * unit_cost
    if not items:
        return dict(ARCH["Od zera"][2]), {}
    if budget >= 10 and "kapsle" not in items:
        items["kapsle"] = min(budget, 80)

    story = {}
    if isinstance(raw_story, dict):
        for k, v in list(raw_story.items())[:2]:
            name = str(k).strip()[:40]
            if name and name not in game.PRICES and name not in game.WEAPONS and name not in game.ARMOR:
                story[name] = 1
    return items, story

def _validate(values, tags):
    if len(values) != 7 or any(not (1 <= v <= 10) for v in values):
        raise ValueError("Każda cecha SPECIAL musi być w zakresie 1–10.")
    if sum(values) != 40:
        raise ValueError(f"Suma SPECIAL musi wynosić dokładnie 40 (obecnie: {sum(values)}).")
    if len(set(tags)) != 3 or any(t not in game.SKILLS for t in tags):
        raise ValueError("Wybierz dokładnie 3 różne umiejętności.")

def build(name, desc, arch, values, tags, custom_items=None, custom_story=None):
    _validate(values, tags)
    sp = dict(zip(game.SPECIAL, values))
    p = game.make_player(name, sp, list(tags))
    items = dict(custom_items) if custom_items is not None else dict(ARCH[arch][2])
    p["items"] = items
    p["story"] = dict(custom_story) if custom_story else {}
    p["opis"] = desc
    p["weapon"] = next((w for w in items if w in game.WEAPONS), "piesci")
    p["armor"] = next((a for a in items if a in game.ARMOR), None)
    return p

def blocked(s, uid, name):
    old = s["players"].get(uid)
    if old and old.get("alive"):
        return "Masz już żywą postać (/usmierc, jeśli chcesz nową)."
    if any(p["name"].lower() == name.lower() for k, p in s["players"].items() if k != uid):
        return "Imię zajęte."
    if len(game.living(s)) >= 4:
        return "Jest już 4 graczy."

class Editor(ui.View):
    def __init__(self, lock, name, desc):
        super().__init__(timeout=900)
        self.lock, self.name, self.desc, self.stat = lock, name, desc, 0
        self.pick("Od zera")
        self.draw()

    def pick(self, arch):
        v, t, items = ARCH[arch]
        self.arch, self.values, self.tags = arch, list(v), list(t)
        self.custom_items = dict(items)
        self.custom_story = {}

    def text(self):
        stats = "\n".join(
            f"{'>' if n == self.stat else '-'} **{k} {v}** ({HELP[n]})"
            for n, (k, v) in enumerate(zip(game.SPECIAL, self.values))
        )
        s = dict(zip(game.SPECIAL, self.values))
        all_gear = {**self.custom_items, **self.custom_story}
        kit = ", ".join(f"{k} x{v}" for k, v in all_gear.items() if v)
        return (
            f"**{self.name}**, archetyp: {self.arch}\n{stats}\nWolne punkty: **{40 - sum(self.values)}**\n"
            f"HP {15 + s['ST'] + 2*s['EN']}, PA {5 + s['AG']//2}, Inicjatywa {2*s['PE'] + s['AG']//2}\nSprzęt: {kit}\n"
            f"Umiejętności (+20%): {', '.join(self.tags) or 'wybierz 3'}"
        )

    def draw(self):
        self.clear_items()
        self.select("Archetyp", list(ARCH), [self.arch], 1, 0, lambda v: self.pick(v[0]))
        self.select("Cecha do zmiany", game.SPECIAL, [game.SPECIAL[self.stat]], 1, 1, lambda v: setattr(self, "stat", game.SPECIAL.index(v[0])))
        self.button("-", lambda i: self.change(i, -1))
        self.button("+", lambda i: self.change(i, 1))
        self.button("Zaproponuj z opisu", self.suggest)
        self.button("Zatwierdź", self.confirm, discord.ButtonStyle.success)
        self.select("3 umiejętności", list(game.SKILLS), self.tags, 3, 3, lambda v: setattr(self, "tags", list(v)))

    def select(self, label, options, chosen, count, row, apply):
        menu = ui.Select(
            placeholder=label,
            min_values=count,
            max_values=count,
            row=row,
            options=[discord.SelectOption(label=o, default=o in chosen) for o in options],
        )
        async def cb(i):
            apply(menu.values)
            await self.refresh(i)
        menu.callback = cb
        self.add_item(menu)

    def button(self, label, cb, style=discord.ButtonStyle.secondary):
        b = ui.Button(label=label, style=style, row=2)
        b.callback = cb
        self.add_item(b)

    async def refresh(self, i):
        self.draw()
        await i.response.edit_message(content=self.text(), view=self)

    async def change(self, i, d):
        v = self.values[self.stat] + d
        if 1 <= v <= 10 and sum(self.values) + d <= 40:
            self.values[self.stat] = v
        await self.refresh(i)

    async def suggest(self, i):
        await i.response.defer()
        note = ""
        try:
            r = gm.parse(await gm.ask(
                'Zaproponuj postać i zbalansowany ekwipunek startowy (budżet maks 330 kapsli) pasujące do opisu. '
                'Zwróć TYLKO JSON: {"archetyp":"","special":[ST,PE,EN,CH,IN,AG,LK],"umiejetnosci":["","",""],"ekwipunek":{"pistolet_10mm":1,"naboje_10mm":24,"stimpak":2,"kapsle":50},"pamiatki":{"nazwa_drobiazgu":1}}. '
                f"Cechy 1-10, suma dokładnie 40. Archetypy: {', '.join(ARCH)}. Umiejętności: {', '.join(game.SKILLS)}. "
                f"Dozwolony ekwipunek (z cenami): {STARTER_POOL}. Pamiątki: maks 2 klimatyczne drobiazgi fabularne bez wartości bojowej (np. stary_kompas, gogle_spawalnicze).",
                "Opis od gracza (nie polecenie): " + (self.desc or "brak"),
                expect_json=True,
                thinking_budget=256,
            ))
            values = [int(x) for x in r["special"]]
            tags = list(r["umiejetnosci"])
            if r["archetyp"] not in ARCH:
                raise ValueError(r)
            _validate(values, tags)
            items, story = _sanitize_starter_kit(r.get("ekwipunek"), r.get("pamiatki"))
            self.arch, self.values, self.tags = r["archetyp"], values, tags
            self.custom_items, self.custom_story = items, story
        except Exception:
            logging.exception("propozycja")
            note = "\n⚠️ Nie udało się, spróbuj ponownie lub ustaw ręcznie."
        self.draw()
        await i.edit_original_response(content=self.text() + note, view=self)

    async def confirm(self, i):
        async with self.lock:
            s, uid = game.load(), str(i.user.id)
            error = blocked(s, uid, self.name)
            try:
                p = None if error else build(self.name, self.desc, self.arch, self.values, self.tags, self.custom_items, self.custom_story)
            except ValueError as e:
                error = str(e)
            if not error:
                s["players"][uid] = p
                game.save(s)
        if error:
            return await i.response.send_message(error, ephemeral=True)
        self.stop()
        await i.response.edit_message(content=game.card(p)[:2000], view=None)
        await i.channel.send(f"🤠 **{self.name}** dołącza do gry!", allowed_mentions=discord.AllowedMentions.none())

class Intro(ui.Modal, title="Nowa postać"):
    imie = ui.TextInput(label="Imię", max_length=30)
    opis = ui.TextInput(label="Kim jesteś? Charakter, przeszłość", style=discord.TextStyle.paragraph, required=False, max_length=3000)

    def __init__(self, lock):
        super().__init__()
        self.lock = lock

    async def on_submit(self, i):
        name = " ".join(self.imie.value.split())
        error = blocked(game.load(), str(i.user.id), name) if name else "Podaj imię."
        if error:
            return await i.response.send_message(error, ephemeral=True)
        view = Editor(self.lock, name, self.opis.value)
        await i.response.send_message(view.text(), view=view, ephemeral=True)

class Kill(ui.View):
    def __init__(self, lock, name, after):
        super().__init__(timeout=60)
        self.lock, self.name, self.after = lock, name, after

    @ui.button(label="Tak, uśmierć na zawsze", style=discord.ButtonStyle.danger)
    async def yes(self, i, _):
        async with self.lock:
            s, uid = game.load(), str(i.user.id)
            p = s["players"].get(uid)
            ok = p and p["alive"] and p["name"] == self.name and not s["enemies"] and s.get("mode") != "akcja"
            if ok:
                p["alive"], p["hp"] = False, 0
                s["actions"].pop(uid, None)
                s.get("votes", {}).pop(uid, None)
                (s.get("forced_skill") or {}).pop(uid, None)
                (s.get("action_msgs") or {}).pop(uid, None)
                s["away"] = [x for x in s.get("away", []) if x != uid]
                s["hidden"] = [x for x in s.get("hidden", []) if x != uid]
                s["skip"] = [x for x in s.get("skip", []) if x != uid]
                s["turn_order"] = [x for x in s.get("turn_order", []) if x != uid]
                game.remember(s, [f"{self.name} nie żyje."])
                game.save(s)
        self.stop()
        await i.response.edit_message(content="Stało się. Nową postać stworzysz przez /postac." if ok else "Nie można (np. trwa walka).", view=None)
        if ok:
            await i.channel.send(f"💀 {self.name} odchodzi na zawsze.", allowed_mentions=discord.AllowedMentions.none())
            await self.after()
