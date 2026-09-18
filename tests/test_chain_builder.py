from __future__ import annotations

from pathlib import Path

import gemmi

from polycrystal_data.candidate_screening import read_cif_structure
from polycrystal_data.chain_builder import (
    build_polyethylene_chain_template,
    enumerate_pe_reference_grid,
    generate_pe_reference_candidates,
    place_rigid_chains,
    validate_chain_template,
)


ROOT = Path(__file__).resolve().parents[1]
CASE = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
SCHEMA = ROOT / "schemas" / "masters_chain_template_v1.schema.json"


def test_polyethylene_template_is_periodic_and_schema_valid() -> None:
    template = build_polyethylene_chain_template(CASE)
    assert validate_chain_template(template, SCHEMA) == []
    assert template["validation"]["status"] == "pass"
    assert template["validation"]["bond_length_max_error_angstrom"] < 1e-8
    assert len(template["atoms"]) == 6


def test_reference_grid_explains_216_candidates() -> None:
    grid = enumerate_pe_reference_grid()
    assert len(grid) == 216
    assert grid[0] == {"generation_index": 1, "phi1_deg": 0.0, "phi2_deg": 0.0, "shift2_c_fraction": 0.0}
    assert grid[3]["shift2_c_fraction"] == 0.5
    assert grid[6]["phi2_deg"] == 30.0
    assert grid[36]["phi1_deg"] == 30.0


def test_place_two_chains_and_write_small_grid(tmp_path: Path) -> None:
    template = build_polyethylene_chain_template(CASE)
    atoms = place_rigid_chains(
        template,
        gemmi.UnitCell(7.432, 4.929, 2.545, 90, 90, 90),
        [
            {"center_fractional_xy": [0.25, 0.25], "rotation_deg": 0, "shift_c_fraction": 0},
            {"center_fractional_xy": [0.75, 0.75], "rotation_deg": 30, "shift_c_fraction": 0.5},
        ],
    )
    assert len(atoms) == 12
    grid = [
        {"generation_index": 1, "phi1_deg": 0.0, "phi2_deg": 0.0, "shift2_c_fraction": 0.0},
        {"generation_index": 2, "phi1_deg": 0.0, "phi2_deg": 30.0, "shift2_c_fraction": 0.5},
    ]
    result = generate_pe_reference_candidates(CASE, tmp_path / "generated", SCHEMA, grid=grid)
    assert result["manifest"]["candidate_count"] == 2
    parsed = read_cif_structure(tmp_path / "generated" / "seed_0002.cif")
    assert parsed["composition"] == {"C": 4, "H": 8}
    assert parsed["cell"]["c"] == 2.545


def test_non_polyethylene_is_rejected(tmp_path: Path) -> None:
    text = CASE.read_text(encoding="utf-8").replace('"name": "polyethylene"', '"name": "polypropylene"', 1)
    changed = tmp_path / "other.json"
    changed.write_text(text, encoding="utf-8")
    try:
        build_polyethylene_chain_template(changed)
    except ValueError as exc:
        assert "只适用于聚乙烯" in str(exc)
    else:
        raise AssertionError("non-PE case must not reuse the PE geometry")
