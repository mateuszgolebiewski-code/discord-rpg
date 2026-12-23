import asyncio, copy, json, logging, os, time
import discord
from discord import app_commands
from discord.ext import tasks
from dotenv import load_dotenv
load_dotenv()
import game, gm, creator, turns, bug_fixer

logging.basicConfig(level=logging.INFO)
GUILD = discord.Object(id=int(os.getenv("GUILD_ID", "0")))
HOURS = float(os.getenv("TURN_HOURS", "5"))
VOTE_MINUTES = 30
lock = asyncio.Lock()

class Bot(discord.Client):
    def __init__(self):
        _intents = discord.Intents.default()
        _intents.message_content = True
        super().__init__(intents=_intents)
        self.tree = app_commands.CommandTree(self)
    async def setup_hook(self):
        self.add_view(TurnView())
        self.add_view(WaitView())
        self.add_dynamic_items(VoteButton)
        self.add_view(TurnView(start=True))
        self.tree.copy_global_to(guild=GUILD)
        await self.tree.sync(guild=GUILD)
        deadline.start()

bot = Bot()
cmd = bot.tree.command

SKILLS_SELECT = [
    ("auto", "Automatycznie (MG wybiera)"),
    ("bron_lekka", "Broń lekka"),
    ("bron_ciezka", "Broń ciężka"),
    ("bron_energetyczna", "Broń energetyczna"),
    ("walka_wrecz", "Walka wręcz"),
    ("bron_biala", "Broń biała"),
    ("rzucanie", "Rzucanie"),
    ("pierwsza_pomoc", "Pierwsza pomoc"),
    ("medycyna", "Medycyna"),
    ("skradanie", "Skradanie"),
    ("wytrychy", "Wytrychy"),
    ("kradziez", "Kradzież"),
    ("pulapki", "Pułapki"),
    ("nauka", "Nauka"),
    ("naprawa", "Naprawa"),
    ("retoryka", "Retoryka"),
    ("handel", "Handel"),
    ("hazard", "Hazard"),
    ("przetrwanie", "Przetrwanie"),
]

class ActionModal(discord.ui.Modal):
    def __init__(self, hidden, uid=None):
        s = game.load() if uid else {}
        prev_text = (s.get("actions") or {}).get(str(uid), "") if uid else ""
        prev_skill = (s.get("forced_skill") or {}).get(str(uid), "auto") if uid else "auto"
        if uid and str(uid) in (s.get("actions") or {}):
            hidden = str(uid) in (s.get("hidden") or [])
        super().__init__(title="Edycja akcji" if prev_text else ("Skryta akcja" if hidden else "Akcja"))
        self.tekst = discord.ui.TextInput(
            label="Co robi Twoja postać?",
            style=discord.TextStyle.paragraph,
            max_length=1000,
            default=prev_text[:1000] or None,
        )
        self.umiejetnosc = discord.ui.Select(
            placeholder="Wybierz umiejętność (opcjonalnie)",
            required=False,
            min_values=0,
            max_values=1,
            options=[
                discord.SelectOption(label=lbl, value=val, default=(val == prev_skill))
                for val, lbl in SKILLS_SELECT
            ],
        )
        self.pokaz = discord.ui.Checkbox(default=not hidden)
        self.add_item(self.tekst)
        self.add_item(discord.ui.Label(text="Umiejętność do testu", description="Opcjonalnie wymuś test z konkretnej umiejętności", component=self.umiejetnosc))
        self.add_item(discord.ui.Label(text="Pokaż drużynie", description="Odznacz, aby działać skrycie", component=self.pokaz))

    async def on_submit(self, i):
        chosen = self.umiejetnosc.values[0] if self.umiejetnosc.values else "auto"
        await akcja.callback(i, self.tekst.value, not self.pokaz.value, chosen)

class Button(discord.ui.Button):
    def __init__(self, label, key, row, run, style=discord.ButtonStyle.secondary):
        super().__init__(label=label, custom_id="fallout:" + key, row=row, style=style)
        self.run = run

    async def callback(self, i):
        await self.run(i)

class VoteButton(discord.ui.DynamicItem[discord.ui.Button], template=r"vote:(?P<uid>\d+):(?P<turn>\d+):(?P<n>\d)"):
    def __init__(self, uid, turn, n):
        self.uid, self.turn, self.n = uid, turn, n
        super().__init__(discord.ui.Button(label=str(n + 1), style=discord.ButtonStyle.primary, custom_id=f"vote:{uid}:{turn}:{n}"))

    @classmethod
    async def from_custom_id(cls, i, item, m):
        return cls(m["uid"], int(m["turn"]), int(m["n"]))

    async def callback(self, i):
        await i.response.defer(ephemeral=True)
        async with lock:
            s, me = game.load(), str(i.user.id)
            vote = s.get("votes", {}).get(self.uid)
            if not vote or vote["turn"] != self.turn:
                return await i.followup.send("To głosowanie już się skończyło.", ephemeral=True)
            if me == self.uid or me not in turns.present(s):
                return await i.followup.send("Głosują obecni gracze z żywą postacią.", ephemeral=True)
            vote["voters"][me] = self.n; game.save(s)
            await i.followup.send(f"Twój głos: {self.n + 1}", ephemeral=True)
            if all(k in vote["voters"] for k in turns.present(s) if k != self.uid):
                await close_vote(self.uid)

async def close_vote(uid):
    """Wołać pod lockiem."""
    s = game.load(); vote = s.get("votes", {}).pop(uid, None)
    if not vote: return
    if uid in turns.missing(s):
        s["actions"][uid] = "(wybór drużyny) " + turns.winner(vote)
        ch = await channel_of(s)
        await send(ch, f"🗳️ {s['players'][uid]['name']}: {s['actions'][uid]}")
    game.save(s)
    if not s.get("paused") and turns.ready(s) and not s["votes"]:
        await resolve()

async def start_votes(only_uids=None):
    """Wołać pod lockiem. Proponuje 3 ostrożne akcje dla spóźnionych lub nieobecnych."""
    s = game.load(); s.setdefault("votes", {})
    ch = await channel_of(s)
    away = set(s.get("away", []))
    targets = only_uids if only_uids is not None else turns.missing(s)
    for uid in targets:
        if uid in s["votes"] or uid not in turns.missing(s): continue
        name = s["players"][uid]["name"]
        reason = "jest nieobecny" if uid in away else "milczy"
        try:
            options = gm.parse(await gm.ask(
                'Gracz nie złożył deklaracji. Zwróć TYLKO JSON {"akcje":["","",""]}: 3 krótkie (do 200 znaków) propozycje dla postaci ' + name +
                ", od najostrożniejszej do bardziej aktywnej, ale bez samobójczych szarż, zużywania unikatów i nieodwracalnych decyzji.", gm.context(s, mode="plan"), expect_json=True))["akcje"]
            options = [str(x)[:200] for x in options][:3]
            assert options
        except Exception:
            logging.exception("propozycje"); options = [turns.DEFAULT]
        turn = len(s["history"]) * 1000000 + int(time.time()) % 1000000
        s["votes"][uid] = {"options": options, "voters": {}, "turn": turn}
        s["vote_since"] = time.time(); game.save(s)
        view = discord.ui.View(timeout=None)
        for n in range(len(options)): view.add_item(VoteButton(uid, turn, n))
        await send(ch, f"⏳ {name} {reason}. Głosujcie ({VOTE_MINUTES} min), co robi. Może jeszcze sam wpisać /akcja.\n" +
                   "\n".join(f"**{n+1}.** {o}" for n, o in enumerate(options)), view)

def add_away_buttons(view):
    view.add_item(Button("🚫 Nieobecny", "nieobecny", 2, lambda i: set_away(i, True)))
    view.add_item(Button("✅ Wracam", "wracam", 2, lambda i: set_away(i, False)))

class WaitView(discord.ui.View):
    def __init__(self):
        super().__init__(timeout=None)
        self.add_item(Button("Akcja", "akcja", 0, lambda i: i.response.send_modal(ActionModal(False, i.user.id)), discord.ButtonStyle.primary))
        self.add_item(Button("Nie czekajmy", "nieczekaj", 0, self.skip))
        add_away_buttons(self)

    async def skip(self, i):
        await i.response.defer(ephemeral=True)
        async with lock:
            s, me = game.load(), str(i.user.id)
            here = turns.present(s)
            missing_here = [u for u in here if u not in s["actions"]]
            if me not in here or not s["actions"] or not missing_here or s.get("votes"):
                return await i.followup.send("Teraz nie ma czego pomijać.", ephemeral=True)
            s["skip"] = list({*s.get("skip", []), me}); game.save(s)
            need = len(here) // 2 + 1
            await i.followup.send(f"Zgłoszenia: {len(s['skip'])}/{need}", ephemeral=True)
            if len(s["skip"]) >= need:
                await start_votes()

def help_text(admin):
    cmds = sorted(bot.tree.get_commands(), key=lambda c: c.name)
    mine = [f"`/{c.name}` – {c.description}" for c in cmds if c.default_permissions is None]
    boss = [f"`/{c.name}` – {c.description}" for c in cmds if c.default_permissions is not None]
    return "**Komendy**\n" + "\n".join(mine) + ("\n\n**Admin**\n" + "\n".join(boss) if admin else "")

async def show_help(i):
    text = help_text(i.permissions.administrator)
    await i.response.defer(ephemeral=True)
    for x in range(0, len(text), 1900): await i.followup.send(text[x:x+1900], ephemeral=True)

