"""Kto ma jeszcze zadeklarować i ile czasu minęło (bez nocy)."""
from datetime import datetime
from zoneinfo import ZoneInfo
import game

TZ = ZoneInfo("Europe/Warsaw")
NIGHT_FROM, NIGHT_TO = 23, 7
DEFAULT = "Trzymam się z tyłu i osłaniam drużynę."

def active_seconds(since, now):
    total, t = 0, since
    while t < now and total < 100 * 3600:
        step = min(60, now - t)
        hour = datetime.fromtimestamp(t, TZ).hour
        if NIGHT_TO <= hour < NIGHT_FROM: total += step
        t += step
    return total

def present(s): return [k for k in game.living(s) if k not in s.get("away", [])]

def missing(s): return [k for k in present(s) if k not in s["actions"]]

def missing_away(s):
    away = set(s.get("away", []))
    return [k for k in game.living(s) if k in away and k not in s["actions"]]

def ready(s): return bool(s["actions"]) and not missing(s)

def winner(vote):
    """Najwięcej głosów; remis lub brak głosów: opcja wcześniejsza (ostrożniejsza)."""
    counts = [list(vote["voters"].values()).count(n) for n in range(len(vote["options"]))]
    return vote["options"][counts.index(max(counts))]
