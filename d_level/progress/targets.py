"""
TARGETS: progress toward the set targets, one chart per song at every level

the star targets:
    Clone Hero          5★, 6★, 7★, FC
    YARG / Rock Band 3  5★, Gold★, FC

each song counts once, on one chart: its highest level played at full speed
    a song with only slowed plays, or none, is unplayed
    RB3 Gold★: RB3 only grants gold stars on expert level plays

a song's count can drop when it moves up a level (Medium FC -> a first Hard play at 93%)
"+N new this session" counts the songs whose chart meets the target now and didn't in the previous score file
"""

import dataclasses

import pandas as pd

from d_level.clonehero.scoring_ch import solo_bonus_estimate
from d_level.levels import LEVELS
from d_level.progress import join
from d_level.values import is_missing
from d_level.yarg.scores_yarg import GOLD

# in Needs: the target needs Star Power the chart doesn't have
NO_SP = "no SP on chart"

# the tier column's name in tables
TIER = "CalcTier"


# ------------
# conditions
# ------------

def meets(target, rec):
    if rec is None:
        return False
    if target.stars is not None and rec["stars"] < target.stars:
        return False
    return not (target.fc and not rec["fc"])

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


# star threshold compares
def star_score(chart, rec):
    return rec["score"] - solo_bonus_estimate(chart.get("solo_bonus_max"), rec["pct"], rec["fc"])


# points to the next star for detail tab
def next_star_gap(row):
    if is_missing(row.get("Stars")) or is_missing(row.get("Score")):
        return None
    nxt = next((v for k in range(int(row["Stars"]) + 1, 8) if not is_missing(v := row.get(f"score_{k}"))), None)
    rec = {"score": int(row["Score"]), "pct": row.get("Pct"), "fc": row.get("FC")}
    return None if nxt is None else max(int(nxt) - star_score(row, rec), 0)

# score gap for stars
def star_gap(chart, rec, stars, game):
    base, target = chart.get("base"), (chart.get("thresholds") or {}).get(stars)
    if not base or not target or rec["score"] is None:
        return (stars - rec["stars"]) / 7, f"{game.star_label(stars)} (now {game.star_label(rec['stars'])})"
    need = target - star_score(chart, rec)
    if need <= 0:
        # set pre v1.1, ch score already over threshold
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

# each chart in this score file as current
def charts_for(joined, score_file):
    current = join.scope_scores(score_file, joined.level)
    return [{**c, "current": rec(join.result(current, c)[0])} for c in joined.charts]


def results_in(charts, score_file):
    return [rec(join.result(join.scope_scores(score_file, c["level"]), c)[0]) for c in charts]

# exclude <100% plays
def full_speed_only(c):
    return c if c["current"] is None or join.is_full_speed(c["current"]) else {**c, "current": None}

# one chart per song, highest level
def song_charts(by_level):
    songs = {}
    for lvl in LEVELS:
        for c in by_level.get(lvl, ()):
            songs.setdefault(c["song_path"], []).append(c)
    out = []
    for charts in songs.values():
        top = charts[::-1]
        pick = next((c for c in top if join.is_full_speed(c["current"])), None)
        out.append(pick if pick is not None else {**top[0], "current": None})
    return out

# the charts counted by targets (Expert charts only count for RB3 Gold★)
def target_charts(target, songs, by_level, game):
    if game.gold_expert_only and target.stars == GOLD:
        return [full_speed_only(c) for c in by_level.get(LEVELS[-1], ())]
    return songs


# -----------
# evaluation
# -----------

SCOPE = "songs"

# what a TargetResult is
STAR = "star"               # a star target
PLAYLIST = "playlist"       # Climb, Below expected, dd gains


@dataclasses.dataclass
class TargetResult:
    name: str
    total: int = None
    met: int = None
    remaining: pd.DataFrame = None
    since_last: int = None              # songs meeting the target since the previous snapshot
    by_group: pd.DataFrame = None       # per song CalcTier: Met, Short, Unplayed
    sections: list = None
    aside: tuple = None                 # CLIMB table
    lines: list = None
    kind: str = STAR                    # STAR or PLAYLIST
    newly: list = None                  # charts that newly meet the target


REMAINING_COLUMNS = ["Target", "Title", "Artist", "Charter", "Level", TIER, "D", "Now", "Needs", "SongPath"]


def now_text(rec, game):
    if rec is None:
        return "unplayed"
    text = f"{game.star_label(rec['stars'])} {rec['pct']}%" + (" FC" if rec["fc"] else "")
    if rec["speed"] != join.FULL_SPEED:
        text += f" @{rec['speed']}%"
    return text


# every played chart short of the target, nearest first
def evaluate(target, charts, game, before=None):
    scoped = [c for c in charts if c["current"] is not None]
    rows, tally, newly = [], {}, []
    met = 0
    for i, c in enumerate(charts):
        was = before is not None and join.is_full_speed(before[i]) and meets(target, before[i])
        g = tally.setdefault(c["group"], {"Met": 0, "Short": 0, "Unplayed": 0})
        if c["current"] is None:
            g["Unplayed"] += 1
            continue
        if meets(target, c["current"]):
            met += 1
            g["Met"] += 1
            if before is not None and not was:
                newly.append((c["song_path"], c["level"].title()))
            continue
        g["Short"] += 1
        distance, needs = gap(target, c, game)
        rows.append({
            "Target": target.name, "Title": c["title"], "Artist": c["artist"], "Charter": c["charter"],
            "Level": c["level"].title(), TIER: c["group"], "D": c["D"],
            "Now": now_text(c["current"], game), "Needs": needs, "SongPath": c["song_path"],
            "_played": distance is not None, "_dist": distance if distance is not None else 0.0,
        })
    remaining = pd.DataFrame(rows, columns=REMAINING_COLUMNS + ["_played", "_dist"])
    if not remaining.empty:
        remaining = remaining.assign(_d=remaining["D"])
        remaining = (remaining.sort_values(["_played", "_dist", "_d"], ascending=[False, True, True])
                     .reset_index(drop=True))
    by_group = pd.DataFrame([{TIER: g, **counts} for g, counts in
                             sorted(tally.items(), key=lambda kv: (kv[0] is None, kv[0] or 0))])
    if not by_group.empty:
        by_group = by_group[[TIER, "Met", "Short", "Unplayed"]]
    return TargetResult(name=target.name, total=len(scoped), met=met, remaining=remaining[REMAINING_COLUMNS],
                        by_group=by_group,
                        since_last=None if before is None else len(newly),
                        newly=None if before is None else newly)


# every star target in tab order
def evaluate_all(game, by_level, before_file=None):
    songs = song_charts(by_level)
    results, newly = [], {}
    for t in game.targets:
        charts = target_charts(t, songs, by_level, game)
        result = evaluate(t, charts, game, results_in(charts, before_file) if before_file is not None else None)
        for key in result.newly or ():
            newly.setdefault(key, []).append(t.name)
        results.append(result)
    return results, newly


# -------------------
# target definitions
# -------------------

@dataclasses.dataclass(frozen=True)
class Target:
    name: str
    stars: int = None
    fc: bool = False

TARGETS_CH = [Target("5★", stars=5), Target("6★", stars=6), Target("7★", stars=7), Target("FC", fc=True)]
TARGETS_YARG = [Target("5★", stars=5), Target("Gold★", stars=GOLD), Target("FC", fc=True)]