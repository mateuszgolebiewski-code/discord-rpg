
def _safe_json_loads_fixer(raw: str):
    import json, re
    txt = (raw or "").strip()
    if not txt:
        return {}
    if txt.startswith("```"):
        txt = re.sub(r"^```(?:json)?\s*", "", txt, flags=re.IGNORECASE)
        txt = re.sub(r"\s*```$", "", txt).strip()
    dec = json.JSONDecoder(strict=False)
    try:
        obj, _ = dec.raw_decode(txt)
        return obj
    except Exception:
        start_obj, start_arr = txt.find("{"), txt.find("[")
        starts = [i for i in (start_obj, start_arr) if i != -1]
        if starts:
            txt = txt[min(starts):]
        out = []
        in_str = False
        esc = False
        for ch in txt:
            if esc:
                out.append(ch); esc = False; continue
            if ch == "\\":
                out.append(ch); esc = True; continue
            if ch == '"':
                in_str = not in_str; out.append(ch); continue
            if in_str and ch == "\n":
                out.append("\\n"); continue
            if in_str and ch == "\r":
                out.append("\\r"); continue
            if in_str and ch == "\t":
                out.append("\\t"); continue
            if ord(ch) < 32:
                continue
            out.append(ch)
        obj, _ = dec.raw_decode("".join(out).lstrip())
        return obj

"""Automatyczna analiza zgłoszeń bugów na Discordzie i otwieranie PR na GitHubie."""
import asyncio
import base64
import json
import logging
import os
import re
import time
import urllib.error
import urllib.request

import discord
from google import genai
from google.genai import types

BUG_CHANNEL_ID = int(os.getenv("BUG_CHANNEL_ID", "0") or "0")
ADMIN_ID = int(os.getenv("ADMIN_ID", "0") or "0")
GITHUB_TOKEN = os.getenv("GITHUB_TOKEN", "").strip()
GITHUB_REPO = os.getenv("GITHUB_REPO", "").strip()
GITHUB_BASE = os.getenv("GITHUB_BASE_BRANCH", "main").strip() or "main"
CHANGELOG_CHANNEL_ID = int(os.getenv("CHANGELOG_CHANNEL_ID", "0") or "0")
CHANGELOG_STATE_PATH = os.getenv("CHANGELOG_STATE_PATH", "data/changelog_state.json")

DEV_API_KEY = (
    os.getenv("GEMINI_DEV_API_KEY", "").strip()
    or os.getenv("GEMINI_API_KEY", "").strip()
    or os.getenv("GOOGLE_API_KEY", "").strip()
)
DEV_MODEL = os.getenv("GEMINI_DEV_MODEL", "gemini-3.5-flash").strip()
ROUTER_MODEL = os.getenv("GEMINI_DEV_ROUTER_MODEL", "gemini-3.5-flash-lite").strip()

TRIGGER_EMOJI = "🔧"
REPO_FILES = [
    "bot.py",
    "game.py",
    "gm.py",
    "creator.py",
    "turns.py",
    "lore.py",
    "items.json",
    "prompt.md",
]

_pending = {}  # msg_id -> {"title", "summary", "branch", "edits", "files"}
_client = genai.Client(api_key=DEV_API_KEY) if DEV_API_KEY else None


def is_configured():
    return bool(BUG_CHANNEL_ID and ADMIN_ID and GITHUB_TOKEN and GITHUB_REPO and _client)


def _parse_json(raw: str):
    raw = raw.strip()
    m = re.search(r"```(?:json)?\s*(\{.*?\})\s*```", raw, re.S)
    if m:
        raw = m.group(1)
    else:
        a, b = raw.find("{"), raw.rfind("}")
        if a != -1 and b != -1:
            raw = raw[a:b + 1]
    return _safe_json_loads_fixer(raw)


def _gh_request(method: str, path: str, payload=None):
    url = f"https://api.github.com/repos/{GITHUB_REPO}{path}"
    data = json.dumps(payload).encode("utf-8") if payload is not None else None
    req = urllib.request.Request(
        url,
        data=data,
        method=method,
        headers={
            "Authorization": f"Bearer {GITHUB_TOKEN}",
            "Accept": "application/vnd.github+json",
            "X-GitHub-Api-Version": "2022-11-28",
            "User-Agent": "fallout-gm-bug-fixer",
            "Content-Type": "application/json",
        },
    )
    try:
        with urllib.request.urlopen(req, timeout=25) as resp:
            body = resp.read().decode("utf-8")
            return _safe_json_loads_fixer(body) if body else {}
    except urllib.error.HTTPError as e:
        detail = e.read().decode("utf-8", errors="replace")
        raise RuntimeError(f"GitHub API {e.code} ({path}): {detail[:400]}")


