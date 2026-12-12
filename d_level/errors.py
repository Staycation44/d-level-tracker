"""
ERRORS: problems to tell the user about

Library code raises these with a message that says what's wrong and what to do
The command line (update.main) prints the message and stops

Anything else is a bug and shows the traceback
"""


# a problem the user can fix; str() is the message to show
class LevelError(Exception):
    pass

# settings.py or the install: a missing or wrong setting, a missing file required by the tracker
class SetupError(LevelError):
    pass

# a missing input: a score file, the library table, the song cache
class MissingInputError(LevelError):
    pass