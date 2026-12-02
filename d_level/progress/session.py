"""
SESSION: what changed between the two most recent snapshots

Each song in the library that changed gets one row:
    New completion      no score in previous snap, scored in current snap
    New pass            <100% speed score in previous snap, 100%+ speed score in current
    New FC              song FCed in current snap vs previous
    Stars up            +star(s) in current snap vs previous
    Accuracy up         +% in current snap vs previous
    Score up            +score in current snap vs previous
    No new best         play count increase, but no better stars/accuracy/speed/score recorded

WORKING LEVEL: the EMHX level you've been playing, which the report follows

    qualifying chart    one whose full-speed result is new or improved since the snapshot before
    working level       after each snapshot, the level with the most qualifying charts in that session, as long as
                        it has at least MIN_ACTIVE (a tie goes to the higher level)
    a quiet session     no level reaches MIN_ACTIVE: the previous snapshot's working level stands
    no history yet      fewer than 2 snapshots (and the history's first point): the highest level with any full-speed
                        result, else Expert

calculated from the snapshots every run, so no state is saved and dropping down a level adjusts automatically

settings.WORKING_LEVEL overrides
"""

import dataclasses
import itertools

import pandas as pd

from d_level import score_model
from d_level.progress import join, official, targets
from d_level.levels import LEVELS, level_above

# most notable first
KINDS = ["New FC", "Accuracy up", "Stars up", "Score up", "New completion", "New pass", "No new best"]
COLUMNS = ["Title", "Artist", "Charter", "Level", "Tier", "D", "Before", "After", "Changes"]


# improved results
def better_in(before, after):
    out = []
    if after["fc"] and not before["fc"]:
        out.append("New FC")
    if after["stars"] > before["stars"]:
        out.append("Stars up")
    if after["pct"] > before["pct"]:
        out.append("Accuracy up")
    if after["score"] > before["score"]:
        out.append("Score up")
    return out

@dataclasses.dataclass
class Session:
    rows: pd.DataFrame
    counts: dict
    note: str = ""


def changes(before, after):
    if after is None:
        return []
    if before is None:
        return ["New completion"]
    out = []
    if not targets.passes(before) and targets.passes(after):
        out.append("New pass")
    out += better_in(before, after)
    if not out and after["plays"] > before["plays"]:
        out.append("No new best")
    return sorted(out, key=KINDS.index)


# help exclude OOS plays
def other_parts(scopes, key, level):
    if scopes is None or not key:
        return False
    own = (score_model.LEAD, LEVELS.index(level))
    parts = set().union(*(s.get(key, set()) for s in scopes))
    return bool(parts - {own})


def compare(joined, before_file, after_file, game, scopes=None):
    level = joined.level
    b_scores = join.scope_scores(before_file, level)
    a_scores = join.scope_scores(after_file, level)
    rows = []
    for row in joined.live.to_dict("records"):
        key = (row["key"], row["key_alt"], row.get("copy_keys") or ())
        b_entry, b_key = join.pick(b_scores, *key)
        a_entry, a_key = join.pick(a_scores, *key)
        before, after = targets.rec(b_entry), targets.rec(a_entry)
        found = changes(before, after)
        if found == ["No new best"] and other_parts(scopes, a_key or b_key, level):
            continue
        if not found:
            continue
        rows.append({
            "Title": row.get("title", ""), "Artist": row.get("artist", ""),
            "Charter": row.get("charter", ""), "Level": level.title(),
            "Tier": official.song_or_chart_tier(row.get("song_tier"), row.get("D")), "D": row.get("D"),
            "Before": targets.now_text(before, game), "After": targets.now_text(after, game),
            "Changes": ", ".join(found),
            "_order": KINDS.index(found[0]), "_level": LEVELS.index(level) if level in LEVELS else -1,
        })
    df = pd.DataFrame(rows, columns=COLUMNS + ["_order", "_level"])
    return df