async def _gh_get_file(filename: str):
    res = await asyncio.to_thread(_gh_request, "GET", f"/contents/{filename}?ref={GITHUB_BASE}")
    content = base64.b64decode(res["content"]).decode("utf-8")
    return content, res["sha"]


async def _ai_json(model: str, prompt: str, budget: int = 512):
    cfg = types.GenerateContentConfig(
        temperature=0.2,
        response_mime_type="application/json",
        thinking_config=types.ThinkingConfig(thinking_budget=budget),
    )
    resp = await _client.aio.models.generate_content(model=model, contents=prompt, config=cfg)
    if not resp or not resp.text:
        raise RuntimeError(f"Pusta odpowiedź modelu {model}")
    return _parse_json(resp.text)


async def _pick_files(bug_text: str):
    prompt = (
        "Na podstawie zgłoszenia błędu lub nowej funkcji wskaż od 1 do maksymalnie 4 plików z listy, "
        "które wymagają inspekcji/poprawki. Zwróć TYLKO JSON: {\"files\": [\"bot.py\"]}.\n"
        "MAPA PLIKÓW:\n"
        "- bot.py: komendy slash Discorda, przyciski, modale, obsługa tur, pętla deadline() i pauza\n"
        "- game.py: mechanika RPG, walka, rzuty, ekonomia, ekwipunek, statusy, zapis state.json\n"
        "- gm.py: prompty AI (PLAN_PROMPT, NARRATE_PROMPT), kontekst i komunikacja z Gemini\n"
        "- creator.py: kreator postaci i uśmiercanie\n"
        "- turns.py: liczenie czasu tury (godziny nocne), obecność i głosowania\n"
        "- lore.py: wyszukiwanie w data/biblia.txt\n"
        "- items.json: baza przedmiotów i cen\n"
        "- prompt.md: główne zasady prowadzenia sesji\n\n"
        f"DOSTĘPNE PLIKI: {', '.join(REPO_FILES)}\n\n"
        f"ZGŁOSZENIE:\n{bug_text[:2000]}"
    )
    data = await _ai_json(ROUTER_MODEL, prompt, budget=128)
    picked = [f for f in (data.get("files") or []) if f in REPO_FILES][:4]
    return picked or ["bot.py"]

async def _propose_fix(bug_text: str, files_map: dict):
    blocks = "\n\n".join(f"=== PLIK: {name} ===\n{content}" for name, content in files_map.items())
    prompt = (
        "Jesteś inżynierem utrzymującym bota RPG na Discordzie (Python / discord.py / JSON).\n"
        "Zdiagnozuj błąd i zaproponuj minimalną, bezpieczną poprawkę.\n"
        "Zwróć TYLKO JSON w formacie:\n"
        "{\n"
        '  "title": "krótki tytuł PR (np. Fix: opis)",\n'
        '  "summary": "2-4 zdania po polsku: przyczyna i co zmienia patch",\n'
        '  "edits": [\n'
        '    {"file": "game.py", "search": "DOKŁADNY istniejący fragment", "replace": "NOWY fragment"}\n'
        "  ]\n"
        "}\n"
        "ZASADY:\n"
        "- Pole `search` musi być DOKŁADNYM, unikalnym wycinkiem z podanego pliku (z zachowaniem wcięć).\n"
        "- Możesz śmiało dodawać nowe komendy @cmd(...) w bot.py oraz nowe flagi w state.json przez s.get('klucz', False) / s['klucz'] = ... — nie wymagaj do tego obecności game.py ani zmiany DEFAULT_STATE.\n"
        "- Zwracaj `\"edits\": []` TYLKO wtedy, gdy zmiana jest faktycznie niemożliwa bez brakującego pliku.\n\n"
        f"ZGŁOSZENIE BŁĘDU:\n{bug_text[:2500]}\n\n{blocks}"
    )
    return await _ai_json(DEV_MODEL, prompt, budget=2048)


def _apply_edits(files_map: dict, edits: list):
    updated = dict(files_map)
    touched = set()
    for ed in edits:
        fname = ed.get("file")
        old = ed.get("search")
        new = ed.get("replace")
        if fname not in updated or not isinstance(old, str) or not isinstance(new, str) or not old:
            raise ValueError(f"Nieprawidłowy wpis patcha dla: {fname}")
        count = updated[fname].count(old)
        if count != 1:
            raise ValueError(f"Fragment `search` w `{fname}` wystąpił {count} razy (musi dokładnie 1).")
        updated[fname] = updated[fname].replace(old, new, 1)
        touched.add(fname)

    # Walidacja składni przed wysyłką na GitHuba
    for fname in touched:
        if fname.endswith(".py"):
            compile(updated[fname], fname, "exec")
        elif fname.endswith(".json"):
            _safe_json_loads_fixer(updated[fname])

    return {f: updated[f] for f in sorted(touched)}


