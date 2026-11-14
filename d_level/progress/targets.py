"""
TARGETS: progress toward the set targets

Targets are fixed definitions held here:
    Expert      the star targets on every completed chart:
                Clone Hero 5★, 6★, 7★, FC
                YARG 5★, Gold, FC
                Next up, Below expected, D level gains (from playlists.py)
    pre-Expert  Step up, Below expected, D level gains (from playlists.py)


A target is a Target: a name, and at least `stars` stars and/or a full combo (`fc`; 100% without an FC falls short).
Every target counts completed charts (charts with a recorded score): SCOPE

Charts are grouped by their song's Expert CalcTier (from fretwork - about one tier per 20% more D)
"""

import dataclasses

import pandas as pd

from d_level.progress import join, official
from d_level.values import as_int
from d_level.yarg.scores_yarg import GOLD

NO_SP = "no SP on chart"           # in Needs: the target needs Star Power the chart doesn't have

# ------
# tiers
# ------

def passes(record):
    return join.is_full_speed(record)


# ------------
# conditions
# ------------

def meets(target, rec):
    if rec is None:
        return False
    if target.stars is not None and rec["stars"] < target.stars:
        return False
    if target.fc and not rec["fc"]:
        return False
    return True

# how far from the target
def gap(target, chart, game):
    rec = chart["current"]
    if rec is None:
        return None, "play it"
    total, needs = 0.0, []
    if target.stars is not None and rec["stars"] < target.stars:
        distance, text = star_gap(chart, rec, target.stars, game)
        total += distance
        needs.append(text)
    if target.fc and not rec["fc"]:
        total += max(100 - rec["pct"], 0.1) / 100
        needs.append("FC (100%, no FC)" if rec["pct"] >= 100 else f"FC (now {rec['pct']}%)")
    return total, "; ".join(needs)


# the score the star thresholds compare with: minus the solo bonus it likely earned, by the game's own scoring rules
def star_score(chart, rec, game):
    return rec["score"] - game.scoring.solo_bonus_estimate(chart.get("solo_bonus_max"), rec["pct"], rec["fc"])

# score gap for stars
def star_gap(chart, rec, stars, game):
    base, target = chart.get("base"), (chart.get("thresholds") or {}).get(stars)
    if not base or not target:
        return (stars - rec["stars"]) / 7, f"{game.star_label(stars)} (now {game.star_label(rec['stars'])})"
    need = target - star_score(chart, rec, game)
    if need <= 0:
        # set under an older Clone Hero version; the score already earns it now
        return 0.0, f"already earns {game.star_label(stars)}"
    text = f"+{need:,} pts to {game.star_label(stars)}"
    if chart.get("fc_no_sp") is not None and chart["fc_no_sp"] < target:
        text += f", {NO_SP}" if not chart.get("sp_phrases") else ", needs SP"
    return need / base, text


# -------
# charts
# -------

def rec(entry):
    if entry is None:
        return None
    return {k: entry.get(k) for k in ("score", "stars", "pct", "fc", "speed", "plays", "pct_exact")}

# dict per chart w/ results
def charts_for(joined, score_file):
    level = joined.level
    current = join.scope_scores(score_file, level)
    out = []
    for row in joined.live.to_dict("records"):
        chart = {
            "song_path": row["song_path"], "key": row["key"], "title": row.get("title", ""), "notes": row.get("note_count"),
            "artist": row.get("artist", ""), "charter": row.get("charter", ""), "D": row.get("D"),
            "group": official.song_or_chart_tier(row.get("song_tier"), row.get("D")),
            "current": rec(join.pick(current, row["key"], row["key_alt"])[0]),
            "base": as_int(row.get("base_score")),
            "thresholds": {k: as_int(row.get(f"score_{k}")) for k in (3, 4, 5, 6, 7) if as_int(row.get(f"score_{k}"))},
            "fc_no_sp": as_int(row.get("fc_no_sp")),
            "sp_phrases": as_int(row.get("sp_phrases")),
            "solo_bonus_max": as_int(row.get("solo_bonus_max")),
        }
        out.append(chart)
    return out


# -----------
# evaluation
# -----------

