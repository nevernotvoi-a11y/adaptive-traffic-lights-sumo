"""Reproduce the full comparison and its three SVG charts."""

import argparse
from pathlib import Path
import subprocess
import sys


def main():
    """Run evaluations or regenerate charts from the saved CSV files."""
    parser = argparse.ArgumentParser()
    parser.add_argument("--agents", type=int, choices=(4, 6, 9), default=4)
    parser.add_argument("--charts-only", action="store_true")
    args = parser.parse_args()
    root = Path(__file__).resolve().parents[1]
    command = "report" if args.charts_only else "compare"
    subprocess.run(
        [
            sys.executable,
            str(root / "main.py"),
            command,
            "--agents",
            str(args.agents),
        ],
        check=True,
    )


if __name__ == "__main__":
    main()