async def _create_pr(branch: str, title: str, summary: str, updated_files: dict):
    base_ref = await asyncio.to_thread(_gh_request, "GET", f"/git/ref/heads/{GITHUB_BASE}")
    base_sha = base_ref["object"]["sha"]
    await asyncio.to_thread(
        _gh_request,
        "POST",
        "/git/refs",
        {"ref": f"refs/heads/{branch}", "sha": base_sha},
    )
    for fname, content in updated_files.items():
        cur = await asyncio.to_thread(_gh_request, "GET", f"/contents/{fname}?ref={branch}")
        encoded = base64.b64encode(content.encode("utf-8")).decode("ascii")
        await asyncio.to_thread(
            _gh_request,
            "PUT",
            f"/contents/{fname}",
            {
                "message": f"{title} ({fname})",
                "content": encoded,
                "sha": cur["sha"],
                "branch": branch,
            },
        )
    pr = await asyncio.to_thread(
        _gh_request,
        "POST",
        "/pulls",
        {
            "title": title[:100],
            "head": branch,
            "base": GITHUB_BASE,
            "body": f"{summary}\n\n_Wygenerowane automatycznie przez Fallout GM Bug Fixer._",
        },
    )
    return pr.get("html_url", "")


class FixView(discord.ui.View):
    def __init__(self, key: int):
        super().__init__(timeout=86400)
        self.key = key

    def _allowed(self, i: discord.Interaction):
        return i.user.id == ADMIN_ID

    @discord.ui.button(label="✅ Zatwierdź i otwórz PR", style=discord.ButtonStyle.success)
    async def approve(self, i: discord.Interaction, button: discord.ui.Button):
        if not self._allowed(i):
            return await i.response.send_message("Tylko admin może zatwierdzić poprawkę.", ephemeral=True)
        item = _pending.pop(self.key, None)
        if not item:
            return await i.response.send_message("Ta propozycja wygasła lub została już obsłużona.", ephemeral=True)
        await i.response.defer()
        for child in self.children:
            child.disabled = True
        try:
            url = await _create_pr(item["branch"], item["title"], item["summary"], item["updated"])
            await i.edit_original_response(
                content=f"🚀 **Otwarto Pull Request:** {url}\nPliki: `{', '.join(item['updated'].keys())}`",
                view=self,
            )
        except Exception as e:
            logging.exception("Błąd tworzenia PR")
            await i.edit_original_response(content=f"⚠️ Nie udało się utworzyć PR: `{e}`", view=self)

    @discord.ui.button(label="❌ Odrzuć", style=discord.ButtonStyle.danger)
    async def reject(self, i: discord.Interaction, button: discord.ui.Button):
        if not self._allowed(i):
            return await i.response.send_message("Tylko admin może odrzucić poprawkę.", ephemeral=True)
        _pending.pop(self.key, None)
        for child in self.children:
            child.disabled = True
        await i.response.edit_message(content="🗑️ Propozycja odrzucona.", view=self)


async def handle_reaction(bot: discord.Client, payload: discord.RawReactionActionEvent):
    if not is_configured():
        return
    if payload.channel_id != BUG_CHANNEL_ID or payload.user_id != ADMIN_ID:
        return
    if str(payload.emoji) != TRIGGER_EMOJI:
        return

    channel = bot.get_channel(payload.channel_id) or await bot.fetch_channel(payload.channel_id)
    msg = await channel.fetch_message(payload.message_id)
    bug_text = (msg.content or "").strip()
    if not bug_text:
        return

    status = await msg.reply("🔍 Analizuję zgłoszenie i pobieram pliki z GitHuba...", mention_author=False)
    try:
        picked = await _pick_files(bug_text)
        files_map = {}
        for fname in picked:
            files_map[fname], _ = await _gh_get_file(fname)
        proposal = await _propose_fix(bug_text, files_map)
        title = str(proposal.get("title") or f"Fix: bug #{msg.id}")[:90]
        summary = str(proposal.get("summary") or "Brak opisu.").strip()
        edits = proposal.get("edits") or []

        if not edits:
            return await status.edit(content=f"ℹ️ **Brak gotowego patcha** (pliki: `{', '.join(picked)}`)\n{summary}")

        updated = _apply_edits(files_map, edits)
        branch = f"fix/bug-{msg.id}-{int(time.time()) % 10000}"
        _pending[msg.id] = {
            "branch": branch,
            "title": title,
            "summary": summary,
            "updated": updated,
        }

        preview_lines = []
        for ed in edits[:3]:
            preview_lines.append(
                f"**`{ed['file']}`**\n```diff\n- {ed['search'][:300].replace(chr(10), chr(10) + '- ')}\n"
                f"+ {ed['replace'][:300].replace(chr(10), chr(10) + '+ ')}\n```"
            )
        text = (
            f"🛠️ **{title}**\n"
            f"Pliki: `{', '.join(updated.keys())}` | Gałąź: `{branch}`\n\n"
            f"{summary}\n\n" + "\n".join(preview_lines)
        )[:1950]
        await status.edit(content=text, view=FixView(msg.id))
    except Exception as e:
        logging.exception("Błąd bug_fixer")
        await status.edit(content=f"⚠️ Nie udało się przygotować poprawki: `{e}`")