class TurnView(discord.ui.View):
    def __init__(self, start=False):
        super().__init__(timeout=None)
        primary = discord.ButtonStyle.primary
        self.add_item(Button("Akcja", "akcja", 0, lambda i: i.response.send_modal(ActionModal(False, i.user.id)), primary))
        self.add_item(Button("Skrycie", "skrycie", 0, lambda i: i.response.send_modal(ActionModal(True, i.user.id))))
        add_away_buttons(self)
        self.add_item(Button("Pomoc", "pomoc", 1 if not start else 0, show_help))
        if start:
            self.add_item(Button("Stwórz postać", "postac", 1, lambda i: i.response.send_modal(creator.Intro(lock)), discord.ButtonStyle.success))
            self.add_item(Button("Usuń postać", "usmierc", 1, lambda i: usmierc.callback(i), discord.ButtonStyle.danger))
        else:
            self.add_item(Button("Karta", "karta", 0, lambda i: karta.callback(i)))
            self.add_item(Button("Ekwipunek", "ekwipunek", 0, show_items))
            self.add_item(Button("Status", "status", 1, lambda i: status.callback(i)))
            self.add_item(Button("Stimpak", "stimpak", 1, lambda i: stimpak.callback(i)))
            self.add_item(Button("Sklep", "sklep", 1, lambda i: sklep.callback(i)))

async def show_items(i):
    p = game.load()["players"].get(str(i.user.id))
    if not p: return await i.response.send_message("Brak postaci.", ephemeral=True)
    items = "\n".join(f"{k} x{v}" for k, v in {**p["items"], **p.get("story", {})}.items() if v)
    await i.response.send_message(f"Broń: {p['weapon']}, pancerz: {p['armor'] or 'brak'}\n{items}"[:2000], ephemeral=True)

async def send(channel, text, view=None):
    parts = []
    while len(text) > 1900:
        cut = next((c for c in (text.rfind(sep, 0, 1900) for sep in ("\n\n", "\n", " ")) if c > 500), 1900)
        parts.append(text[:cut]); text = text[cut:].lstrip()
    parts.append(text)
    sent = []
    for n, part in enumerate(parts):
        extra = {"view": view} if view and n == len(parts) - 1 else {}
        sent.append(await channel.send(part, allowed_mentions=discord.AllowedMentions.none(), **extra))
    return sent

async def channel_of(s):
    return bot.get_channel(s["channel"]) or await bot.fetch_channel(s["channel"])

def format_initiative_queue(s):
    """Buduje czytelny pasek kolejności rozliczania wg Inicjatywy."""
    order = s.get("turn_order") or game.compute_turn_order(s)
    away = set(s.get("away", []))
    actions = s.get("actions", {})
    alive = game.living(s)
    items = []
    for uid in order:
        if uid not in alive:
            continue
        p = alive[uid]
        mark = "✅" if uid in actions else ("🚫" if uid in away else "⏳")
        items.append(f"{mark} **{p['name']}** (Ini {game.initiative(p)}, {game.max_ap(p)} PA)")
    return " → ".join(items)

def turn_banner(s):
    """Informuje o trybie gry i kolejności rozliczania wg Inicjatywy."""
    if s.get("mode") == "akcja":
        q = format_initiative_queue(s)
        return f"\n\n⚔️ **TRYB AKCJI** — Piszcie jednocześnie; rozliczenie wg Inicjatywy:\n{q}"
    if s.get("mode") == "napiecie":
        q = format_initiative_queue(s)
        return f"\n\n⚠️ **STAN NAPIĘCIA** — Sytuacja na ostrzu noża! Kolejność wg Inicjatywy (bez PA):\n{q}"
    return "\n\n🧭 **Tryb Eksploracji** — deklarujcie działania w dowolnej kolejności."

async def resolve():
    """Wołać tylko pod lockiem."""
    s = game.load()
    if not s["channel"] or not s["actions"]: return
    ch = await channel_of(s)
    try:
        plan = await gm.plan(s)
        _apply_plan_groups(s, plan)
        new = copy.deepcopy(s)
        log = game.resolve_rolls(new, plan)
        view = copy.deepcopy(new)
        view["players"] = {i: dict(p, alive=p["alive"] or s["players"][i]["alive"]) for i, p in new["players"].items()}
        out = await gm.narrate(view, log, plan.get("hasla"))
        out["sekrety"] = game.earned_secrets(s, out.get("sekrety"), log)
        if out.get("stan_sceny"): new["scene_state"] = [str(x)[:200] for x in out["stan_sceny"][:12]]
        for p in new["players"].values():
            if p["name"] in out["sekrety"]:
                p["known"] = (p.get("known", []) + [out["sekrety"][p["name"]]])[-6:]
        extra = []
        game.award(new, out.get("cel_osiagniety"), extra)
        extra.extend(game.update_quests(new, out.get("zadania")))
        extra.extend(game.update_reputation(new, out.get("zmiana_reputacji")))
        karma_dms = game.update_karma(new, out.get("zmiana_karmy"))
        if extra: out["scena"] += "\n\n" + "\n".join(extra)
        _opps = out.get("okazje_dialogowe")
        if isinstance(_opps, str):
            _opps = [_opps.strip()] if _opps.strip() else []
        elif not isinstance(_opps, list):
            _opps = []
        _opps = [str(x).strip() for x in _opps if str(x).strip()]
        if _opps:
            import random
            out["okazje_dialogowe"] = [] if random.random() > 0.30 else [random.choice(_opps)]
        else:
            out["okazje_dialogowe"] = []
        if out.get("okazje_dialogowe"):
            import re, unicodedata
            def _norm_sk(txt):
                t = unicodedata.normalize("NFKD", txt.lower()).encode("ascii", "ignore").decode("ascii")
                return re.sub(r"[^a-z0-9]+", "_", t).strip("_")
            def _match_player(text, plist):
                tl = text.lower()
                for pl in plist:
                    nm = (pl.get("name") or "").strip()
                    if not nm:
                        continue
                    if nm.lower() in tl:
                        return pl
                    tokens = [tok.strip('„”"\'') for tok in nm.split() if len(tok.strip('„”"\'')) >= 3]
                    if any(re.search(rf"\b{re.escape(tok.lower())}\b", tl) for tok in tokens):
                        return pl
                return None
            formatted_opps = []
            players_list = list(new.get("players", {}).values())
            for item in out["okazje_dialogowe"]:
                matched_p = _match_player(item, players_list)
                def _inject_val(m):
                    open_b, raw_sk, close_b = m.group(1), m.group(2), m.group(3)
                    sk_key = _norm_sk(raw_sk)
                    if sk_key in game.SKILLS:
                        if matched_p:
                            val = matched_p.get("skills", {}).get(sk_key, 0)
                            extra = f" / poz. {game.level(val)}" if getattr(game, "GURPS", False) else ""
                            return f"{open_b}{raw_sk}: {val}%{extra}{close_b}"
                        best = max((pl.get("skills", {}).get(sk_key, 0) for pl in players_list if pl.get("alive")), default=None)
                        if best is not None:
                            return f"{open_b}{raw_sk}: max {best}%{close_b}"
                    return m.group(0)
                enriched = re.sub(r"([\(\[])([^\(\)\[\]]{2,30})([\)\]])", _inject_val, item)
                formatted_opps.append(f"• {enriched}")
            out["scena"] += "\n\n💬 **Okazje w rozmowie:**\n" + "\n".join(formatted_opps)
        game.set_trader(new, out.get("handlarze") if out.get("handlarze") is not None else out.get("handlarz"))
        ts = game.get_traders(new)
        if ts:
            names = ", ".join(t["nazwa"] for t in ts)
            out["scena"] += f"\n\n🛒 Można handlować: {names} (/sklep)"
        new.pop("forced_danger", None)
        new.pop("forced_skill", None)
        new["history"].append({"deklaracje": {s["players"][i]["name"]: a for i, a in s["actions"].items()},
                               "wyniki": log, "scena": out["scena"], "sekrety": out.get("sekrety", {}),
                               "okazje_dialogowe": out.get("okazje_dialogowe") or []})
        game.remember(new, (out.get("kronika") or [])[:3])
        if "archive" not in new:
            new["archive"] = [h["scena"] for h in s["history"] if h.get("scena")]
        said = "; ".join(f"{s['players'][u]['name']}: {a}" for u, a in s["actions"].items() if u not in s.get("hidden", []))
        new["archive"].append(f"Deklaracje: {said}\n{out['scena']}")
        new["actions"], new["action_msgs"], new["since"], new["hidden"] = {}, {}, None, []
        new["pending_events"] = []
        new["votes"], new["skip"] = {}, []
    except Exception:
        import traceback
        tb = traceback.format_exc()
        logging.exception("Błąd tury")
        s["since"] = time.time(); game.save(s)
        await send(ch, "⚠️ MG się zaciął. Deklaracje zachowane, spróbujcie /tura.")
        if bug_fixer.BUG_CHANNEL_ID:
            try:
                bug_ch = bot.get_channel(bug_fixer.BUG_CHANNEL_ID) or await bot.fetch_channel(bug_fixer.BUG_CHANNEL_ID)
                dekl = "; ".join(
                    f"{s['players'][u]['name']}: {a}"
                    for u, a in (s.get("actions") or {}).items()
                    if u in s.get("players", {})
                )
                report = (
                    f"🚨 **Auto-raport: błąd w `resolve()` (`bot.py`)**\n"
                    f"Tryb: `{s.get('mode', 'eksploracja')}` | Wrogowie: `{len(s.get('enemies') or {})}`\n"
                    f"Deklaracje: {dekl[:400] or 'brak'}\n"
                    f"```py\n{tb[-1200:]}\n```"
                )
                await bug_ch.send(report[:1950], allowed_mentions=discord.AllowedMentions.none())
            except Exception:
                logging.exception("Nie udało się wysłać auto-raportu na #bugi")
        return
    game.save(s, game.PATH + ".prev")
    game.save(new)
    banner = turn_banner(new)
    if log:
        mech_lines = []
        for entry in log:
            e = str(entry).strip()
            if not e:
                continue
            if e[0] in ("🎲", "📜", "✅", "❌", "📈", "📉", "⚠️", "💰", "🛒", "💀", "🩸", "🩹", "⭐", "🆙"):
                mech_lines.append(e)
            else:
                mech_lines.append(f"🎲 {e}")
        mech_text = "\n".join(mech_lines)
        if len(mech_text) > 4000:
            mech_text = mech_text[:3997] + "..."
        mech_emb = discord.Embed(
            title="🎲 Mechanika i zmiany",
            description=mech_text,
            color=discord.Color.dark_grey(),
        )
        await send(ch, out["scena"] + banner)
        await ch.send(embed=mech_emb, view=TurnView(), allowed_mentions=discord.AllowedMentions.none())
    else:
        await send(ch, out["scena"] + banner, TurnView())
    for i, p in new["players"].items():
        secret = (out.get("sekrety") or {}).get(p["name"])
        dm_parts = []
        if secret:
            dm_parts.append("🤫 " + secret)
        if karma_dms.get(i):
            dm_parts.append(karma_dms[i])
        if dm_parts:
            try: await (await bot.fetch_user(int(i))).send("\n\n".join(dm_parts))
            except discord.HTTPException: await send(ch, f"Nie mogę wysłać DM do {p['name']}, włącz wiadomości prywatne.")
    if len(new["history"]) > 20:
        try:
            new["summary"] = await gm.summarize(new)
            new["history"] = new["history"][-10:]; game.save(new)
        except Exception: logging.exception("Błąd streszczenia")

