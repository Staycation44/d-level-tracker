"""
ERRORS: problems to tell the user about

Library code raises these with a message that says what's wrong and what to do
The command line (update.main) prints the message and stops

Anything else is a bug and shows the traceback
"""


class LevelError(Exception):
    """a problem the user can fix; str() is the message to show"""

class SetupError(LevelError):
    """settings.py or the install: a missing or wrong setting, a missing file of the tool's own"""

class MissingInputError(LevelError):
    """a missing input: a score file, the library table, the song cache"""