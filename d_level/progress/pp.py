"""
PP: dd, an osu!-style running total of best plays

displays in the report as NAME, the code calls it pp

PER PLAY
The D model run in reverse for one play gives its performance D, the D level that would expect exactly that result:

    perf D  = D x exp((ANCHOR - y) / SLOPE)          
    y       = log2(miss %) the play is read as
    dd      = K x D ** P x (perf D / D) ** Q

D       the play's effective D (d_model.effective_d: raised above 100% speed)
P       how much harder charts are worth: 3 (osu!'s exponent, aim and speed values use 4 x diff^3)
Q       how much accuracy is worth: 1, an FC is worth ~2.2x compared to 98% on the same chart
K       the scale, set where an FC on a D 33 chart (GH3 TTFAF) = 1,850 dd, osu!'s record no-miss play
        1,000 dd is equivalent to an FC on a D 27 (GH3 OGAP) or 99% on a D 31 chart (GH3 DWDTG)

READING A RESULT (y)
FC / 100%       one missed note's share, no better than d_model.FC_FLOOR (FC_MAX_RATIO x D)
YARG            the exact share of notes missed
Clone Hero      whole percents, rounded down
                95-98%: the middle of the range (log scale, as d_model.bounds)
                99%: read as CH_99 (0.65%) missed since A 99% is anything from 1 miss up to 1%
                the D level model puts a typical one at about 0.65%, since 99s mostly come on charts a bit below your level

TOTAL
    dd total = dd[1] + dd[2] x 0.95 + dd[3] x 0.95 ** 2 ...       (dd sorted best first)

The top ~40 plays make up 90% of the total, the 100th counts ~0.6%

No bonus for the number of charts played - osu! counts maps from one shared ranked pool, 
while in 5-fret almost every library is different, so a count would mostly reward a big library
"""

import dataclasses
import math

import numpy as np
import pandas as pd

from d_level.progress import d_model, level_fit

NAME = "dd"             # the unit's name in the report
P = 3.0                 # difficulty exponent (3 from osu's math)
Q = 1.0                 # accuracy exponent
K = 0.020592            # scale, w/ P = 3: an FC on a D 33 chart = 1,850 pp
DECAY = 0.95            # each play below the best counts for DECAY x the one above it
CH_99 = 0.65            # a Clone Hero 99% read as 0.65% of notes missed (matches d model)
FC_GAP = 0.5            # a result short of an FC reads at least half a doubling of misses worse than the chart's FC
TOP_ROWS = 100          # best plays listed on the pp tab


# ---------
# per play
# ---------

# log2(miss %) each result is read as
def miss_y(pct, fc, notes, exact=None):
    pct = np.asarray(pct, dtype=float)
    fc = np.asarray(fc, dtype=bool)
    one = d_model._one_note(notes)
    ex = np.full(len(pct), np.nan) if exact is None else np.asarray(exact, dtype=float)
    has_exact = np.isfinite(ex)
    fc_y = np.maximum(np.minimum(one, 0.0), d_model.FC_FLOOR)
    perfect = fc | (pct >= 100) | (has_exact & (100.0 - ex <= 1e-9))
    with np.errstate(divide='ignore', invalid='ignore'):
        whole = (np.log2(np.maximum(99.0 - pct, 1e-9)) + np.log2(np.maximum(100.0 - pct, 1e-9))) / 2
        nine9 = np.maximum(math.log2(CH_99), one)
        exact_y = np.log2(np.maximum(100.0 - ex, 1e-9))
    y = np.where(has_exact, exact_y, np.where(pct >= 99, nine9, whole))
    y = np.maximum(y, fc_y + FC_GAP)
    return np.where(perfect, fc_y, y)


# perf D / D for each result
def ratio(y):
    return np.exp((d_model.ANCHOR - np.asarray(y, dtype=float)) / d_model.SLOPE)


# pp from an effective D and a result's ratio
def worth(d, r):
    return K * np.asarray(d, dtype=float) ** P * np.asarray(r, dtype=float) ** Q


# each play's pp, for a plays table (level_fit.plays_all)
def play_pp(table):
    if table is None or not len(table):
        return pd.Series(dtype=float)
    notes = table['notes'] if 'notes' in table else pd.Series(np.nan, index=table.index)
    exact = table['exact'] if 'exact' in table else None
    y = miss_y(table['pct'], table['fc'], notes, exact)
    return pd.Series(worth(table['D'], ratio(y)), index=table.index)


