"""
JOIN: putting together the library table + the score file into per-chart results for the report

Scores join based on game specific checksums (MD5 for CH, SHA1 for YARG)
    - the same key in two folders only counts once
    - a score matching nothing is counted or shown (deleted songs with scores)
    - only lead guitar at known EMHX levels is joined
    - .sng songs are joined using the notes checksum under the container (alt checksum)
    - a score on any copy of a chart joins to its one row, the best one counts (FC, then %, then score)

YARG & CH scores are read into the same score model
YARG entries also carries a more specific play count, exact % hit, and engine preset
"""

import dataclasses
import functools

import pandas as pd

from d_level import levels, score_model
from d_level.library.table import PARSE_FAILED, UNREADABLE
from d_level.progress import official
from d_level.values import as_int, is_missing

FULL_SPEED = 100

# 100% speed or faster counts
def is_full_speed(entry):
    if entry is None:
        return False
    speed = entry.get("speed")
    return speed is not None and not pd.isna(speed) and speed >= FULL_SPEED


def speed_tag(speed):
    return "" if is_missing(speed) or speed == FULL_SPEED else f" @{int(speed)}%"


def has_d(chart):
    return not is_missing(chart["D"]) and chart["D"] > 0

# each song's charts, lowest level first
def by_song(by_level):
    songs = {}
    for lvl in levels.LEVELS:
        for c in by_level.get(lvl, ()):
            songs.setdefault(c["song_path"], []).append(c)
    return songs


def _split_keys(value):
    return value.split() if isinstance(value, str) else []

# library csv checksums into game view keys
def keyed(table, key, alt, as_str=True):
    df = table.copy()
    for col in (key, alt):
        if col not in df:
            df[col] = ""
    df["key"] = df[key].fillna("").astype(str) if as_str else df[key].fillna("")
    df["key_alt"] = df[alt].fillna("").astype(str) if as_str else df[alt].fillna("")
    df["copy_keys"] = [_split_keys(v) for v in df["copy_keys"]] if "copy_keys" in df else [[] for _ in range(len(df))]
    return df

# CHART_DISPLAY: source or charter
def with_credit(library, display="charter"):
    charter, release = (library[c].fillna("").astype(str) if c in library else pd.Series("", index=library.index)
                        for c in ("charter", "release"))
    return library.assign(credit=release if display == "source" else charter.where(charter != "", release))


# unanalyzed.csv reasons for a song the library has but couldn't read (table.py writes them)
UNANALYZABLE = (UNREADABLE, PARSE_FAILED)


@dataclasses.dataclass
class Joined:
    level: str
    detail: pd.DataFrame        # every library row w/ score columns, dupes tagged
    live: pd.DataFrame          # detail deduped
    completed: pd.DataFrame     # every completed song (analyzed + unanalyzed), one row each
    counts: dict

    @functools.cached_property
    def charts(self):
        used = [c for c in CHART_COLUMNS if c in self.live]
        return [{**chart_record(row), "level": self.level} for row in self.live[used].to_dict("records")]

# the live columns a chart record reads
CHART_COLUMNS = ("song_path", "key", "key_alt", "copy_keys", "title", "artist", "charter", "credit", "D", "note_count",
                 "song_tier", "base_score", "score_3", "score_4", "score_5", "score_6", "score_7", "fc_no_sp",
                 "sp_phrases", "solo_bonus_max")


def chart_record(row):
    return {
        "song_path": row["song_path"], "key": row["key"], "key_alt": row["key_alt"],
        "copy_keys": row.get("copy_keys") or (), "title": row.get("title", ""), "artist": row.get("artist", ""),
        "charter": row.get("credit", row.get("charter", "")), "D": row.get("D"), "notes": row.get("note_count"),
        "group": official.song_or_chart_tier(row.get("song_tier"), row.get("D")),
        "base": as_int(row.get("base_score")),
        "thresholds": {k: as_int(row.get(f"score_{k}")) for k in (3, 4, 5, 6, 7) if as_int(row.get(f"score_{k}"))},
        "fc_no_sp": as_int(row.get("fc_no_sp")),
        "sp_phrases": as_int(row.get("sp_phrases")),
        "solo_bonus_max": as_int(row.get("solo_bonus_max")),
    }