def find_player_by_query(s, query):
    q = query.strip()
    digits = "".join(c for c in q if c.isdigit())
    if digits and digits in s["players"]:
        return s["players"][digits]
    ql = q.lower()
    for uid, p in s["players"].items():
        if p["name"].lower() == ql or uid == q:
            return p
    for uid, p in s["players"].items():
        if ql in p["name"].lower():
            return p
    return None

async def character_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    cur = current.lower()
    choices = []
    for uid, p in s.get("players", {}).items():
        name = p["name"]
        if cur in name.lower():
            status = "" if p.get("alive") else " ☠️"
            choices.append(app_commands.Choice(name=f"{name}{status}"[:100], value=name))
    return choices[:25]


def _bar(cur, total, length=10):
    total = max(1, int(total or 1))
    cur = max(0, min(total, int(cur or 0)))
    filled = round((cur / total) * length)
    return "█" * filled + "░" * (length - filled)

def _mode_style(s):
    m = s.get("mode", "eksploracja")
    if s.get("paused"):
        return "⏸️ PAUZA TECHNICZNA", discord.Color.dark_grey()
    if m == "akcja":
        return "⚔️ TRYB AKCJI", discord.Color.red()
    if m == "napiecie":
        return "⚠️ STAN NAPIĘCIA", discord.Color.orange()
    return "🧭 EKSPLORACJA", discord.Color.green()

def _card_embed(p, with_desc=False):
    alive = p.get("alive", True)
    hp, max_hp = p.get("hp", 0), p.get("max_hp", 1)
    lvl = p.get("level", 1)
    xp, xp_need = p.get("xp", 0), lvl * 500
    if not alive:
        color = discord.Color.dark_grey()
    elif hp * 100 >= max_hp * 60:
        color = discord.Color.green()
    elif hp * 100 >= max_hp * 30:
        color = discord.Color.orange()
    else:
        color = discord.Color.red()

    title = f"🤠 {p['name']}" if alive else f"☠️ {p['name']} [MARTWY]"
    desc = (
        f"**Poziom {lvl}** | Wolne pkt: **{p.get('points', 0)}**\n"
        f"❤️ HP `{_bar(hp, max_hp)}` **{hp}/{max_hp}**\n"
        f"⭐ XP `{_bar(xp, xp_need)}` **{xp}/{xp_need}**"
    )
    emb = discord.Embed(title=title, description=desc, color=color)

    sp = "  ".join(f"**{k}:** {p['special'][k]}" for k in game.SPECIAL)
    carry = p.get("pa_carry", 0)
    ini_txt = f"{game.initiative(p)} (+{carry} PA)" if carry else f"{game.initiative(p)}"
    emb.add_field(name="📊 SPECIAL", value=sp, inline=False)
    emb.add_field(
        name="⚡ Bojowe",
        value=f"PA: **{game.max_ap(p)}** | Inicjatywa: **{ini_txt}** | Stan: {game.format_statuses(p)}",
        inline=False,
    )

    perks = ", ".join(p.get("perks", [])) or "brak"
    w = p.get("weapon", "piesci")
    ammo_type = game.WEAPONS.get(w, (None,) * 6)[5]
    ammo_txt = f" ({p['items'].get(ammo_type, 0)} {ammo_type})" if ammo_type else ""
    emb.add_field(
        name="🔫 Wyposażenie",
        value=f"Broń: `{w}`{ammo_txt} | Pancerz: `{p.get('armor') or 'brak'}`\nPerki: {perks}"[:1024],
        inline=False,
    )

    items = ", ".join(f"{k} x{v}" for k, v in {**p.get("items", {}), **p.get("story", {})}.items() if v) or "brak"
    emb.add_field(name="🎒 Ekwipunek", value=items[:1024], inline=False)

    sk = ", ".join(f"{k}: {v}%" for k, v in sorted(p.get("skills", {}).items()) if v >= 30 or k in p.get("tagged", [])) or "brak"
    emb.add_field(name="🛠️ Kluczowe umiejętności", value=sk[:1024], inline=False)

    if with_desc:
        opis_txt = (p.get("opis") or "").strip() or "Brak opisu postaci (możesz go dodać komendą /opis)."
        emb.add_field(name="📜 Opis postaci", value=opis_txt[:1024], inline=False)
    return emb

async def show_card(i, target=None, with_desc=False):
    s = game.load()
    if target is None:
        p = s["players"].get(str(i.user.id))
        missing_msg = "Brak postaci."
    elif isinstance(target, str):
        p = find_player_by_query(s, target)
        missing_msg = f"Nie znaleziono postaci: {target}."
    else:
        p = s["players"].get(str(target.id))
        missing_msg = f"{target.display_name} nie ma postaci."
    if not p:
        return await i.response.send_message(missing_msg, ephemeral=True)
    emb = _card_embed(p, with_desc=with_desc)
    if p is s["players"].get(str(i.user.id)):
        _k = int(p.get("karma", 0))
        _kbar = _bar(_k + 100, 200, length=10)
        emb.add_field(
            name="⚖️ Karma (prywatna)",
            value=f"`{_kbar}` **{_k:+d}/100** ({game.karma_label(_k)})",
            inline=False,
        )
    await i.response.send_message(embed=emb, ephemeral=True)

@cmd(description="Stwórz postać lub zobacz kartę i opis wybranej postaci")
@app_commands.autocomplete(kogo=character_autocomplete)
async def postac(i: discord.Interaction, kogo: str = None):
    s = game.load()
    if kogo:
        return await show_card(i, kogo, with_desc=True)
    p = s["players"].get(str(i.user.id))
    if p and p.get("alive"):
        return await show_card(i, None, with_desc=True)
    await i.response.send_modal(creator.Intro(lock))

async def resolve_if_ready():
    async with lock:
        s = game.load()
        if not s.get("paused") and turns.ready(s): await resolve()

@cmd(description="Uśmierć swoją postać (nieodwracalne)")
async def usmierc(i: discord.Interaction):
    p = game.load()["players"].get(str(i.user.id))
    if not p or not p["alive"]: return await i.response.send_message("Nie masz żywej postaci.", ephemeral=True)
    await i.response.send_message(f"Na pewno uśmiercić: {p['name']}? Postać i jej sprzęt przepadną.",
                                  view=creator.Kill(lock, p["name"], resolve_if_ready), ephemeral=True)

@cmd(description="Rozpocznij nową przygodę na tym kanale (admin)")
@app_commands.default_permissions(administrator=True)
async def start(i: discord.Interaction, przygoda: str, klimat: str = "mieszany"):
    await reset.callback(i, przygoda, "zachowaj", klimat)

@cmd(description="Totalny reset kampanii i nowa sesja (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(postacie=[
    app_commands.Choice(name="zachowaj (reset świata, postacie zostają uleczone)", value="zachowaj"),
    app_commands.Choice(name="usun (usuwa wszystkie postacie — gracze tworzą nowe)", value="usun"),
])
async def reset(i: discord.Interaction, przygoda: str, postacie: str = "usun", klimat: str = "mieszany"):
    await i.response.defer()
    async with lock:
        old = game.load()
        game.save(old, game.PATH + ".prev")
        s = copy.deepcopy(old)
        wipe_players = (postacie == "usun")
        s.update(
            channel=i.channel_id,
            tone=klimat,
            summary="",
            history=[],
            enemies={},
            actions={},
            since=None,
            chronicle=[],
            xp_value={},
            scene_state=[],
            achieved=[],
            quests=[],
            reputation={},
            trader=None,
            traders=[],
            votes={},
            skip=[],
            away=[],
            hidden=[],
            archive=[],
            custom={},
            enemy_statuses={},
            mode="eksploracja",
            turn_order=[],
        )
        game.reset_custom_items()
        if wipe_players:
            s["players"] = {}
        else:
            for p in s["players"].values():
                p["known"], p["ap_spent"], p["statuses"], p["pa_carry"] = [], 0, {}, 0
                if p.get("alive"):
                    p["hp"] = p["max_hp"]
        try:
            intro = await gm.ask(
                "Napisz scenę otwierającą nową kampanię (do 200 słów). Pomysł: " + przygoda,
                gm.context(s, mode="narrate"),
                expect_json=False,
            )
        except Exception:
            logging.exception("reset")
            return await i.followup.send("Błąd API przy generowaniu sceny otwierającej, sprawdź logi.")
        s["history"] = [{"pomysl_na_przygode": przygoda, "scena": intro}]
        s["archive"] = [intro]
        game.save(s)

    await send(i.channel, intro)
    footer = (
        "🔄 **Totalny reset sesji!** Wszystkie poprzednie postacie i stan świata zostały wyczyszczone. "
        "Każdy gracz musi teraz utworzyć nową postać (`/postac` lub przycisk poniżej)."
        if wipe_players else
        "🔄 **Reset świata!** Kronika, historia i stany zostały wyczyszczone, a żywe postacie wyleczone do pełna."
    )
    await i.followup.send(footer, view=TurnView(start=True))