# ------
# total
# ------

def weights(n):
    return DECAY ** np.arange(n)


def total(pp):
    s = np.sort(np.asarray(pp, dtype=float))[::-1]
    s = s[np.isfinite(s)]
    return float((s * weights(len(s))).sum())


# result text with YARG's exact %, and the speed above 100%
def result_text(pct, fc, exact=None, speed=None):
    if fc or exact is None or pd.isna(exact) or exact >= 100:
        text = d_model.result_text(pct, fc)
    else:
        text = f"{math.floor(float(exact) * 100) / 100:.2f}%"
    if speed is not None and not pd.isna(speed) and speed > 100:
        text += f" @{int(speed)}%"
    return text


def _results(table):
    return [result_text(p, f, e, s) for p, f, e, s in
            zip(table['pct'], table['fc'], table.get('exact', [None] * len(table)),
                table.get('speed', [None] * len(table)))]


PLAY_COLUMNS = ['Rank', 'Title', 'Artist', 'Charter', 'CalcTier', 'D', 'Result', 'pp', 'Weighted pp']


# every counted play, best first, with its weighted pp
def ranked(table, pp, tiers=None):
    if not len(table):
        return pd.DataFrame(columns=PLAY_COLUMNS)
    df = pd.DataFrame({'Title': table['title'], 'Artist': table['artist'],
                       'Charter': table['charter'], 'CalcTier': [(tiers or {}).get(i) for i in table.index],
                       'D': table['chart_D'], 'Result': _results(table), 'pp': pp}, index=table.index)
    df = df.sort_values('pp', ascending=False, kind='stable')
    df.insert(0, 'Rank', np.arange(1, len(df) + 1))
    df['Weighted pp'] = df['pp'] * weights(len(df))
    return df.reset_index(drop=True)[PLAY_COLUMNS]


# -------------------------
# session: what moved pp
# -------------------------

MOVED_COLUMNS = ['Moved pp', 'Level', 'Title', 'Artist', 'Charter', 'D', 'Before', 'After', 'pp']


def _same(a, b):
    def val(v):
        return None if v is None or pd.isna(v) else float(v)
    return all(val(a.get(c)) == val(b.get(c)) for c in ('pct', 'exact', 'speed')) and bool(a['fc']) == bool(b['fc'])


# plays that changed between 2 snapshots, largest pp move first
def moved(before, after, left_out=None):
    pp_after, pp_before = play_pp(after), play_pp(before)
    now = total(pp_after)
    rows = []
    for idx, a in after.iterrows():
        b = before.loc[idx] if idx in before.index else None
        if b is not None and _same(a, b):
            continue
        reverted = pp_after.drop(idx)
        if b is not None:
            reverted = pd.concat([reverted, pp_before.loc[[idx]]])
        was = result_text(b['pct'], b['fc'], b.get('exact'), b.get('speed')) if b is not None else \
            (left_out or {}).get(idx, 'unplayed')
        rows.append({'Moved pp': now - total(reverted), 'Level': str(a.get('level', '')).title() or None,
                     'Title': a['title'], 'Artist': a['artist'], 'Charter': a['charter'], 'D': a['chart_D'],
                     'Before': was, 'After': result_text(a['pct'], a['fc'], a.get('exact'), a.get('speed')),
                     'pp': pp_after.loc[idx]})
    df = pd.DataFrame(rows, columns=MOVED_COLUMNS)
    if not df.empty:
        df = df.sort_values('Moved pp', ascending=False, key=lambda s: s.abs(), kind='stable')
    return df


# -------------------------------------------
# what one result would add (the playlists)
# -------------------------------------------

# one result's pp on a chart of effective D
def result_pp(d, notes, pct, fc=False, exact=None):
    y = miss_y([pct], [fc], [notes if notes is not None and not pd.isna(notes) else np.nan],
               None if exact is None else [exact])[0]
    return float(worth(d, ratio(y)))