def _load_announced_prs():
    if not os.path.exists(CHANGELOG_STATE_PATH):
        return None
    try:
        with open(CHANGELOG_STATE_PATH, encoding="utf-8") as f:
            data = json.load(f)
        return set(int(x) for x in data.get("announced", []))
    except Exception:
        logging.exception("Błąd odczytu changelog_state.json")
        return set()


def _save_announced_prs(ids):
    os.makedirs(os.path.dirname(CHANGELOG_STATE_PATH) or ".", exist_ok=True)
    tmp = CHANGELOG_STATE_PATH + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump({"announced": sorted(ids)[-200:]}, f, ensure_ascii=False, indent=2)
    os.replace(tmp, CHANGELOG_STATE_PATH)


async def _build_changelog(pr: dict):
    num = pr.get("number")
    title = (pr.get("title") or "").strip()
    body = (pr.get("body") or "").strip()
    url = pr.get("html_url") or ""
    if _client:
        try:
            prompt = (
                "Przeredaguj poniższy Pull Request na krótki, czytelny wpis do changelogu na Discordzie dla graczy RPG (po polsku). "
                "Użyj maksymalnie 3–4 zwięzłych punktorów, bez technicznego żargonu (chyba że nazwa komendy). "
                "Nie dodawaj nagłówka ani linku — sama treść.\n\n"
                f"TYTUŁ PR #{num}: {title}\n"
                f"OPIS:\n{body[:2000]}"
            )
            cfg = types.GenerateContentConfig(
                temperature=0.3,
                thinking_config=types.ThinkingConfig(thinking_budget=128),
            )
            resp = await _client.aio.models.generate_content(
                model=ROUTER_MODEL, contents=prompt, config=cfg
            )
            if resp and resp.text and resp.text.strip():
                text = resp.text.strip()
                return f"🚀 **Aktualizacja — PR #{num}: {title}**\n{text}\n🔗 {url}"[:1950]
        except Exception:
            logging.exception("Błąd generowania changelogu AI dla PR #%s", num)
    short_body = (body.split("_Wygenerowane automatycznie")[0]).strip()
    return f"🚀 **Aktualizacja — PR #{num}: {title}**\n{short_body[:1200]}\n🔗 {url}"[:1950]


async def check_merged_prs(bot: discord.Client):
    if not (CHANGELOG_CHANNEL_ID and GITHUB_TOKEN and GITHUB_REPO):
        return
    try:
        prs = await asyncio.to_thread(
            _gh_request,
            "GET",
            f"/pulls?state=closed&base={GITHUB_BASE}&sort=updated&direction=desc&per_page=10",
        )
    except Exception:
        logging.exception("Błąd sprawdzania zmergowanych PR-ów")
        return

    merged = [p for p in prs if p.get("merged_at")]
    announced = _load_announced_prs()

    # Pierwsze uruchomienie — oznacz istniejące jako już ogłoszone (bez spamu)
    if announced is None:
        _save_announced_prs({int(p["number"]) for p in merged})
        logging.info("Zainicjalizowano changelog_state.json (%d PR-ów)", len(merged))
        return

    new_prs = [p for p in sorted(merged, key=lambda x: x["merged_at"]) if int(p["number"]) not in announced]
    if not new_prs:
        return

    ch = bot.get_channel(CHANGELOG_CHANNEL_ID) or await bot.fetch_channel(CHANGELOG_CHANNEL_ID)
    for pr in new_prs:
        num = int(pr["number"])
        msg = await _build_changelog(pr)
        await ch.send(msg, allowed_mentions=discord.AllowedMentions.none())
        announced.add(num)
        _save_announced_prs(announced)
