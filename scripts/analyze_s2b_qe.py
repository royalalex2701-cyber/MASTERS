"""解析 S2b QE 输出，生成最终结构、Fcalc 和阶段判定记录。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.qe_results import analyze_s2b  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmed_case")
    parser.add_argument("s0_record")
    parser.add_argument("s1_record")
    parser.add_argument("s2a_record")
    parser.add_argument("s2b_input_manifest")
    parser.add_argument("qe_output")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    record = analyze_s2b(
        args.confirmed_case, args.s0_record, args.s1_record, args.s2a_record,
        args.s2b_input_manifest, args.qe_output, args.output_dir,
    )
    cell = record["structure_validation"]["final_cell"]
    print(
        "S2B_ANALYSIS_COMPLETE: "
        f"a={cell['a_angstrom']:.6f} b={cell['b_angstrom']:.6f} c={cell['c_angstrom']:.6f} A "
        f"energy={record['qe_run']['final_energy_Ry']:.10f} Ry "
        f"R1={record['diffraction_validation']['R1_vs_Fobs_all_rows']:.6f} "
        f"status={record['status']}"
    )


if __name__ == "__main__":
    main()
