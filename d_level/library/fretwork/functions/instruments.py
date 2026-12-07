"""
INSTRUMENTS: Truncated instrument definitions
lead guitar (five-fret), its .mid track names, .chart sections and .mid pitch blocks per level
song.ini difficulty tag and open-note support (from TheNathannator's GuitarGame_ChartFormats documentation)
"""

INSTRUMENT_KEYS = ['guitar']

DISPLAY_NAMES = {'guitar': 'Lead Guitar'}

LEVEL_KEYS = ['easy', 'medium', 'hard', 'expert']

LEVEL_DISPLAY_NAMES = {
    'easy':   'Easy',
    'medium': 'Medium',
    'hard':   'Hard',
    'expert': 'Expert',
}

MID_TRACK_NAMES = {'guitar': ['PART GUITAR', 'T1 GEMS']}

MID_PITCH_BASE = {
    'expert': 96,
    'hard':   84,
    'medium': 72,
    'easy':   60,
}

CHART_BASE_SECTIONS = {'guitar': ['Single']}

CHART_SECTIONS = {
    instrument_key: {
        level_key: [f'{LEVEL_DISPLAY_NAMES[level_key]}{base}' for base in bases]
        for level_key in LEVEL_KEYS
    }
    for instrument_key, bases in CHART_BASE_SECTIONS.items()
}

# parts that aren't parsed, but make a file a song rather than a parse error
SKIPPED_MID_TRACKS = ('PART GUITAR COOP', 'PART RHYTHM', 'PART BASS', 'PART KEYS', 'PART DRUMS')
SKIPPED_CHART_SECTIONS = tuple(f'{LEVEL_DISPLAY_NAMES[level_key]}{base}'
                               for base in ('DoubleGuitar', 'DoubleRhythm', 'DoubleBass', 'SingleBass', 'Keyboard',
                                            'Drums')
                               for level_key in LEVEL_KEYS)

# the other parts YARG checks for a five-fret guitar player's unison Star Power (.mid)
UNISON_MID_TRACKS = (
    ('PART BASS',),
    ('PART KEYS',),
    ('PART GUITAR COOP GHL',),
    ('PART RHYTHM GHL',),
    ('PART BASS GHL',),
    ('PART KEYS GHL',),
    ('PART DRUMS',),
    ('PART REAL_KEYS_E', 'PART REAL_KEYS_M', 'PART REAL_KEYS_H', 'PART REAL_KEYS_X'),
)

# same for .chart
UNISON_CHART_PARTS = ('DoubleBass', 'Keyboard', 'GHLCoop', 'GHLRhythm', 'GHLBass', 'GHLKeys', 'Drums')

DIFF_TAGS = {'guitar': 'diff_guitar'}

OPEN_BIT = 7

SUPPORTS_OPEN_NOTES = {'guitar': True}


def level_matrix(counts, levels=None, skip_empty=False):
    levels = list(levels) if levels is not None else list(LEVEL_KEYS)
    if not levels:
        return ''

    name_width = max(len(DISPLAY_NAMES[key]) for key in INSTRUMENT_KEYS)
    labels = [LEVEL_DISPLAY_NAMES[level] for level in levels]
    col_width = max(max(len(label) for label in labels), 5) + 2

    lines = [" " * (name_width + 4) + "".join(label.rjust(col_width) for label in labels)]

    for instrument_key in INSTRUMENT_KEYS:
        row = counts[instrument_key]
        if skip_empty and not any(row[level] for level in levels):
            continue
        lines.append(
            f"    {DISPLAY_NAMES[instrument_key]:<{name_width}}"
            + "".join(str(row[level]).rjust(col_width) for level in levels)
        )

    return "\n".join(lines)