@cmd(name="zagrozenie", description="[Admin] Ustaw poziom dodatkowego niebezpieczeństwa w najbliższej turze")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(poziom=[
    app_commands.Choice(name="Brak (wyłącz wymuszenie)", value="brak"),
    app_commands.Choice(name="Małe (ryzyko utraty przedmiotu / komplikacji)", value="male"),
    app_commands.Choice(name="Średnie (ryzyko utraty HP / rany / zasadzka)", value="srednie"),
    app_commands.Choice(name="Duże (ryzyko śmierci / śmiertelne zagrożenie)", value="duze"),
])
async def zagrozenie(i: discord.Interaction, poziom: app_commands.Choice[str]):
    async with lock:
        s = game.load()
        if poziom.value == "brak":
            s.pop("forced_danger", None)
            msg = "🟢 Wymuszone zagrożenie wyłączone — MG prowadzi turę naturalnie."
        else:
            s["forced_danger"] = poziom.value
            labels = {
                "male": "🟡 **MAŁE** (w tej turze pojawi się zagrożenie grożące utratą przedmiotu / zasobów).",
                "srednie": "🟠 **ŚREDNIE** (w tej turze pojawi się zagrożenie grożące utratą HP).",
                "duze": "🔴 **DUŻE** (w tej turze pojawi się śmiertelne zagrożenie dla postaci!).",
            }
            msg = f"⚠️ Ustawiono ostrość najbliższej tury: {labels[poziom.value]}"
        game.save(s)
    await i.response.send_message(msg, ephemeral=True)

@cmd(description="Zadeklaruj działanie swojej postaci")
async def akcja(i: discord.Interaction, tekst: app_commands.Range[str, 1, 1000], skrycie: bool = False, umiejetnosc: str = "auto"):
    await i.response.defer(ephemeral=True, thinking=True)
    async with lock:
        s, uid = game.load(), str(i.user.id)
        if uid not in game.living(s) or i.channel_id != s["channel"]:
            return await i.followup.send("Potrzebujesz żywej postaci i kanału gry.", ephemeral=True)
        if s.get("paused") and i.user.id != bug_fixer.ADMIN_ID:
            return await i.followup.send("⏸️ Gra jest tymczasowo wstrzymana (przerwa techniczna).", ephemeral=True)

        s["actions"][uid] = tekst
        s.get("votes", {}).pop(uid, None)
        s["hidden"] = [x for x in s.get("hidden", []) if x != uid] + ([uid] if skrycie else [])
        fs = s.setdefault("forced_skill", {})
        if umiejetnosc and umiejetnosc != "auto":
            fs[uid] = umiejetnosc
        else:
            fs.pop(uid, None)
        s["since"] = s["since"] or time.time()
        game.save(s)
        await i.followup.send("Zapisane.", ephemeral=True)

        away_set = set(s.get("away", []))
        left_present = [s["players"][k]["name"] for k in turns.present(s) if k not in s["actions"]]
        left_away = []
        name = s["players"][uid]["name"]
        sk_tag = f" `[{umiejetnosc}]`" if (umiejetnosc and umiejetnosc != "auto" and not skrycie) else ""
        shown = f"🤫 {name} działa skrycie." if skrycie else f"📝 **{name}:** {tekst}{sk_tag}"

        # Usuń poprzednią wiadomość z deklaracją tego gracza w bieżącej turze
        action_msgs = s.setdefault("action_msgs", {})
        for old_mid in action_msgs.pop(uid, []):
            try:
                old_msg = await i.channel.fetch_message(old_mid)
                await old_msg.delete()
            except Exception:
                pass

        if not left_present and not left_away:
            if s.get("paused"):
                msgs = await send(i.channel, shown + "\n⏸️ Gra jest zapauzowana — deklaracja zapisana, tura ruszy po /wznow.")
                action_msgs[uid] = [m.id for m in msgs]
                game.save(s)
            else:
                msgs = await send(i.channel, shown + "\n✅ Wszyscy gotowi. MG myśli...")
                action_msgs[uid] = [m.id for m in msgs]
                game.save(s)
                await resolve()
        elif not left_present and left_away:
            msgs = await send(i.channel, shown + "\n✅ Obecni gotowi. Głosujemy za ruch nieobecnych:")
            action_msgs[uid] = [m.id for m in msgs]
            game.save(s)
            await start_votes(only_uids=left_away)
        elif s.get("mode") in ("akcja", "napiecie"):
            q = format_initiative_queue(s)
            ico = "⚔️" if s.get("mode") == "akcja" else "⚠️"
            msgs = await send(i.channel, shown + f"\n{ico} Kolejka Inicjatywy: {q}", WaitView())
            action_msgs[uid] = [m.id for m in msgs]
            game.save(s)
        else:
            msgs = await send(i.channel, shown + f"\n✅ Czekamy: {', '.join(left_present)}", WaitView())
            action_msgs[uid] = [m.id for m in msgs]
            game.save(s)

@cmd(description="Przełącz tryb gry: eksploracja lub akcja (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(tryb=[
    app_commands.Choice(name="eksploracja (swobodne pisanie)", value="eksploracja"),
    app_commands.Choice(name="napiecie (stres / stand-off – kolejność wg Inicjatywy, bez PA)", value="napiecie"),
    app_commands.Choice(name="akcja (rozliczanie wg Inicjatywy i PA)", value="akcja")
])
async def tryb(i: discord.Interaction, tryb: str):
    async with lock:
        s = game.load()
        s["mode"] = tryb
        if tryb == "akcja":
            s["turn_order"] = game.compute_turn_order(s)
            q = format_initiative_queue(s)
            msg = f"⚔️ Włączono **TRYB AKCJI** (piszecie jednocześnie, rozliczenie wg Inicjatywy).\nKolejność: {q}"
        elif tryb == "napiecie":
            s["turn_order"] = game.compute_turn_order(s)
            q = format_initiative_queue(s)
            msg = f"⚠️ Włączono **STAN NAPIĘCIA** (sytuacja na ostrzu noża – kolejność wg Inicjatywy, bez PA).\nKolejność: {q}"
        else:
            s["turn_order"] = []
            msg = "🧭 Włączono **TRYB EKSPLORACJI**."
        game.save(s)
    await i.response.send_message(msg)

@cmd(description="Rozstrzygnij turę teraz (admin)")
@app_commands.default_permissions(administrator=True)
async def tura(i: discord.Interaction):
    await i.response.send_message("OK", ephemeral=True)
    async with lock: await resolve()

@cmd(description="Stan drużyny, wyposażenie i aktywne efekty")
async def status(i: discord.Interaction):
    s = game.load()
    m = s.get("mode", "eksploracja")
    mode_lbl, color = _mode_style(s)
    emb = discord.Embed(title=f"Stan drużyny — {mode_lbl}", color=color)

    order = s.get("turn_order") if m in ("akcja", "napiecie") else list(s["players"].keys())
    away = set(s.get("away", []))
    seen = set()
    for k in list(order) + list(s["players"].keys()):
        if k in seen or k not in s["players"]:
            continue
        seen.add(k)
        p = s["players"][k]
        if p["alive"]:
            st_txt = game.format_statuses(p)
            mark = " ✅" if k in s["actions"] else (" 🚫" if k in away else "")
            w = p.get("weapon", "piesci")
            ammo_type = game.WEAPONS.get(w, (None,) * 6)[5]
            ammo_txt = f" ({p['items'].get(ammo_type, 0)} {ammo_type})" if ammo_type else ""
            armor_txt = p.get("armor") or "brak"
            bag = ", ".join(f"{item} x{qty}" for item, qty in {**p.get("items", {}), **p.get("story", {})}.items() if qty) or "brak"
            carry = p.get("pa_carry", 0)
            ini_txt = f"{game.initiative(p)} (+{carry} PA)" if carry else f"{game.initiative(p)}"
            hp, max_hp = p.get("hp", 0), p.get("max_hp", 1)
            val = (
                f"❤️ `{_bar(hp, max_hp)}` **{hp}/{max_hp}** | Ini: **{ini_txt}** | PA: **{game.max_ap(p)}** | Stan: {st_txt}\n"
                f"🔫 `{w}`{ammo_txt} | 🛡️ `{armor_txt}`\n"
                f"🎒 {bag}"
            )
            emb.add_field(name=f"{p['name']}{mark}", value=val[:1024], inline=False)
        else:
            emb.add_field(name=f"{p['name']}", value="☠️ Martwy", inline=False)

    if s.get("enemies"):
        enemies_txt = ", ".join(f"**{en}** ({ehp} HP)" for en, ehp in s["enemies"].items())
        emb.add_field(name="💀 Przeciwnicy", value=enemies_txt[:1024], inline=False)

    last = s["history"][-1]["scena"] if s.get("history") else ""
    if last:
        emb.add_field(name="📖 Ostatnia scena", value=last[:1000] + ("…" if len(last) > 1000 else ""), inline=False)

    if not emb.fields:
        emb.description = "Pusto."
    await i.response.send_message(embed=emb, ephemeral=True)

@cmd(description="Użyj stimpaka na sobie")
async def stimpak(i: discord.Interaction):
    await uzyj.callback(i, "stimpak")

async def use_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    if not p:
        return []
    cur = current.lower()
    choices = []
    for item, qty in p.get("items", {}).items():
        if qty <= 0 or item not in game.MEDICAL or cur not in item.lower():
            continue
        desc = getattr(game, "ITEM_DESC", {}).get(item, "")
        label = f"{item} x{qty}" + (f" — {desc}" if desc else "")
        choices.append(app_commands.Choice(name=label[:100], value=item))
    return choices[:25]

