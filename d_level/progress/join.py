"""
JOIN: putting together the library table + the score file into per-chart results for the report

Scores join based on game specific checksums (MD5 for CH, SHA1 for YARG)
    - the same key in two folders only counts once
    - a score matching nothing is counted or shown (deleted songs with scores)
    - only lead guitar at known EMHX levels is joined
    - .sng songs are joined using the notes checksum under the container (alt checksum)

YARG & CH scores are read into the same score model
YARG entries also carries a more specific play count, exact % hit, and engine preset
"""

import dataclasses

import pandas as pd

from d_level import levels
from d_level import score_model

FULL_SPEED = 100

# 100% speed or faster counts
def is_full_speed(entry):
    if entry is None:
        return False
    speed = entry.get("speed")
    return speed is not None and not pd.isna(speed) and speed >= FULL_SPEED

# library csv checksums into game view keys
def keyed(table, key, alt, as_str=True):
    df = table.copy()
    for col in (key, alt):
        if col not in df:
            df[col] = ""
    df["key"] = df[key].fillna("").astype(str) if as_str else df[key].fillna("")
    df["key_alt"] = df[alt].fillna("").astype(str) if as_str else df[alt].fillna("")
    return df

UNANALYZABLE = ("Unreadable file", "Parse failed")


@dataclasses.dataclass
class Joined:
    level: str
    detail: pd.DataFrame        # every library row w/ score columns, dupes tagged
    live: pd.DataFrame          # detail deduped
    completed: pd.DataFrame     # every completed song (analyzed + unanalyzed), one row each
    counts: dict

# {(key, code, difficulty): {score fields + plays}}, once per ScoreFile for many report readers
def score_lookup(score_file):
    return score_file.lookup


# {key: score entry} for lead guitar at one level
def scope_scores(score_file, level):
    code, difficulty = score_model.LEAD, levels.index(level)
    scopes = score_file.scopes
    if (code, difficulty) not in scopes:
        scopes[(code, difficulty)] = {k: entry for (k, c, d), entry in score_lookup(score_file).items()
                                      if c == code and d == difficulty}
    return scopes[(code, difficulty)]


def pick(scores_by_key, key, alt):
    if key and key in scores_by_key:
        return scores_by_key[key], key
    if alt and alt in scores_by_key:
        return scores_by_key[alt], alt
    return None, None



def join_scope(library, unanalyzed, score_file, level):
    lib = library[library["level"] == level].copy()
    lib["key"] = lib["key"].fillna("")
    lib["key_alt"] = lib["key_alt"].fillna("")
    lib = lib.sort_values(["key", "song_path"])
    lib["Dupe"] = lib["key"].ne("") & lib.duplicated(subset="key", keep="first")
    miss = unanalyzed[unanalyzed["level"] == level].copy()
    for col in ("key", "key_alt"):
        miss[col] = miss[col].fillna("")

    by_key = scope_scores(score_file, level)

    used, attached = set(), []
    for path, k, alt in zip(lib["song_path"], lib["key"], lib["key_alt"]):
        entry, used_key = pick(by_key, k, alt)
        if used_key:
            used.add(used_key)
        attached.append(entry)

    detail = lib.copy()
    detail["Played"] = [e is not None for e in attached]
    for col, key in (("Score", "score"), ("Stars", "stars"), ("Pct", "pct"), ("FC", "fc"), ("Speed", "speed"),
                     ("Plays", "plays"), ("Pct exact", "pct_exact"), ("Preset", "preset")):
        detail[col] = [e[key] if e else None for e in attached]

    reason_by_key = {}
    for k, alt, reason in zip(miss["key"], miss["key_alt"], miss["reason"]):
        for one in (k, alt):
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
        "no_part": int((miss["reason"] == "No part").sum()),
        "analyzed": len(live),
        "unanalyzable": unanalyzable,
        "songs": len(live) + unanalyzable,       # songs with this part, parsed or not
        "duplicates": int(detail["Dupe"].sum()),
        "not_in_library": int((unmatched["Reason"] == "Not in library").sum()) if not unmatched.empty else 0,
    }
    return Joined(level, detail, live, completed, counts)