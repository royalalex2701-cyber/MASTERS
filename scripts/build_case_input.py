"""从 PolyCryst Literature Record 1.0.0 生成单主相计算任务输入。"""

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

from polycrystal_data.converters import convert_polycryst_v1_record  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("source_json")
    parser.add_argument("output_json")
    parser.add_argument("--phase-state-id")
    parser.add_argument(
        "--schema",
        default=str(PROJECT_ROOT / "schemas" / "polycryst_case_input_v1.schema.json"),
    )
    args = parser.parse_args()

    payload = convert_polycryst_v1_record(
        args.source_json,
        phase_state_id=args.phase_state_id,
    )
    schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(payload),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        for error in errors:
            location = "/" + "/".join(str(part) for part in error.absolute_path)
            print(f"ERROR {location}: {error.message}", file=sys.stderr)
        raise SystemExit(2)

    destination = Path(args.output_json)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(payload, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    print(f"CASE_INPUT_VALID: {destination}")


if __name__ == "__main__":
    main()

