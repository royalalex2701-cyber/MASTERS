"""从 S1 结果生成固定链周期 c 的 S2a QE 输入。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.qe import build_s2a_transverse_qe  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmed_case")
    parser.add_argument("s1_record")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    manifest = build_s2a_transverse_qe(args.confirmed_case, args.s1_record, args.output_dir)
    print(f"S2A_QE_INPUT_READY: {manifest['artifacts']['qe_input']}")


if __name__ == "__main__":
    main()
