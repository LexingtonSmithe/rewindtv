"""rewind[box]'s catalogue and schedule builder. The code is in the `rewind` package beside this file; its docstring
lists the commands (or run with --help).

    python -I tools/catalogue.py request catalogue/requests.txt --source human
    python -I tools/catalogue.py schedule
    python -I tools/catalogue.py site
"""
import sys
from pathlib import Path

# `python -I` leaves the script's own directory off sys.path, so put it back to find the package.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rewind.cli import main

if __name__ == "__main__":
    main()
