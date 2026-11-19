"""
VALUES: reading a table cell: missing (None, NaN or NA), or a whole number
"""

import pandas as pd


# None, NaN or N/A
def is_missing(value):
    if value is None:
        return True
    try:
        return bool(pd.isna(value))
    except (TypeError, ValueError):
        return False

# whole number or None when cell missing
def as_int(value):
    return None if is_missing(value) else int(value)
