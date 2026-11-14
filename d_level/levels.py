"""
LEVELS: the four lead guitar levels
"""

LEVELS = ("easy", "medium", "hard", "expert")


def index(level):
    return LEVELS.index(level)


def level_above(level):
    i = LEVELS.index(level)
    return LEVELS[i + 1] if i + 1 < len(LEVELS) else None