def _counts(df):
    counts = dict.fromkeys(KINDS, 0)
    for found in df["Changes"]:
        for kind in found.split(", "):
            counts[kind] += 1
    return counts

# every level's changes, most notable first, then the higher level, then the harder chart
def compare_all(joins, before_file, after_file, game):
    after_scopes = game.hooks.play_scopes(after_file)
    scopes = None if after_scopes is None else (game.hooks.play_scopes(before_file) or {}, after_scopes)
    frames = [f for f in (compare(j, before_file, after_file, game, scopes) for j in joins) if not f.empty]
    df = pd.concat(frames, ignore_index=True) if frames else pd.DataFrame(columns=COLUMNS + ["_order", "_level"])
    if not df.empty:
        df = df.sort_values(["_order", "_level", "D"], ascending=[True, False, False], kind="stable")
    return df[COLUMNS].reset_index(drop=True), _counts(df)

# key back to song
def goal_keys(live, newly):
    if not newly:
        return {}
    keyed = live.set_index("song_path")[["title", "artist", "charter", "D"]]
    return {tuple(keyed.loc[path]): ", ".join(names) for path, names in newly.items() if path in keyed.index}


def latest(joins, snaps, game):
    if len(snaps) < 2:
        return Session(pd.DataFrame(columns=COLUMNS), dict.fromkeys(KINDS, 0),
                       "Session needs two snapshots to compare results")
    rows, counts = compare_all(joins, snaps[-2].load(), snaps[-1].load(), game)
    return Session(rows, counts)


# --------------
# working level
# --------------

# plays a level needs in one session to be marked as active
MIN_ACTIVE = 3


def improved(before, after):
    if not join.is_full_speed(after):
        return False
    if not join.is_full_speed(before):
        return True
    return bool(better_in(before, after))


def active_results(before_file, after_file, level):
    before = join.scope_scores(before_file, level) if before_file is not None else {}
    after = join.scope_scores(after_file, level)
    return sum(improved(before.get(md5), entry) for md5, entry in after.items())


def full_speed_completed(score_file, level):
    return sum(join.is_full_speed(e) for e in join.scope_scores(score_file, level).values())

# for fresh starts / limited plays
def starting_level(score_file, levels):
    found = [lvl for lvl in levels if full_speed_completed(score_file, lvl)]
    return max(found or levels, key=LEVELS.index)

# level with most qualifying charts in one session
def pick_level(counts, levels):
    best = max(levels, key=lambda lvl: (counts[lvl], LEVELS.index(lvl)))
    return best if counts[best] >= MIN_ACTIVE else None


def history(files, levels):
    if not files:
        return []
    out = [starting_level(files[0], levels)]
    for before, after in itertools.pairwise(files):
        counts = {lvl: active_results(before, after, lvl) for lvl in levels}
        out.append(pick_level(counts, levels) or out[-1])
    return out


def working_level(files, override="auto"):
    levels = list(LEVELS)
    if override and override != "auto":
        return override
    if len(files) < 2:
        return starting_level(files[-1], levels) if files else levels[-1]
    return history(files, levels)[-1]

# levels that get a detail tab: auto is the working level and the next one up (Expert alone at Expert)
def detail_levels(working, setting="auto"):
    if setting is None or setting == "auto":
        chosen = {working}
        if level_above(working):
            chosen.add(level_above(working))
    else:
        if isinstance(setting, str):
            setting = [setting]
        chosen = set(setting) | {working}
    return [lvl for lvl in LEVELS if lvl in chosen]


def report_levels(settings, scores, reader, level=None):
    files = (score_model.load_readable(score_model.list_snapshots(scores.snapshot_dir, reader))[1]
             if scores.snapshot_dir else [])
    if not files or files[-1] != scores.score_file:
        files.append(scores.score_file)
    working = working_level(files, level or settings.WORKING_LEVEL)
    return working, detail_levels(working, settings.DETAIL_LEVELS)