@cmd(description="Użyj przedmiotu medycznego na sobie lub innym graczu")
@app_commands.autocomplete(przedmiot=use_autocomplete)
async def uzyj(i: discord.Interaction, przedmiot: str, na_kim: discord.Member = None):
    async with lock:
        s = game.load()
        p = s["players"].get(str(i.user.id))
        target = s["players"].get(str(na_kim.id)) if na_kim else p
        if not p or not p["alive"] or przedmiot not in game.MEDICAL or p["items"].get(przedmiot, 0) < 1:
            return await i.response.send_message("Nie masz tego przedmiotu medycznego lub nie możesz go teraz użyć.", ephemeral=True)
        if not target or not target["alive"]:
            return await i.response.send_message("Wybrany cel nie ma żywej postaci.", ephemeral=True)
        in_action = bool(s.get("mode") == "akcja" or s.get("enemies"))
        if in_action:
            if p.get("ap_spent", 0) + 3 > game.max_ap(p):
                return await i.response.send_message("Za mało PA w tej turze (użycie medykamentu w akcji: 3 PA).", ephemeral=True)
            p["ap_spent"] = p.get("ap_spent", 0) + 3
        if target is not p:
            p["items"][przedmiot] -= 1
            if p["items"][przedmiot] <= 0:
                p["items"].pop(przedmiot, None)
            target["items"][przedmiot] = target["items"].get(przedmiot, 0) + 1
        res = game.use_medical(target, przedmiot)
        if not res:
            if target is not p:
                target["items"][przedmiot] -= 1
                if target["items"][przedmiot] <= 0:
                    target["items"].pop(przedmiot, None)
                p["items"][przedmiot] = p["items"].get(przedmiot, 0) + 1
            if in_action:
                p["ap_spent"] = max(0, p.get("ap_spent", 0) - 3)
            return await i.response.send_message(f"{target['name']} nie potrzebuje teraz tego środka.", ephemeral=True)
        game.save(s)
    if target is p:
        msg = f"💉 **{p['name']}** używa `{przedmiot}` i {res}."
    else:
        msg = f"💉 **{p['name']}** aplikuje `{przedmiot}` graczowi **{target['name']}** → {target['name']} {res}."
    await i.response.send_message(msg)

@cmd(description="Karta postaci: Twoja lub wybranej postaci")
@app_commands.autocomplete(kogo=character_autocomplete)
async def karta(i: discord.Interaction, kogo: str = None):
    await show_card(i, kogo)

@cmd(description="Ekwipunek i postęp postaci")
async def ekwipunek(i: discord.Interaction):
    await show_card(i)

@cmd(description="Przyznaj graczowi przedmiot (admin)")
@app_commands.default_permissions(administrator=True)
async def przyznaj(i: discord.Interaction, komu: discord.Member, przedmiot: str, ilosc: app_commands.Range[int, 1, 1000] = 1):
    async with lock:
        s = game.load(); p = s["players"].get(str(komu.id))
        if p and p["alive"]: game.give_item(p, przedmiot, ilosc); game.save(s)
    await i.response.send_message(f"{p['name']} dostaje: {przedmiot} x{ilosc}" if p and p["alive"] else "Ten gracz nie ma żywej postaci.")

@cmd(description="Zabierz graczowi przedmiot z ekwipunku (admin)")
@app_commands.default_permissions(administrator=True)
async def zabierz(i: discord.Interaction, komu: discord.Member, przedmiot: str, ilosc: app_commands.Range[int, 1, 10000] = 1):
    async with lock:
        s = game.load(); p = s["players"].get(str(komu.id))
        taken = game.remove_item(p, przedmiot, ilosc) if p and p["alive"] else 0
        if taken > 0: game.save(s)
    await i.response.send_message(f"📦 Zabrano {p['name']}: {przedmiot} x{taken}" if taken > 0 else "Gracz nie ma takiego przedmiotu lub żywej postaci.")

async def equip_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    if not p or not p.get("alive"):
        return []
    cur = current.lower()
    choices = []
    if not cur or "piesci" in cur:
        choices.append(app_commands.Choice(name="piesci (walka wręcz, bez broni)", value="piesci"))
    for item, qty in p.get("items", {}).items():
        if qty <= 0 or item == "piesci" or cur not in item.lower():
            continue
        if item in game.WEAPONS:
            choices.append(app_commands.Choice(name=f"🔫 {item} x{qty}"[:100], value=item))
        elif item in game.ARMOR:
            choices.append(app_commands.Choice(name=f"🛡️ {item} (redukcja {game.ARMOR[item]})"[:100], value=item))
    return choices[:25]

async def wyposaz_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    cur = current.lower()
    items = p.get("items", {}) if p else {}
    choices = []
    for k, qty in items.items():
        if qty < 1:
            continue
        if k in game.WEAPONS:
            tag = "[Broń]"
        elif k in game.ARMOR:
            tag = "[Pancerz]"
        else:
            continue
        label = f"{tag} {k}"
        if cur and cur not in label.lower():
            continue
        choices.append(app_commands.Choice(name=label[:100], value=k))
    if not cur or "piesci" in cur or "bron" in cur:
        if not any(c.value == "piesci" for c in choices):
            choices.append(app_commands.Choice(name="[Broń] piesci", value="piesci"))
    return choices[:25]

@cmd(description="Wybierz broń lub pancerz z ekwipunku")
@app_commands.autocomplete(bron=equip_autocomplete)
async def wyposaz(i: discord.Interaction, bron: str):
    key = game._norm_item_key(bron)
    async with lock:
        s = game.load(); p = s["players"].get(str(i.user.id))
        if not p or not p.get("alive"):
            return await i.response.send_message("Nie masz żywej postaci.", ephemeral=True)
        if key in game.ARMOR and p["items"].get(key, 0) > 0:
            p["armor"] = key
            game.log_event(s, f"{p['name']}: zakłada pancerz {key}")
            game.save(s)
            return await i.response.send_message("Zakładasz: " + key, ephemeral=True)
        if key not in game.WEAPONS or (key != "piesci" and p["items"].get(key, 0) < 1):
            return await i.response.send_message("Nie masz takiej broni ani pancerza (/ekwipunek).", ephemeral=True)
        p["weapon"] = key
        game.log_event(s, f"{p['name']}: trzyma broń {key}")
        game.save(s)
    await i.response.send_message("Trzymasz: " + key, ephemeral=True)

async def rozwin_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    cur = current.lower()
    skills = p.get("skills", {}) if p else {}
    choices = []
    for k in game.SKILLS:
        if cur and cur not in k.lower():
            continue
        val = skills.get(k)
        label = f"{k} ({val}%)" if val is not None else k
        choices.append(app_commands.Choice(name=label[:100], value=k))
    return choices[:25]

@cmd(description="Wydaj punkty umiejętności")
@app_commands.autocomplete(umiejetnosc=rozwin_autocomplete)
async def rozwin(i: discord.Interaction, umiejetnosc: str, punkty: app_commands.Range[int, 1, 50]):
    async with lock:
        s = game.load(); p = s["players"].get(str(i.user.id))
        if not p or not p["alive"]:
            return await i.response.send_message("Nie masz żywej postaci.", ephemeral=True)
        if umiejetnosc not in game.SKILLS:
            return await i.response.send_message("Zła umiejętność.", ephemeral=True)
        if punkty > p["points"]:
            return await i.response.send_message(f"Za mało punktów (masz: {p['points']}).", ephemeral=True)
        if p["skills"][umiejetnosc] + punkty > 95:
            return await i.response.send_message("Limit umiejętności to 95%.", ephemeral=True)
        p["skills"][umiejetnosc] += punkty; p["points"] -= punkty; game.save(s)
    await i.response.send_message(f"**{umiejetnosc}**: {p['skills'][umiejetnosc]}% (zostało wolnych punktów: **{p['points']}**)", ephemeral=True)

async def change(i, fn):
    async with lock:
        s = game.load(); p = s["players"].get(str(i.user.id))
        msg = fn(s, p) if p and p["alive"] else None
        if msg: game.log_event(s, f"{p['name']}: {msg}"); game.save(s)
    await i.response.send_message(msg or "Nie da się (sprawdź nazwę przedmiotu, ilość, kapsle lub czy nie trwa walka).", ephemeral=True)

@cmd(description="Cennik")
async def sklep(i: discord.Interaction):
    s = game.load()
    ts = game.get_traders(s)
    p = s.get("players", {}).get(str(i.user.id))
    if not ts:
        msg = "Nie ma tu żadnego handlarza."
    else:
        mod, reason = game.get_price_modifier(s, p) if p else (1.0, "")
        note = f" *(twój mnożnik: x{mod:.2f} — {reason})*" if (p and mod != 1.0) else ""
        blocks = [
            f"🛒 **{t['nazwa']}**{note}\n"
            + "\n".join(f"{k}: {max(1, round(game.PRICES[k] * mod))} kapsli" for k in t["towary"])
            for t in ts
        ]
        msg = "\n\n".join(blocks)
    await i.response.send_message(msg[:2000], ephemeral=True)

async def buy_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    cur = current.lower()
    seen = set()
    choices = []
    for t in game.get_traders(s):
        shop = t.get("nazwa", "Sklep")
        for item in t.get("towary", []):
            if item in seen or cur not in item.lower():
                continue
            seen.add(item)
            price = game.PRICES.get(item, 0)
            choices.append(app_commands.Choice(name=f"{item} ({price} kapsli — {shop})"[:100], value=item))
    return choices[:25]

async def sell_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    if not p:
        return []
    cur = current.lower()
    choices = []
    for item, qty in p.get("items", {}).items():
        if qty <= 0 or item == "kapsle" or item not in game.PRICES or cur not in item.lower():
            continue
        unit_price = game.PRICES[item]
        price_txt = f"skup: {unit_price // 2} kapsli/szt." if unit_price >= 2 else f"skup: {(unit_price * qty) // 2} kapsli za {qty} szt."
        choices.append(app_commands.Choice(name=f"{item} x{qty} ({price_txt})"[:100], value=item))
    return choices[:25]

@cmd(description="Kup przedmiot (poza walką)")
@app_commands.autocomplete(przedmiot=buy_autocomplete)
async def kup(i: discord.Interaction, przedmiot: str, ilosc: app_commands.Range[int, 1, 100] = 1):
    key = game._norm_item_key(przedmiot)
    def _do_buy(s, p):
        if s["enemies"] or s.get("mode") in ("akcja", "napiecie") or key in game.UNIQUE_ITEMS:
            return None
        if not any(game._norm_item_key(x) == key for t in game.get_traders(s) for x in t.get("towary", [])):
            return None
        mod, _ = game.get_price_modifier(s, p)
        cost = max(1, round(game.PRICES[key] * ilosc * mod))
        return f"Kupione: {key} x{ilosc} (-{cost} kapsli)" if game.trade(p, key, ilosc, True, price_mod=mod) else None
    await change(i, _do_buy)

