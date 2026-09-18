from __future__ import annotations

import csv
import json
from pathlib import Path

from polycrystal_data.stage_comparison import build_stage_comparison


ROOT = Path(__file__).resolve().parents[1]
COMPARISON_DIR = ROOT / "output" / "标准数据模型_v1" / "tashiro_stage_comparison"


def test_four_stage_comparison_is_gui_readable() -> None:
    record = json.loads((COMPARISON_DIR / "S0_S1_S2a_S2b_comparison.json").read_text(encoding="utf-8"))
    assert [row["stage"] for row in record["stages"]] == ["S0", "S1", "S2a", "S2b"]
    assert record["interpretation"]["recommended_experiment_anchored_DFT_structure"] == "S1"
    assert record["interpretation"]["recommended_zero_pressure_DFT_structure"] == "S2b"
    assert all(row["space_group_number"] == 62 for row in record["stages"])


def test_four_stage_comparison_csv_has_one_row_per_stage() -> None:
    with (COMPARISON_DIR / "S0_S1_S2a_S2b_comparison.csv").open(
        encoding="utf-8-sig", newline=""
    ) as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4
    assert float(rows[-1]["c_delta_percent_from_S0"]) < 1.0
    assert float(rows[-1]["delta_energy_from_S1_meV_per_repeat"]) < 0.0


def test_comparison_uses_case_symmetry_and_repeat_count(tmp_path: Path) -> None:
    source_root = ROOT / "output" / "标准数据模型_v1"
    case = json.loads((source_root / "tashiro_1997_pe_case_confirmed.json").read_text(encoding="utf-8"))
    case["representations"]["working"]["symmetry"]["hm_symbol"] = "P 1"
    case["representations"]["working"]["symmetry"]["it_number"] = 1
    case["crystallography_preparation"]["repeat_units_per_cell"] = 4
    case_path = tmp_path / "case.json"
    case_path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    comparison = build_stage_comparison(
        case_path,
        source_root / "tashiro_S0" / "S0_reported_record.json",
        source_root / "tashiro_S1_fixed_cell" / "S1_fixed_cell_record.json",
        source_root / "tashiro_S2a_transverse" / "S2a_transverse_record.json",
        source_root / "tashiro_S2b_full_lengths" / "S2b_full_lengths_record.json",
        tmp_path / "comparison",
    )
    assert comparison["stages"][0]["space_group"] == "P 1"
    s2b = comparison["stages"][-1]
    expected = s2b["delta_energy_from_S1_eV_per_cell"] * 1000.0 / 4.0
    assert abs(s2b["delta_energy_from_S1_meV_per_repeat"] - expected) < 1e-10
