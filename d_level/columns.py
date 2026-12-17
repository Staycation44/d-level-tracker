"""
COLUMNS: report column and unit names that more than one module matches by text
"""

D_LEVEL = "D Level"                         # the D Level column, Step up unit and history axis
MOVED_D_LEVEL = f"Moved {D_LEVEL}"          # Session: how much a play moved D Level
LEVEL_AT = f"+{D_LEVEL} at Expected"        # Below expected: D Level gained by reaching Expected
CHARTER = "Charter"
SOURCE = "Source"


# RB3's reference songs have no charter
def credit_header(display, game_cli):
    if display == "source":
        return SOURCE
    return f"{CHARTER} / {SOURCE}" if game_cli == "rb3" else CHARTER