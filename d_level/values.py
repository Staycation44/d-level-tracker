"""
VALUES: reading table cells: missing (None, NaN or NA), whole numbers, number columns, and shares for display
"""

import math

import numpy as np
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

# a column as numbers
def number_column(df, col):
    return pd.to_numeric(df[col], errors="coerce") if col in df else pd.Series(np.nan, index=df.index)

# % for display, rounded down
def floor_share(part, whole, decimals=1):
    if not whole:
        return 0.0
    step = 10 ** (decimals + 2)
    return math.floor(part * step / whole + 1e-9) / step