@cmd(description="Sprzedaj za pół ceny (poza walką)")
@app_commands.autocomplete(przedmiot=sell_autocomplete)
async def sprzedaj(i: discord.Interaction, przedmiot: str, ilosc: app_commands.Range[int, 1, 100] = 1):
    key = game._norm_item_key(przedmiot)
    await change(i, lambda s, p: f"Sprzedane: {key} x{ilosc}" if not s["enemies"] and s.get("mode") not in ("akcja", "napiecie") and game.get_traders(s) and game.trade(p, key, ilosc, False) else None)

async def give_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    if not p:
        return []
    cur = current.lower()
    seen = set()
    choices = []
    for src in (p.get("items", {}), p.get("story", {})):
        for item, qty in src.items():
            if qty <= 0 or item in seen or cur not in item.lower():
                continue
            seen.add(item)
            choices.append(app_commands.Choice(name=f"{item} x{qty}"[:100], value=item))
    return choices[:25]

@cmd(description="Daj przedmiot innemu graczowi (w tym stimpak, amunicję, leki, przedmioty fabularne)")
@app_commands.autocomplete(przedmiot=give_autocomplete)
async def daj(i: discord.Interaction, komu: discord.Member, przedmiot: str, ilosc: app_commands.Range[int, 1, 100] = 1):
    def fn(s, p):
        q = s["players"].get(str(komu.id))
        if not q or not q["alive"] or q is p: return None
        item = przedmiot.strip()
        if p["items"].get(item, 0) >= ilosc:
            p["items"][item] -= ilosc
            if p["items"][item] <= 0: p["items"].pop(item, None)
            q["items"][item] = q.get("items", {}).get(item, 0) + ilosc
            game.fix_equipped(p)
            return f"🤝 {p['name']} przekazuje {q['name']}: **{item} x{ilosc}**"
        story = p.get("story", {})
        if story.get(item, 0) >= ilosc:
            story[item] -= ilosc
            if story[item] <= 0: story.pop(item, None)
            q.setdefault("story", {})[item] = q.get("story", {}).get(item, 0) + ilosc
            return f"🤝 {p['name']} przekazuje {q['name']}: **{item} x{ilosc}**"
        return None
    await change(i, fn)

async def perk_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    p = s.get("players", {}).get(str(i.user.id))
    cur = current.lower()
    choices = []
    for k, desc in game.PERKS.items():
        if p and not game.can_take_perk(p, k):
            continue
        if cur and cur not in k.lower() and cur not in desc.lower():
            continue
        choices.append(app_commands.Choice(name=f"{k} — {desc}"[:100], value=k))
    return choices[:25]

@cmd(description="Wybierz perk (co 3 poziomy — lista zależna od Twoich statystyk)")
@app_commands.autocomplete(nazwa=perk_autocomplete)
async def perk(i: discord.Interaction, nazwa: str):
    await change(i, lambda s, p: f"Perk {nazwa}: {game.PERKS[nazwa]}" if game.add_perk(p, nazwa) else None)

@cmd(description="Cofnij ostatnią turę (admin)")
@app_commands.default_permissions(administrator=True)
async def cofnij(i: discord.Interaction):
    async with lock:
        path = game.PATH + ".prev"
        ok = os.path.exists(path)
        if ok:
            os.replace(path, game.PATH)
            s = game.load(); s["since"] = None; s["actions"], s["votes"], s["skip"], s["hidden"], s["action_msgs"] = {}, {}, [], [], {}; s.pop("forced_skill", None); s.pop("forced_danger", None); game.save(s)
    await i.response.send_message("Tura cofnięta, zadeklarujcie ponownie." if ok else "Nie ma czego cofnąć.")

async def _enemy_autocomplete(i: discord.Interaction, current: str):
    s = game.load()
    cur = current.lower()
    out = []
    for name, hp in s.get("enemies", {}).items():
        if cur and cur not in name.lower():
            continue
        out.append(app_commands.Choice(name=f"{name} ({hp} HP)"[:100], value=name))
    return out[:25]

def _apply_plan_groups(s, plan):
    if not isinstance(plan, dict):
        return
    if plan.get("polacz_wszystkich"):
        for p in (s.get("players") or {}).values():
            p["group"] = "glowna"
        s["enemy_groups"] = {}
        return
    grupy = plan.get("grupy")
    if not isinstance(grupy, dict) or not grupy:
        return
    egroups = s.setdefault("enemy_groups", {})
    players = s.get("players") or {}
    enemies = s.get("enemies") or {}
    for target, grp in grupy.items():
        g = str(grp or "glowna").strip()[:24] or "glowna"
        matched_player = False
        for p in players.values():
            if p.get("name", "").lower() == str(target).lower():
                p["group"] = g
                matched_player = True
        if not matched_player:
            for ename in enemies:
                if ename.lower() == str(target).lower():
                    egroups[ename] = g

@cmd(description="Pokaż grupy lub przejdź swoją postacią do innej grupy")
async def grupa(i: discord.Interaction, nazwa: str = ""):
    async with lock:
        s = game.load()
        players = s.get("players") or {}
        if not nazwa.strip():
            by_g = {}
            for p in players.values():
                if p.get("alive", True):
                    by_g.setdefault(p.get("group") or "glowna", []).append(p.get("name", "?"))
            lines = [f"**{g}:** {', '.join(names)}" for g, names in sorted(by_g.items())] or ["Brak aktywnych postaci."]
            return await i.response.send_message("**Aktualne grupy:**\n" + "\n".join(lines), ephemeral=True)
        uid = str(i.user.id)
        if uid not in players:
            return await i.response.send_message("Nie masz jeszcze postaci.", ephemeral=True)
        g = nazwa.strip()[:24]
        players[uid]["group"] = g
        game.log_event(s, f"GRUPA: {players[uid].get('name', uid)} przeszedł do grupy '{g}'")
        game.save(s)
    await i.response.send_message(f"Przeniesiono **{players[uid].get('name', uid)}** do grupy **`{g}`**.")

@cmd(description="Połącz wszystkich graczy z powrotem w jednej grupie")
async def polacz(i: discord.Interaction):
    async with lock:
        s = game.load()
        for p in (s.get("players") or {}).values():
            p["group"] = "glowna"
        s["enemy_groups"] = {}
        game.log_event(s, "GRUPA: Wszyscy gracze połączyli się w jednej grupie ('glowna')")
        game.save(s)
    await i.response.send_message("Wszyscy gracze wrócili do grupy **`glowna`**.")

@cmd(description="Panel admina: pełny podgląd stanu gry (admin)")
@app_commands.default_permissions(administrator=True)
async def panel(i: discord.Interaction):
    s = game.load()
    mode = s.get("mode", "brak")
    turn = ", ".join(s.get("turn_order", []) or []) or "brak"
    forced = s.get("forced_skill") or "brak"
    actions = s.get("actions", {}) or {}
    away = set(s.get("away", []) or [])

    lines = [
        f"**TRYB:** `{mode}` | **Wymuszony test:** `{forced}`",
        f"**Kolejka:** {turn}",
        "",
        "**GRACZE:**",
    ]
    for uid, p in (s.get("players") or {}).items():
        st = ", ".join(p.get("statuses", {}).keys()) or "-"
        if uid in away:
            flag = " [nieobecny]"
        elif uid in actions:
            flag = " [gotów]"
        elif not p.get("alive", True):
            flag = " [martwy]"
        else:
            flag = ""
        lines.append(
            f"• **{p.get('name', uid)}** [{p.get('group') or 'glowna'}]{flag} — HP `{p.get('hp')}/{p.get('max_hp')}` | "
            f"Broń: `{p.get('weapon')}` | Pancerz: `{p.get('armor') or 'brak'}` | Status: `{st}`"
        )

    lines.append("")
    lines.append("**PRZECIWNICY:**")
    enemies = s.get("enemies") or {}
    est = s.get("enemy_statuses") or {}
    if enemies:
        for name, hp in enemies.items():
            st_raw = est.get(name)
            st = ", ".join(st_raw.keys()) if isinstance(st_raw, dict) and st_raw else (str(st_raw) if st_raw else "-")
            egrp = (s.get("enemy_groups") or {}).get(name, "glowna")
            lines.append(f"• **{name}** [{egrp}] — HP `{hp}` | Status: `{st}`")
    else:
        lines.append("• brak")

    lines.append("")
    lines.append("**HANDLARZE:**")
    traders = s.get("traders") or []
    old_trader = s.get("trader")
    if traders:
        for t in traders:
            tname = (t.get("nazwa") or t.get("name") or str(t)) if isinstance(t, dict) else str(t)
            lines.append(f"• {tname}")
    elif old_trader:
        tname = (old_trader.get("nazwa") or old_trader.get("name") or str(old_trader)) if isinstance(old_trader, dict) else str(old_trader)
        lines.append(f"• {tname}")
    else:
        lines.append("• brak")

    pe = s.get("pending_events") or []
    lines.append("")
    lines.append(f"**PENDING_EVENTS ({len(pe)}):**")
    lines.extend([f"• {x}" for x in pe[-10:]] or ["• brak"])

    sc = s.get("scene_state") or []
    lines.append("")
    lines.append(f"**SCENE_STATE ({len(sc)}):**")
    lines.extend([f"• {x}" for x in sc[-8:]] or ["• brak"])

    ch = s.get("chronicle") or []
    lines.append("")
    lines.append(f"**KRONIKA (ostatnie {min(5, len(ch))}/{len(ch)}):**")
    lines.extend([f"• {x}" for x in ch[-5:]] or ["• brak"])

    # Bezpieczny podział pod limit 2000 znaków na Discordzie
    chunks, cur = [], ""
    for line in lines:
        if len(cur) + len(line) + 1 > 1900:
            chunks.append(cur)
            cur = line
        else:
            cur = f"{cur}\n{line}" if cur else line
    if cur:
        chunks.append(cur)

    await i.response.send_message(chunks[0], ephemeral=True)
    for part in chunks[1:]:
        await i.followup.send(part, ephemeral=True)

