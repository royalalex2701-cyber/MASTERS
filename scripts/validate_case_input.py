"""验证一个 polycryst_case_input_v1 JSON。"""

from __future__ import annotations

import argparse
import json
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


def main() -> None:
    project_root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_json")
    parser.add_argument(
        "--schema",
        default=str(project_root / "schemas" / "polycryst_case_input_v1.schema.json"),
    )
    args = parser.parse_args()

    schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
    instance = json.loads(Path(args.case_json).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(instance),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        for error in errors:
            location = "/" + "/".join(str(part) for part in error.absolute_path)
            print(f"ERROR {location}: {error.message}")
        raise SystemExit(2)
    print("CASE_INPUT_VALID")


if __name__ == "__main__":
    main()

