"""Rewind TV's catalogue and schedule builder. The code is in the `rewind` package beside this file.

    python -I tools/catalogue.py crawl [--full|--quick]
    python -I tools/catalogue.py schedule [--seed N] [--channel N]
    python -I tools/catalogue.py programmes
    python -I tools/catalogue.py loudness
"""
import sys
from pathlib import Path

# `python -I` leaves the script's own directory off sys.path, so put it back to find the package.
sys.path.insert(0, str(Path(__file__).resolve().parent))

from rewind.cli import main

if __name__ == "__main__":
    main()