class Gains:
    """what one new result adds to the pp total, from the counted plays' pp

    A play is worth little unless it lands near the top of your list, so the playlists price max Expected (the top of
    a chart's Expected range, about one attempt in three)"""

    def __init__(self, pp_values):
        s = np.sort(np.asarray(pp_values, dtype=float))[::-1]
        self.s = s[np.isfinite(s)]
        self.w = weights(len(self.s) + 1)
        self.now = float((self.s * self.w[:len(self.s)]).sum())

    # the total's change when a chart's result goes from old pp (None: not counted yet) to new pp
    def gain(self, new, old=None):
        s = self.s
        if old is not None and len(s):
            s = np.delete(s, int(np.argmin(np.abs(s - old))))
        k = int((s > new).sum())
        after = (s[:k] * self.w[:k]).sum() + new * self.w[k] + (s[k:] * self.w[k + 1:len(s) + 1]).sum()
        return float(after) - self.now


# ------------
# report data
# ------------

@dataclasses.dataclass(frozen=True)
class PPSession:
    before: float
    after: float
    rows: pd.DataFrame          # plays that moved pp, largest first


@dataclasses.dataclass(frozen=True)
class PPReport:
    value: float                # the pp total
    change: float               # since the previous snapshot (None: nothing to compare)
    plays: pd.DataFrame         # every counted play, best first (PLAY_COLUMNS)
    trend: pd.DataFrame         # Snapshot, pp, Plays counted: oldest first
    by_level: dict              # {level: {'per_chart': pp by song path, 'per_key': pp by checksum}}
    session: PPSession          # None for <2 snapshots

    @property
    def counted(self):
        return len(self.plays)


def _by_level(table, pp):
    out = {}
    for lvl in set(table['level']) if len(table) else ():
        part = table['level'] == lvl
        per_chart = pd.Series(pp[part].to_numpy(), index=table.loc[part, 'song_path'].to_numpy())
        per_key = pd.Series(pp[part].to_numpy(), index=table.loc[part, 'key'].to_numpy())
        out[lvl] = {'per_chart': per_chart[~per_chart.index.duplicated()],
                    'per_key': per_key[~per_key.index.duplicated()]}
    return out


def _same_plays(a, b):
    if len(a) != len(b) or set(a.index) != set(b.index):
        return False
    cols = ['pct', 'fc', 'exact', 'speed']
    return a[cols].sort_index().fillna(-1).equals(b[cols].sort_index().fillna(-1))


# every history point's plays table: [(taken, kind, plays table)], oldest first
# the same points as D level's history (level_fit.report_parts), built from level_fit's public pieces
def history_tables(joins, score_file, history):
    charts = level_fit.charts_with_d(joins)
    points = []
    for when, sf, kind in level_fit.history_points(history, score_file):
        t = level_fit.plays_all(charts, sf)
        if kind == level_fit.DAY and not points and not len(t):
            continue
        if points and _same_plays(t, points[-1][2]):
            if points[-1][1] == level_fit.DAY:
                points.pop()
            elif kind == level_fit.DAY:
                continue
        points.append((when, kind, t))
    return points


# each chart's CalcTier by play index
def _tiers(joins):
    return {f"{lvl}|{c['song_path']}": c.get("group") for lvl, j in joins.items() for c in j.charts}


# pp for the report: the score file, its history and the joined levels (report.compute_report)
def report(joins, score_file, history):
    left_out = {}
    if len(history.sessions) >= 2:
        level_fit.plays_all(level_fit.charts_with_d(joins), history.sessions[-2][1], left_out)
    return from_history(history_tables(joins, score_file, history), left_out, _tiers(joins))


# pp from history points [(taken, kind, plays table)], oldest first
def from_history(points, left_out=None, tiers=None):
    totals = [total(play_pp(t)) for _when, _kind, t in points]
    trend = pd.DataFrame({'Snapshot': [w for w, _k, _t in points], 'pp': totals,
                          'Plays counted': [len(t) for _w, _k, t in points]})
    now = totals[-1] if totals else 0.0
    earlier = [v for (_w, kind, _t), v in zip(points[:-1], totals[:-1]) if kind != level_fit.DAY]
    change = now - earlier[-1] if earlier else None

    table = points[-1][2] if points else pd.DataFrame(columns=level_fit.PLAY_COLUMNS)
    pp = play_pp(table)
    session = None
    snaps = [t for _w, kind, t in points if kind == level_fit.SESSION]
    if len(snaps) >= 2:
        before, after = snaps[-2:]
        session = PPSession(total(play_pp(before)), total(play_pp(after)), moved(before, after, left_out))
    return PPReport(value=now, change=change, plays=ranked(table, pp, tiers), trend=trend,
                    by_level=_by_level(table, pp) if len(table) else {}, session=session)