@cmd(description="Usuń aktywnego przeciwnika (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.autocomplete(nazwa=_enemy_autocomplete)
async def usun_wroga(i: discord.Interaction, nazwa: str):
    async with lock:
        s = game.load()
        enemies = s.get("enemies") or {}
        if nazwa not in enemies:
            return await i.response.send_message(f"Nie ma takiego wroga: `{nazwa}`", ephemeral=True)
        enemies.pop(nazwa, None)
        (s.get("enemy_statuses") or {}).pop(nazwa, None)
        if not enemies and s.get("mode") in ("akcja", "napiecie"):
            s["mode"] = "eksploracja"
            s["turn_order"] = []
        game.log_event(s, f"ADMIN: {nazwa} został usunięty z walki (nie jest już aktywnym przeciwnikiem)")
        game.save(s)
    await i.response.send_message(f"Usunięto wroga: **{nazwa}**.", ephemeral=True)

@cmd(description="Zakończ walkę i wyczyść listę przeciwników (admin)")
@app_commands.default_permissions(administrator=True)
async def koniec_walki(i: discord.Interaction):
    async with lock:
        s = game.load()
        cnt = len(s.get("enemies") or {})
        s["enemies"] = {}
        s["enemy_statuses"] = {}
        s["turn_order"] = []
        s["mode"] = "eksploracja"
        game.log_event(s, "ADMIN: Walka została zakończona — nie ma już aktywnych przeciwników w scenie")
        game.save(s)
    await i.response.send_message(f"Walka zakończona (usunięto wrogów: {cnt}). Tryb: `eksploracja`.", ephemeral=True)

@cmd(description="Dopisz trwały fakt do kroniki (admin)")
@app_commands.default_permissions(administrator=True)
async def zapamietaj(i: discord.Interaction, fakt: app_commands.Range[str, 1, 200]):
    async with lock:
        s = game.load(); ok = game.remember(s, [fakt]); game.save(s)
    await i.response.send_message("Zapisane." if ok else "Już jest albo kronika pełna.", ephemeral=True)

@cmd(description="Wrzuć nagłe wydarzenie jako narrator (admin)")
@app_commands.default_permissions(administrator=True)
async def narrator(
    i: discord.Interaction,
    tekst: app_commands.Range[str, 1, 1800],
    ukryj: bool = False,
    kronika: bool = False,
):
    async with lock:
        s = game.load()
        if not s.get("channel"):
            return await i.response.send_message("Najpierw uruchom przygodę (/start).", ephemeral=True)
        entry = f"[NARRATOR] {tekst.strip()}"
        s.setdefault("history", []).append({
            "deklaracje": {"Narrator": tekst.strip()},
            "wyniki": [],
            "scena": entry,
            "sekrety": {},
        })
        if not ukryj:
            if "archive" not in s:
                s["archive"] = [h["scena"] for h in s["history"] if h.get("scena")]
            s["archive"].append(entry)
        if kronika:
            game.remember(s, [tekst.strip()[:200]])
        game.save(s)
    if ukryj:
        await i.response.send_message("🤫 Wskazówka przekazana MG (nie pokazano na kanale).", ephemeral=True)
    else:
        await i.response.send_message("📣 Wrzucam wydarzenie na kanał.", ephemeral=True)
        await send(i.channel, f"📻 **Wydarzenie:**\n{tekst.strip()}")

@cmd(description="Reputacja drużyny u frakcji i rodzin")
async def reputacja(i: discord.Interaction):
    s = game.load()
    rep = s.get("reputation") or {}
    emb = discord.Embed(title="🏛️ Reputacja frakcji", color=discord.Color.blue())
    if not rep:
        emb.description = "Drużyna nie ma jeszcze wyrobionej reputacji."
    else:
        for name, data in sorted(rep.items(), key=lambda kv: int(kv[1].get("wynik", 0)), reverse=True):
            val = int(data.get("wynik", 0))
            lvl = game.rep_label(val)
            bar = _bar(val + 100, 200, length=10)
            ico = "🟢" if val >= 25 else ("🔴" if val <= -25 else "⚪")
            opis = data.get("opis") or ""
            txt = f"{ico} `{bar}` **{val:+d}/100** ({lvl})" + (f"\n_{opis}_" if opis else "")
            emb.add_field(name=name, value=txt[:1024], inline=False)
    await i.response.send_message(embed=emb, ephemeral=True)

@cmd(description="Ustaw, zmień lub usuń reputację frakcji (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(akcja=[
    app_commands.Choice(name="ustaw (dokładna wartość -100..100)", value="ustaw"),
    app_commands.Choice(name="zmien (dodaj/odejmij deltę)", value="zmien"),
    app_commands.Choice(name="usun (usuń frakcję)", value="usun"),
])
async def rep(i: discord.Interaction, frakcja: app_commands.Range[str, 1, 60], akcja: str, wartosc: int = 0, opis: app_commands.Range[str, 0, 160] = ""):
    async with lock:
        s = game.load()
        repm = s.setdefault("reputation", {})
        key = next((k for k in repm if k.lower() == frakcja.strip().lower()), frakcja.strip())
        if akcja == "usun":
            ok = repm.pop(key, None) is not None
            if ok:
                game.save(s)
            return await i.response.send_message(
                f"🗑️ Usunięto frakcję: **{key}**" if ok else f"Nie znaleziono frakcji: `{frakcja}`",
                ephemeral=True,
            )
        entry = repm.get(key) or {"wynik": 0, "opis": ""}
        if akcja == "ustaw":
            entry["wynik"] = max(-100, min(100, int(wartosc)))
        else:
            entry["wynik"] = max(-100, min(100, int(entry.get("wynik", 0)) + int(wartosc)))
        if opis.strip():
            entry["opis"] = opis.strip()
        repm[key] = entry
        game.save(s)
    await i.response.send_message(
        f"🏛️ **{key}**: **{entry['wynik']:+d}/100** ({game.rep_label(entry['wynik'])})",
        ephemeral=True,
    )

@cmd(description="Dziennik aktywnych i ukończonych zadań")
async def zadania(i: discord.Interaction):
    s = game.load()
    quests = s.get("quests") or []
    active = [q for q in quests if q.get("status") == "aktywne"]
    done = [q for q in quests if q.get("status") == "ukonczone"]
    failed = [q for q in quests if q.get("status") == "nieudane"]
    emb = discord.Embed(
        title="📜 Dziennik zadań",
        color=discord.Color.gold() if active else discord.Color.dark_grey(),
    )
    if active:
        val = "\n".join(
            f"• **{q['tytul']}**" + (f" — {q['opis']}" if q.get("opis") else "")
            for q in active[:15]
        )
        emb.add_field(name=f"🟢 Aktywne ({len(active)})", value=val[:1024], inline=False)
    else:
        emb.add_field(name="🟢 Aktywne (0)", value="Brak otwartych zleceń.", inline=False)
    if done:
        val = "\n".join(f"• ~~{q['tytul']}~~" for q in done[-5:])
        emb.add_field(name=f"✅ Ukończone (ostatnie {min(5, len(done))}/{len(done)})", value=val[:1024], inline=False)
    if failed:
        val = "\n".join(f"• {q['tytul']}" for q in failed[-5:])
        emb.add_field(name=f"❌ Nieudane (ostatnie {min(5, len(failed))}/{len(failed)})", value=val[:1024], inline=False)
    await i.response.send_message(embed=emb, ephemeral=True)

@cmd(description="Dodaj, zmień status lub usuń zadanie (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(status=[
    app_commands.Choice(name="aktywne", value="aktywne"),
    app_commands.Choice(name="ukonczone", value="ukonczone"),
    app_commands.Choice(name="nieudane", value="nieudane"),
    app_commands.Choice(name="usun", value="usun"),
])
async def zadanie(i: discord.Interaction, tytul: app_commands.Range[str, 1, 80], status: str = "aktywne", opis: app_commands.Range[str, 0, 220] = ""):
    async with lock:
        s = game.load()
        quests = s.setdefault("quests", [])
        if status == "usun":
            before = len(quests)
            s["quests"] = [q for q in quests if q.get("tytul", "").lower() != tytul.strip().lower()]
            ok = len(s["quests"]) < before
            if ok:
                game.save(s)
            return await i.response.send_message(
                f"🗑️ Usunięto zadanie: **{tytul}**" if ok else f"Nie znaleziono zadania: `{tytul}`",
                ephemeral=True,
            )
        notes = game.update_quests(s, [{"tytul": tytul.strip(), "status": status, "opis": opis.strip()}])
        game.save(s)
    msg = notes[0] if notes else f"📜 Zaktualizowano zadanie: **{tytul}** (`{status}`)"
    await i.response.send_message(msg, ephemeral=True)

@cmd(description="Pokaż kronikę kampanii")
async def kronika(i: discord.Interaction):
    text = "\n".join(f"{n}. {f}" for n, f in enumerate(game.load()["chronicle"], 1)) or "Kronika jest pusta."
    await i.response.defer(ephemeral=True)
    for x in range(0, len(text), 1900): await i.followup.send(text[x:x+1900], ephemeral=True)

@cmd(description="Usuń wpis z kroniki po numerze (admin)")
@app_commands.default_permissions(administrator=True)
async def zapomnij(i: discord.Interaction, numer: int):
    async with lock:
        s = game.load(); ok = 0 < numer <= len(s["chronicle"])
        if ok: s["chronicle"].pop(numer - 1); game.save(s)
    await i.response.send_message("Usunięte." if ok else "Nie ma takiego numeru.", ephemeral=True)

@cmd(description="Wyczyść całą kronikę kampanii (admin)")
@app_commands.default_permissions(administrator=True)
async def wyczysc_kronike(i: discord.Interaction):
    async with lock:
        s = game.load()
        count = len(s.get("chronicle", []))
        if count == 0:
            return await i.response.send_message("Kronika jest już pusta.", ephemeral=True)
        game.save(s, game.PATH + ".prev")
        s["chronicle"] = []
        game.save(s)
    await i.response.send_message(f"🧹 Wyczyszczono całą kronikę (usunięto wpisów: **{count}**).")