# {key: score entry} for lead guitar at one level
def scope_scores(score_file, level):
    code, difficulty = score_model.LEAD, levels.index(level)
    scopes = score_file.scopes
    if (code, difficulty) not in scopes:
        scopes[(code, difficulty)] = {k: entry for (k, c, d), entry in score_file.lookup.items()
                                      if c == code and d == difficulty}
    return scopes[(code, difficulty)]


def _rank(entry):
    return (bool(entry.get("fc")), entry.get("pct") or 0, entry.get("score") or 0)


# a row's keys that have a score
def scored_keys(scores_by_key, key, alt, copies=()):
    return [k for k in dict.fromkeys([key, alt, *(copies or ())]) if k and k in scores_by_key]


# a row's keys that have a score, and the best one
def pick(scores_by_key, key, alt, copies=()):
    matched = scored_keys(scores_by_key, key, alt, copies)
    if not matched:
        return None, None
    best = max(matched, key=lambda k: _rank(scores_by_key[k]))
    return scores_by_key[best], best

# a chart record's best score entry and its key (None, None: unplayed)
def result(scores_by_key, chart):
    return pick(scores_by_key, chart["key"], chart["key_alt"], chart["copy_keys"])


def join_scope(library, unanalyzed, score_file, level):
    lib = library[library["level"] == level].copy()
    lib["key"] = lib["key"].fillna("")
    lib["key_alt"] = lib["key_alt"].fillna("")
    if "copy_keys" not in lib:
        lib["copy_keys"] = [[] for _ in range(len(lib))]
    lib = lib.sort_values(["key", "song_path"])
    lib["Dupe"] = lib["key"].ne("") & lib.duplicated(subset="key", keep="first")
    miss = unanalyzed[unanalyzed["level"] == level].copy()
    for col in ("key", "key_alt"):
        miss[col] = miss[col].fillna("")
    if "copy_keys" not in miss:
        miss["copy_keys"] = [[] for _ in range(len(miss))]

    by_key = scope_scores(score_file, level)

    used, attached = set(), []
    for path, k, alt, copies in zip(lib["song_path"], lib["key"], lib["key_alt"], lib["copy_keys"]):
        entry, _key = pick(by_key, k, alt, copies)
        used.update(scored_keys(by_key, k, alt, copies))
        attached.append(entry)

    detail = lib.copy()
    detail["Played"] = [e is not None for e in attached]
    for col, key in (("Score", "score"), ("Stars", "stars"), ("Pct", "pct"), ("FC", "fc"), ("Speed", "speed"),
                     ("Plays", "plays"), ("Pct exact", "pct_exact"), ("Preset", "preset")):
        detail[col] = [e[key] if e else None for e in attached]

    reason_by_key = {}
    for k, alt, copies, reason in zip(miss["key"], miss["key_alt"], miss["copy_keys"], miss["reason"]):
        for one in (k, alt, *copies):
            if one:
                reason_by_key.setdefault(one, reason)
    unmatched = pd.DataFrame([{"Reason": reason_by_key.get(k, "Not in library"), "Stars": entry["stars"],
                               "FC": entry["fc"], "Pct": entry["pct"],
                               "Speed": entry["speed"], "Plays": entry["plays"]}
                              for k, entry in by_key.items() if k not in used],
                             columns=["Reason", "Stars", "FC", "Pct", "Speed", "Plays"])

    live = detail[~detail["Dupe"]]
    analyzed_played = live.loc[live["Played"], ["Stars", "FC", "Pct", "Speed", "Plays", "duration_s"]].copy()
    analyzed_played["Source"] = "analyzed"
    unparsed = unmatched[unmatched["Reason"].isin(UNANALYZABLE)][["Stars", "FC", "Pct", "Speed", "Plays"]].copy()
    unparsed["duration_s"] = None
    unparsed["Source"] = "unparsed"
    frames = [f for f in (analyzed_played, unparsed) if not f.empty]
    completed = pd.concat(frames, ignore_index=True) if frames else analyzed_played

    unanalyzable = int(miss["reason"].isin(UNANALYZABLE).sum())
    counts = {
        "folders": lib["song_path"].nunique() + miss["song_path"].nunique(),
        "analyzed": len(live),
        "unanalyzable": unanalyzable,
        "songs": len(live) + unanalyzable,       # songs with this part, parsed or not
        "not_in_library": int((unmatched["Reason"] == "Not in library").sum()) if not unmatched.empty else 0,
    }
    return Joined(level, detail, live, completed, counts)