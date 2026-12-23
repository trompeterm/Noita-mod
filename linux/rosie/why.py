"""Break a curriculum run's recent episodes down by skill, difficulty, and room features.

    python linux/rosie/why.py runs/baseline/fixed-0.5-s1 [--last 500]
    noita-rl debug why runs/<run>
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path


def main() -> None:
    from noita_rl.debug.why import run

    parser = argparse.ArgumentParser()
    parser.add_argument("run", type=Path)
    parser.add_argument("--last", type=int, default=500)
    args = parser.parse_args()
    sys.exit(run(args.run, args.last))


if __name__ == "__main__":
    main()