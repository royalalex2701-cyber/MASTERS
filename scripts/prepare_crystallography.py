"""补全空间群、展开ASU并生成标准/工作表示。"""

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

from polycrystal_data.crystallography import prepare_crystallography  # noqa: E402


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case_input")
    parser.add_argument("prepared_output")
    parser.add_argument("--dedup-tolerance", type=float, default=1e-5)
    parser.add_argument("--symprec", type=float, default=1e-3)
    parser.add_argument(
        "--schema",
        default=str(PROJECT_ROOT / "schemas" / "polycryst_case_input_v1.schema.json"),
    )
    args = parser.parse_args()

    original = json.loads(Path(args.case_input).read_text(encoding="utf-8"))
    prepared = prepare_crystallography(
        original,
        dedup_tolerance_angstrom=args.dedup_tolerance,
        symprec=args.symprec,
    )
    schema = json.loads(Path(args.schema).read_text(encoding="utf-8"))
    Draft202012Validator.check_schema(schema)
    errors = sorted(
        Draft202012Validator(schema, format_checker=FormatChecker()).iter_errors(prepared),
        key=lambda item: list(item.absolute_path),
    )
    if errors:
        for error in errors:
            location = "/" + "/".join(str(part) for part in error.absolute_path)
            print(f"ERROR {location}: {error.message}", file=sys.stderr)
        raise SystemExit(2)

    destination = Path(args.prepared_output)
    destination.parent.mkdir(parents=True, exist_ok=True)
    destination.write_text(json.dumps(prepared, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
    report = prepared["crystallography_preparation"]
    print(
        "CRYSTALLOGRAPHY_PREPARED: "
        f"atoms={report['expanded_atom_count']} "
        f"formula={report['empirical_formula']} "
        f"space_group={report['spglib_detected_symbol']}#{report['spglib_detected_number']} "
        f"status={report['status']}"
    )


if __name__ == "__main__":
    main()

