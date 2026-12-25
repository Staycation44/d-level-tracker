"""
GRAPHS DATA: the tables and headline KPIs behind the Graphs tab
"""

import math

import pandas as pd

from d_level.columns import CALCTIER, D_LEVEL
from d_level.levels import LEVELS
from d_level.progress import results
from d_level.progress.official import tier_position
from d_level.report.detail_tab import ACCURACY_ORDER
from d_level.report.theme import (
    COUNT,
    PCT,
    TIER_FORMAT,
    YOUR_D_CHANGE,
    YOUR_D_DECIMALS,
)
from d_level.values import floor_share


def share(part, whole):
    return part / whole if whole else 0.0


def fc_count(completed):
    return int(completed['FC'].sum()) if len(completed) else 0


def count_passed(completed):
    return sum(results.is_full_speed({'speed': speed}) for speed in completed['Speed'])


# header caption's first part (library data)
def library_line(counts):
    return f"Library {counts['folders']:,} songs"

# Completion and FC % rounded down
def headline(completed, counts, passed=None):
    fcs = fc_count(completed)
    songs = counts['songs']
    strip = [
        ('Songs', songs, COUNT, 'songs'),
        ('Completed', len(completed), COUNT, 'songs'),
    ]
    if passed is not None and passed != len(completed):
        strip.append(('Passed', passed, COUNT, 'songs'))
    return strip + [
        ('Unplayed', songs - len(completed), COUNT, 'songs'),
        ('Completion', floor_share(len(completed), songs), PCT, 'songs'),
        ('FCs', fcs, COUNT, 'fc'),
        ('FC %', floor_share(fcs, len(completed)), PCT, 'fc'),
    ]


def playtime_headline(pt):
    if not pt:
        return []
    return [('Plays', pt['plays'], COUNT, 'plays'), ('Playtime', pt['hours'], '"~"#,##0" h"', 'plays')]


def your_d_headline(yd):
    v = None if math.isnan(yd.value) else yd.value
    fmt = f'"≥ "{YOUR_D_DECIMALS}' if yd.floor else YOUR_D_DECIMALS
    tier_fmt = f'"≥ "{TIER_FORMAT}' if yd.floor else TIER_FORMAT
    return [(D_LEVEL, v, fmt, 'level'), (CALCTIER, None if v is None else tier_position(v), tier_fmt, 'level'),
            ('D Δ', yd.change, YOUR_D_CHANGE, 'level')]


# -------
# Tables
# -------

def _by_tier(live):
    return sorted(live.groupby(CALCTIER), key=lambda kv: kv[0], reverse=True)


def coverage_table(live):
    rows = []
    for tier, group in _by_tier(live):
        played = int(group['Played'].sum())
        rows.append({CALCTIER: tier, 'Charts': len(group), 'Played': played,
                     'Remaining': len(group) - played, 'Played %': share(played, len(group))})
    return pd.DataFrame(rows, columns=[CALCTIER, 'Charts', 'Played', 'Remaining', 'Played %'])


def mix_table(live, column, values, labeler=str):
    def counts(tier, scored):
        return {CALCTIER: tier, 'Played': len(scored),
                **{labeler(value): int((scored[column] == value).sum()) for value in values}}

    rows = [counts(tier, group[group['Played']]) for tier, group in _by_tier(live)]
    return pd.DataFrame(rows + [counts('All', live[live['Played']])])

COMPLETION_COLUMNS = ["Level", "Songs", "Completed", "Completion"]


# EMHX Completion: per-level songs and completed, a result at a higher level counting for the levels below
def level_table(songs):
    rows = []
    for i, lvl in enumerate(LEVELS):
        here = [charts for charts in songs.values() if any(c["level"] == lvl for c in charts)]
        if not here:
            continue
        above = [[c for c in charts if LEVELS.index(c["level"]) >= i] for charts in here]
        done = sum(any(c["current"] is not None for c in charts) for charts in above)
        rows.append({"Level": lvl.title(), "Songs": len(here), "Completed": done,
                     "Completion": floor_share(done, len(here))})
    return pd.DataFrame(rows, columns=COMPLETION_COLUMNS)


# tables written unformatted to hidden Graph Data tab
def graph_tables(j, live, game):
    return {
        'coverage': coverage_table(live),
        'star_mix': mix_table(live, 'Stars', game.star_values, game.star_label),
        'accuracy_mix': mix_table(live, 'Accuracy', ACCURACY_ORDER),
    }