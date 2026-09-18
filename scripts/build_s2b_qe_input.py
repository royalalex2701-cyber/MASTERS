"""从 S2a 结果生成只放松 a、b、c 三个长度的 S2b QE 输入。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.qe import build_s2b_full_lengths_qe  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmed_case")
    parser.add_argument("s2a_record")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    manifest = build_s2b_full_lengths_qe(args.confirmed_case, args.s2a_record, args.output_dir)
    print(f"S2B_QE_INPUT_READY: {manifest['artifacts']['qe_input']}")


if __name__ == "__main__":
    main()
