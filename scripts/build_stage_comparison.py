"""生成 S0、S1、S2a、S2b 的 GUI 比较记录。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.stage_comparison import build_stage_comparison  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    for name in ("case", "s0", "s1", "s2a", "s2b", "output_dir"):
        parser.add_argument(name)
    args = parser.parse_args()
    record = build_stage_comparison(
        args.case, args.s0, args.s1, args.s2a, args.s2b, args.output_dir
    )
    print(f"STAGE_COMPARISON_READY: {record['artifacts']['json']}")


if __name__ == "__main__":
    main()