# what a TargetResult is, which decides how Summary, Session and its own tab show it
STAR = "star"               # a star target (5★ ... FC): progress by CalcTier and the charts still short of it
STEP_UP = "step_up"         # Step up (below Expert): progress toward the next level's threshold, and a playlist
PLAYLIST = "playlist"       # a playlist only (Next up, Below expected)


@dataclasses.dataclass
class TargetResult:
    name: str
    scope: str
    total: int
    met: int
    remaining: pd.DataFrame
    note: str = ""
    since_last: int = None          # change in met since previous snap
    by_group: pd.DataFrame = None   # per calctier, every chart at the level: Met, Short (played), Unplayed
    axis: str = "Song tier"         # list targets (playlists.py)
    left: int = None                # how many charts the list holds in all (for Summary)
    sections: list = None
    lines: list = None
    in_summary: bool = True
    ready: bool = None              # Step up: the next level is signalled (Summary and Session mark the row)
    unit: str = None                # Step up: what met / total measure, "D level" or "FCs" (None: charts)
    kind: str = STAR                # STAR, STEP_UP or PLAYLIST


def remaining_columns(label="Song tier"):
    return ["Target", "Title", "Artist", "Charter", label, "D", "Now", "Needs", "SongPath"]


REMAINING_COLUMNS = remaining_columns()


def now_text(rec, game):
    if rec is None:
        return "unplayed"
    text = f"{game.star_label(rec['stars'])} {rec['pct']}%" + (" FC" if rec["fc"] else "")
    if rec["speed"] != join.FULL_SPEED:
        text += f" @{rec['speed']}%"
    return text


# every played chart short of the target, nearest first
def evaluate(target, charts, game):
    label = "Song tier"
    scoped = [c for c in charts if c["current"] is not None]
    rows, tally = [], {}
    met = 0
    for c in charts:
        g = tally.setdefault(c["group"], {"Met": 0, "Short": 0, "Unplayed": 0})
        if c["current"] is None:
            g["Unplayed"] += 1
            continue
        if meets(target, c["current"]):
            met += 1
            g["Met"] += 1
            continue
        g["Short"] += 1
        distance, needs = gap(target, c, game)
        rows.append({
            "Target": target.name, "Title": c["title"], "Artist": c["artist"], "Charter": c["charter"],
            label: c["group"], "D": c["D"],
            "Now": now_text(c["current"], game), "Needs": needs, "SongPath": c["song_path"],
            "_played": distance is not None, "_dist": distance if distance is not None else 0.0,
        })
    columns = remaining_columns(label)
    remaining = pd.DataFrame(rows, columns=columns + ["_played", "_dist"])
    if not remaining.empty:
        remaining = remaining.assign(_d=remaining["D"])
        remaining = (remaining.sort_values(["_played", "_dist", "_d"], ascending=[False, True, True])
                     .reset_index(drop=True))
    by_group = pd.DataFrame([{label: g, **counts} for g, counts in
                             sorted(tally.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))])
    if not by_group.empty:
        # Met, Short and Unplayed (Complete / Incomplete / Unplayed) always shown, all 0s where none
        by_group = by_group[[label, "Met", "Short", "Unplayed"]]
    return TargetResult(name=target.name, scope=SCOPE,
                        total=len(scoped), met=met, remaining=remaining[columns], by_group=by_group, axis=label)

# charts that met a target between two evaluations of it
def goal_moves(before, after):
    if before.remaining.empty:
        return {}
    now = set(after.remaining["SongPath"]) if not after.remaining.empty else set()
    return {path: after.name for path in before.remaining["SongPath"] if path not in now}


# -------------------
# target definitions
# -------------------

@dataclasses.dataclass(frozen=True)
class Target:
    name: str
    stars: int = None        # at least this many stars
    fc: bool = False         # a full combo


SCOPE = "completed charts"   # what every target counts (the target tabs' lines, Session's target label)

TARGETS_CH = [Target("5★", stars=5), Target("6★", stars=6), Target("7★", stars=7), Target("FC", fc=True)]
TARGETS_YARG = [Target("5★", stars=5), Target("Gold", stars=GOLD), Target("FC", fc=True)]
