"""
PLAYS: the results D Level and dd count, at every point of the score history

Both read these tables and neither needs the other: 
    D Level fits a curve to them (level_fit.py)
    dd adds them up (pp.py)
"""

import numpy as np
import pandas as pd

from d_level.levels import LEVELS
from d_level.progress import d_model, join

# the plays table's columns
PLAY_COLUMNS = ['song_path', 'title', 'artist', 'charter', 'key', 'D', 'chart_D', 
                'speed', 'notes', 'pct', 'fc', 'exact', 'result', 'level', 'tier']


# -----------
# Plays data
# -----------

# why a stored result doesn't count (<100% speed)
def left_out_text(entry):
    speed = entry.get('speed')
    result = d_model.result_text(entry['pct'], bool(entry.get('fc')))
    if speed is not None and not pd.isna(speed) and not join.is_full_speed(entry):
        return f"{result} @{int(speed)}%"
    return None

# a counted result as text, with its speed when above 100%
def play_text(pct, fc, speed=None):
    result = d_model.result_text(pct, fc)
    if speed is not None and not pd.isna(speed) and speed > join.FULL_SPEED:
        return f"{result} @{int(speed)}%"
    return result

def _has_d(chart):
    d = chart['D']
    return not (d is None or pd.isna(d) or d <= 0)

# every level's charts with a D score
def charts_with_d(joins):
    return {lvl: [c for c in j.charts if _has_d(c)] for lvl, j in joins.items()}


# one level's counted plays
def plays(charts, score_file, level, left_out=None):
    by_key = join.scope_scores(score_file, level)
    rows, seen = [], set()
    for c in charts:
        entry, key = join.result(by_key, c)
        path, d, notes = c['song_path'], c['D'], c['notes']
        if entry is None or entry.get('pct') is None or key in seen:
            continue
        why = left_out_text(entry)
        if why is not None:
            if left_out is not None:
                left_out.setdefault(path, why)
            continue
        seen.add(key)
        fc = bool(entry.get('fc'))
        exact = entry.get('pct_exact')
        speed = entry.get('speed')
        rows.append({'song_path': path, 'title': c['title'], 'artist': c['artist'], 'charter': c['charter'],
                     'key': key, 'D': d_model.effective_d(d, speed), 'chart_D': float(d),
                     'speed': float(speed) if speed is not None and not pd.isna(speed) else np.nan,
                     'notes': float(notes) if notes is not None and not pd.isna(notes) else np.nan,
                     'pct': int(entry['pct']), 'fc': fc,
                     'exact': float(exact) if exact is not None and not pd.isna(exact) else np.nan,
                     'result': play_text(entry['pct'], fc, speed), 'level': level, 'tier': c['group']})
    return pd.DataFrame(rows, columns=PLAY_COLUMNS).set_index('song_path')

# every level's counted plays together
def plays_all(charts, score_file, left_out=None):
    frames = []
    for lvl in LEVELS:
        if not charts.get(lvl):
            continue
        mine = {} if left_out is not None else None
        t = plays(charts[lvl], score_file, lvl, mine)
        if mine:
            left_out.update({f"{lvl}|{path}": why for path, why in mine.items()})
        if len(t):
            t = t.reset_index()
            t.index = t['level'] + '|' + t['song_path']
            frames.append(t)
    if not frames:
        return pd.DataFrame(columns=PLAY_COLUMNS)
    return pd.concat(frames)


# no change
def _same_plays(a, b):
    if len(a) != len(b) or set(a.index) != set(b.index):
        return False
    cols = ['pct', 'fc', 'exact', 'speed']
    return a[cols].sort_index().fillna(-1).equals(b[cols].sort_index().fillna(-1))

SESSION, CURRENT, DAY = 'session', 'current', 'day'

# the history's points in time order: snapshots, YARG's days, and the current scores
def history_points(history, score_file):
    points = [(when, sf, SESSION) for when, sf in history.sessions]
    if not points or points[-1][1] != score_file:
        points.append((None, score_file, CURRENT))
    points += [(when, sf, DAY) for when, sf in history.days]
    last = max((p[0] for p in points if p[0] is not None), default=None)
    points.sort(key=lambda p: (p[0] is None, p[0] or last, p[2] != DAY))   # a snapshot after a day at a tie
    return points


# each history point's plays:
def history_tables(joins, score_file, history):
    charts, points = charts_with_d(joins), []
    for when, sf, kind in history_points(history, score_file):
        t = plays_all(charts, sf)
        if kind == DAY and not points and not len(t):
            continue
        if points and _same_plays(t, points[-1][3]):
            if points[-1][2] == DAY:
                points.pop()
            elif kind == DAY:
                continue
        points.append((when, sf, kind, t))
    return points


# the session before's results that didn't count
def left_out(joins, history):
    out = {}
    if len(history.sessions) >= 2:
        plays_all(charts_with_d(joins), history.sessions[-2][1], out)
    return out


# the last two sessions' places in the points
def last_sessions(points):
    at = [i for i, p in enumerate(points) if p[2] == SESSION]
    return at[-2:] if len(at) >= 2 else None