@cmd(description="Dodaj lub podejrzyj tajny element backstory tylko dla MG (bez tekstu: podgląd)")
async def sekret(i: discord.Interaction, tekst: app_commands.Range[str, 1, 1000] = ""):
    async with lock:
        s = game.load()
        p = s.get("players", {}).get(str(i.user.id))
        if not p or not p.get("alive"):
            return await i.response.send_message("Nie masz żywej postaci.", ephemeral=True)
        raw_bs = p.get("backstory_secrets")
        if isinstance(raw_bs, str):
            p["backstory_secrets"] = [raw_bs.strip()] if raw_bs.strip() else []
        secrets = p.setdefault("backstory_secrets", [])
        if not tekst.strip():
            if not secrets:
                return await i.response.send_message("Nie masz jeszcze żadnych tajnych wpisów backstory dla MG.", ephemeral=True)
            lista = "\n".join(f"{idx}. {txt}" for idx, txt in enumerate(secrets, 1))
            return await i.response.send_message(f"🤫 **Twoje tajne backstory (widoczne tylko dla Ciebie i MG):**\n{lista}", ephemeral=True)
        secrets.append(tekst.strip())
        p["backstory_secrets"] = secrets[-10:]
        game.save(s)
    await i.response.send_message("🤫 Zapisano w tajemnicy dla MG. Inni gracze tego nie zobaczą.", ephemeral=True)

@cmd(description="Opisz postać: wygląd, charakter, przeszłość (bez tekstu: podgląd)")
async def opis(i: discord.Interaction, tekst: app_commands.Range[str, 1, 1000] = ""):
    async with lock:
        s = game.load(); p = s["players"].get(str(i.user.id))
        if p and p["alive"] and tekst: p["opis"] = tekst; game.save(s)
    if not p or not p["alive"]: msg = "Najpierw stwórz postać: /postac."
    else: msg = ("Zapisane:\n" if tekst else "") + (p.get("opis") or "Brak opisu. Użyj /opis i wpisz tekst.")
    await i.response.send_message(msg, ephemeral=True)

@cmd(description="Przyznaj XP drużynie (admin)")
@app_commands.default_permissions(administrator=True)
async def xp(i: discord.Interaction, ile: app_commands.Range[int, 1, 5000], powod: str):
    async with lock:
        s = game.load(); log = [f"🏆 {powod}: drużyna dostaje {ile} XP"]
        for p in game.living(s).values(): game.give_xp(p, ile, log)
        game.save(s)
    await i.response.send_message("\n".join(log)[:2000])

@cmd(description="Podgląd lub ręczna korekta karmy postaci (admin)")
@app_commands.default_permissions(administrator=True)
@app_commands.choices(akcja=[
    app_commands.Choice(name="podglad (pokaż wszystkich)", value="podglad"),
    app_commands.Choice(name="ustaw (dokładna wartość -100..100)", value="ustaw"),
    app_commands.Choice(name="zmien (dodaj/odejmij deltę)", value="zmien"),
])
async def karma(i: discord.Interaction, akcja: str = "podglad", gracz: str = "", wartosc: int = 0):
    async with lock:
        s = game.load()
        players = s.get("players") or {}
        if akcja == "podglad" or not gracz.strip():
            lines = [
                f"• **{p['name']}**: `{int(p.get('karma', 0)):+d}/100` (*{game.karma_label(p.get('karma', 0))}*)"
                + ("" if p.get("alive") else " ☠️")
                for p in players.values()
            ]
            return await i.response.send_message("⚖️ **Karma drużyny:**\n" + ("\n".join(lines) or "Brak postaci."), ephemeral=True)
        target = next((p for p in players.values() if p.get("name", "").lower() == gracz.strip().lower()), None)
        if not target:
            return await i.response.send_message(f"Nie znaleziono postaci `{gracz}`.", ephemeral=True)
        old = int(target.get("karma", 0))
        new_val = max(-100, min(100, wartosc if akcja == "ustaw" else old + wartosc))
        target["karma"] = new_val
        game.save(s)
    await i.response.send_message(f"⚖️ **{target['name']}**: `{old:+d}` → **`{new_val:+d}/100`** (*{game.karma_label(new_val)}*)", ephemeral=True)

@cmd(description="Ustaw lub usuń handlarza (admin). Towary po przecinku")
@app_commands.default_permissions(administrator=True)
async def handlarz(i: discord.Interaction, nazwa: str = "", towary: str = ""):
    async with lock:
        s = game.load()
        game.set_trader(s, {"nazwa": nazwa, "towary": [x.strip() for x in towary.split(",")]}); game.save(s)
    t = s["trader"]
    await i.response.send_message(f"🛒 {t['nazwa']}: {', '.join(t['towary'])}" if t else "Brak handlarza.")

@cmd(description="Kronikarskie podsumowanie całej przygody (admin)")
@app_commands.default_permissions(administrator=True)
async def podsumuj(i: discord.Interaction):
    await i.response.defer(ephemeral=True)
    s = game.load()
    scenes = s.get("archive") or [h["scena"] for h in s["history"] if h.get("scena")]
    if not scenes: return await i.followup.send("Nie ma jeszcze czego podsumować.", ephemeral=True)
    early = s["summary"] if len(scenes) <= len(s["history"]) else ""
    try:
        text = await gm.ask(
            "Opowiedz całą dotychczasową przygodę od początku do teraz w 4-6 akapitach, w stylu narratora Fallouta, czarny humor. "
            "Tylko fakty z materiału, bez zgadywania przyszłości. Nie ujawniaj sekretów ani niczego, czego nie ma w jawnych scenach i kronice. Sam tekst.",
            json.dumps({"tlo_moze_zawierac_sekrety": early, "kronika": s.get("chronicle", []),
                        "jawne_sceny": "\n\n".join(scenes)[-300000:]}, ensure_ascii=False),
            expect_json=False)
    except Exception:
        logging.exception("podsumowanie")
        return await i.followup.send("Nie udało się, sprawdź logi.", ephemeral=True)
    await send(i.channel, "📻 **Dotychczas na Pustkowiach**\n\n" + text)
    await i.followup.send("Gotowe.", ephemeral=True)

@cmd(description="Lista komend")
async def pomoc(i: discord.Interaction):
    await show_help(i)

async def set_away(i, away):
    await i.response.defer(ephemeral=True)
    async with lock:
        s, uid = game.load(), str(i.user.id)
        if uid not in game.living(s): return await i.followup.send("Nie masz żywej postaci.", ephemeral=True)
        s["away"] = [x for x in s.get("away", []) if x != uid] + ([uid] if away else [])
        if away:
            s.get("votes", {}).pop(uid, None)
        game.save(s)
        has_act = uid in s["actions"]
        msg_away = (
            "Jesteś oznaczony jako nieobecny (Twoja zapisana deklaracja w tej turze zostanie zrealizowana, a w kolejnych drużyna zagłosuje za Twój ruch)."
            if has_act else
            "Jesteś oznaczony jako nieobecny — drużyna zagłosuje za ruch Twojej postaci."
        )
        await i.followup.send(msg_away if away else "Witaj z powrotem.", ephemeral=True)

        if away:
            left_present = [k for k in turns.present(s) if k not in s["actions"]]
            away_set = set(s.get("away", []))
            left_away = []
            if not s.get("paused") and not left_present and not left_away and turns.ready(s) and not s.get("votes"):
                ch = await channel_of(s)
                await send(ch, f"🚫 {s['players'][uid]['name']} jest nieobecny (deklaracja zachowana). Wszyscy gotowi — MG myśli...")
                await resolve()
            elif not left_present and left_away and not s.get("votes"):
                ch = await channel_of(s)
                await send(ch, f"🚫 {s['players'][uid]['name']} jest nieobecny. Obecni gotowi — głosujemy za ruch nieobecnych:")
                await start_votes(only_uids=left_away)

@cmd(description="Pauzuj grę (admin)")
@app_commands.default_permissions(administrator=True)
async def pauza(i: discord.Interaction):
    async with lock:
        s = game.load()
        s["paused"] = True
        game.save(s)
    await i.response.send_message("⏸️ Gra została zapauzowana.")

@cmd(description="Wznów zapauzowaną grę (admin)")
@app_commands.default_permissions(administrator=True)
async def wznow(i: discord.Interaction):
    async with lock:
        s = game.load()
        s["paused"] = False
        now = time.time()
        if s.get("since"):
            s["since"] = now
        if s.get("votes") and s.get("vote_since"):
            s["vote_since"] = now
        game.save(s)
    await i.response.send_message("▶️ Gra została wznowiona.")

@cmd(description="Pomijaj mnie w turach, aż wrócę")
async def nieobecny(i: discord.Interaction):
    await set_away(i, True)

@cmd(description="Wracam do gry")
async def wracam(i: discord.Interaction):
    await set_away(i, False)

@tasks.loop(minutes=1)
async def deadline():
    try:
        async with lock:
            s, now = game.load(), time.time()
            if s.get("paused"):
                return
            if s.get("votes"):
                if turns.active_seconds(s["vote_since"], now) >= VOTE_MINUTES * 60:
                    for uid in list(s["votes"]): await close_vote(uid)
            elif s["since"] and turns.active_seconds(s["since"], now) >= HOURS * 3600:
                if turns.missing(s):
                    await start_votes()
                else:
                    await resolve()
    except Exception:
        logging.exception("deadline")

@deadline.before_loop
async def _wait(): await bot.wait_until_ready()


@bot.event
async def on_raw_reaction_add(payload):
    await bug_fixer.handle_reaction(bot, payload)




_changelog_checked = False

@bot.event
async def on_ready():
    global _changelog_checked
    if not _changelog_checked:
        _changelog_checked = True
        try:
            await bug_fixer.check_merged_prs(bot)
        except Exception:
            logging.exception("on_ready changelog")

if __name__ == "__main__":
    bot.run(os.environ["DISCORD_TOKEN"])