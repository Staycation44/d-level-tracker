"""python -m d_level clonehero | yarg -> update.py

Python and the libraries are checked first, for a terminal message rather than a traceback
"""

import importlib.util
import sys

MIN_PYTHON = (3, 11)
LIBRARIES = ("numpy", "pandas", "openpyxl", "mido", "tqdm")      # requirements.txt


def check_install():
    if sys.version_info < MIN_PYTHON:
        raise SystemExit(f"D Level Tracker needs Python {'.'.join(map(str, MIN_PYTHON))} or newer "
                         f"(this is {sys.version.split()[0]}) - https://www.python.org/downloads/")
    missing = [name for name in LIBRARIES if importlib.util.find_spec(name) is None]
    if missing:
        raise SystemExit(f"Missing Python libraries: {', '.join(missing)}\n"
                         "Run install_libraries.bat, or: python -m pip install -r requirements.txt")


if __name__ == "__main__":
    check_install()
    from d_level.update import main
    main()
