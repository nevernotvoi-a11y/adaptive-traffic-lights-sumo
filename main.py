"""Start the selected district in its own simulation process."""

import argparse
import os
from pathlib import Path
import runpy
import sys


if __name__ == "__main__":
    parser = argparse.ArgumentParser(add_help=False)
    parser.add_argument("--agents", choices=(4, 6, 9), type=int, default=4)
    options, remaining = parser.parse_known_args()
    os.environ["SUMO_GRID_SIZE"] = str(options.agents)
    source = Path(__file__).resolve().parent / "src"
    sys.path.insert(0, str(source))
    sys.argv[1:] = remaining
    runpy.run_path(str(source / "cli.py"), run_name="__main__")
