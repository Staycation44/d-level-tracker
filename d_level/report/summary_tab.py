"""
SUMMARY: the tables and headline KPIs behind the Charts tab
"""

import math

import pandas as pd

from d_level.columns import D_LEVEL
from d_level.progress import join
from d_level.progress.official import tier_position
from d_level.report.detail_tab import ACCURACY_ORDER
from d_level.report.theme import (
    CALCTIER,
    COUNT,
    PCT,
    TIER_FORMAT,
    YOUR_D_CHANGE,
    YOUR_D_DECIMALS,
)


def share(part, whole):
    return part / whole if whole else 0.0

# % for display, rounded down
def floor_share(part, whole, decimals=1):
    if not whole:
        return 0.0
    step = 10 ** (decimals + 2)
    return math.floor(part * step / whole + 1e-9) / step


def fc_count(completed):
    return int(completed['FC'].sum()) if len(completed) else 0


def count_passed(completed):
    return sum(join.is_full_speed({'speed': speed}) for speed in completed['Speed'])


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
def star_table(completed, songs, game):
    rows = []
    for value in game.star_values:
        subset = completed[completed['Stars'] == value]
        rows.append({
            'Stars': game.star_label(value),
            'Songs': len(subset),
            '% completed': share(len(subset), len(completed)),
            '% of songs': share(len(subset), songs),
            'FCs': int(subset['FC'].sum()),
        })
    unplayed = songs - len(completed)
    rows.append({'Stars': 'Unplayed', 'Songs': unplayed, '% completed': None,
                 '% of songs': share(unplayed, songs), 'FCs': None})
    return pd.DataFrame(rows)


def _by_tier(live):
    return sorted(live.groupby('CalcTier'), key=lambda kv: kv[0], reverse=True)


def coverage_table(live):
    rows = []
    for tier, group in _by_tier(live):
        played = int(group['Played'].sum())
        rows.append({'CalcTier': tier, 'Charts': len(group), 'Played': played,
                     'Remaining': len(group) - played, 'Played %': share(played, len(group))})
    return pd.DataFrame(rows, columns=['CalcTier', 'Charts', 'Played', 'Remaining', 'Played %'])


def mix_table(live, column, values, labeler=str):
    def counts(tier, scored):
        return {'CalcTier': tier, 'Played': len(scored),
                **{labeler(value): int((scored[column] == value).sum()) for value in values}}

    rows = [counts(tier, group[group['Played']]) for tier, group in _by_tier(live)]
    return pd.DataFrame(rows + [counts('All', live[live['Played']])])

# tables written unformatted to hidden Chart data tab
def summary_tables(j, live, game):
    return {
        'coverage': coverage_table(live),
        'stars': star_table(j.completed, j.counts['songs'], game),
        'star_mix': mix_table(live, 'Stars', game.star_values, game.star_label),
        'accuracy_mix': mix_table(live, 'Accuracy', ACCURACY_ORDER),
    }