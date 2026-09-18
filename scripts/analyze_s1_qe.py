"""解析 S1 QE 输出，生成结构、Fcalc 和阶段记录。"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.qe_results import analyze_s1  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmed_case")
    parser.add_argument("s0_record")
    parser.add_argument("s1_input_manifest")
    parser.add_argument("qe_output")
    parser.add_argument("output_dir")
    args = parser.parse_args()
    record = analyze_s1(
        args.confirmed_case, args.s0_record, args.s1_input_manifest, args.qe_output, args.output_dir
    )
    print(
        "S1_ANALYSIS_COMPLETE: "
        f"energy={record['qe_run']['final_energy_Ry']:.10f} Ry "
        f"force={record['qe_run']['final_total_force_Ry_per_Bohr']:.6f} Ry/Bohr "
        f"R1={record['diffraction_validation']['R1_vs_Fobs_all_rows']:.6f} "
        f"delta_R1={record['diffraction_validation']['delta_R1_all_rows']:+.6f} "
        f"status={record['status']}"
    )


if __name__ == "__main__":
    main()
