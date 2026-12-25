"""
RESULTS: what one stored result means: full speed or not, better or not, a beaten chart, and its text

shared by D Level, dd, the lists, targets, and Session
"""

import pandas as pd

from d_level.levels import LEVELS
from d_level.values import is_missing

FULL_SPEED = 100
BEATEN = 90            # % for a 100% play to count            


# ------
# speed
# ------

# 100% speed or faster counts
def is_full_speed(entry):
    if entry is None:
        return False
    speed = entry.get("speed")
    return speed is not None and not pd.isna(speed) and speed >= FULL_SPEED


def speed_tag(speed):
    return "" if is_missing(speed) or speed == FULL_SPEED else f" @{int(speed)}%"


# --------
# results
# --------

# a score entry's fields the report uses
def rec(entry):
    if entry is None:
        return None
    return {k: entry.get(k) for k in ("score", "stars", "pct", "fc", "speed", "plays", "pct_exact")}


# improved results
def better_in(before, after):
    out = []
    if after["fc"] and not before["fc"]:
        out.append("New FC")
    if after["stars"] > before["stars"]:
        out.append("Stars up")
    if after["pct"] > before["pct"]:
        out.append("Accuracy up")
    if after["score"] is not None and after["score"] > (before["score"] or 0):
        out.append("Score up")
    return out


def beaten(r):
    return is_full_speed(r) and bool(r["fc"] or (r["pct"] or 0) >= BEATEN)


# the song's highest beaten level (-1: none)
def highest_beaten(charts):
    return max((LEVELS.index(c["level"]) for c in charts if beaten(c["current"])), default=-1)


# a result as text for the Now / Before / After columns
def now_text(rec, game):
    if rec is None:
        return "unplayed"
    text = f"{game.star_label(rec['stars'])} {rec['pct']}%" + (" FC" if rec["fc"] else "")
    return text + speed_tag(rec["speed"])