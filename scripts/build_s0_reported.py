"""从已确认的 case input 生成 S0_reported 结构和衍射复算记录。"""

from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker

PROJECT_ROOT = Path(__file__).resolve().parents[1]
SRC = PROJECT_ROOT / "src"
if str(SRC) not in sys.path:
    sys.path.insert(0, str(SRC))

from polycrystal_data.structure_factors import build_s0_record  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("confirmed_case")
    parser.add_argument("output_dir")
    parser.add_argument(
        "--schema",
        default=str(PROJECT_ROOT / "schemas" / "polycryst_s0_record_v1.schema.json"),
    )
    args = parser.parse_args()
    record = build_s0_record(args.confirmed_case, args.output_dir)
    schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = list(Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(record))
    if errors:
        for error in errors:
            print("/" + "/".join(str(part) for part in error.absolute_path), error.message)
        raise SystemExit(2)
    destination = Path(args.output_dir) / "S0_reported_record.json"
    destination.write_text(json.dumps(record, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    metrics = record["reflection_validation"]
    print(
        "S0_REPORTED_COMPLETE: "
        f"reflections={metrics['reflection_count']} "
        f"R1_Fobs={metrics['R1_vs_Fobs_all_rows']:.6f} "
        f"R1_reported_Fcalc={metrics['R1_recalculated_vs_reported_Fcalc']:.6f}"
    )


if __name__ == "__main__":
    main()
