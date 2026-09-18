from __future__ import annotations

import copy
import json
import unittest
from pathlib import Path

from jsonschema import Draft202012Validator, FormatChecker


ROOT = Path(__file__).resolve().parents[1]
SCHEMA_PATH = ROOT / "schemas" / "polycryst_case_input_v1.schema.json"
EXAMPLE_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_input.json"
PREPARED_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_prepared.json"
CONFIRMED_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_1997_pe_case_confirmed.json"
S0_SCHEMA_PATH = ROOT / "schemas" / "polycryst_s0_record_v1.schema.json"
S0_RECORD_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_S0" / "S0_reported_record.json"
S1_RECORD_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_S1_fixed_cell" / "S1_fixed_cell_record.json"
S1_INPUT_PATH = ROOT / "output" / "标准数据模型_v1" / "tashiro_S1_fixed_cell" / "tashiro_pe_S1_fixed_cell.in"


class CaseInputSchemaTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls) -> None:
        cls.schema = json.loads(SCHEMA_PATH.read_text(encoding="utf-8"))
        Draft202012Validator.check_schema(cls.schema)
        cls.validator = Draft202012Validator(cls.schema, format_checker=FormatChecker())
        cls.example = json.loads(EXAMPLE_PATH.read_text(encoding="utf-8"))
        cls.prepared = json.loads(PREPARED_PATH.read_text(encoding="utf-8"))
        cls.confirmed = json.loads(CONFIRMED_PATH.read_text(encoding="utf-8"))
        cls.s0_schema = json.loads(S0_SCHEMA_PATH.read_text(encoding="utf-8"))
        cls.s0_record = json.loads(S0_RECORD_PATH.read_text(encoding="utf-8"))
        cls.s1_record = json.loads(S1_RECORD_PATH.read_text(encoding="utf-8"))

    def test_tashiro_example_validates(self) -> None:
        self.assertEqual([], list(self.validator.iter_errors(self.example)))

    def test_tashiro_route_and_data_are_preserved(self) -> None:
        self.assertEqual("known_asymmetric_unit", self.example["route_decision"]["route"])
        self.assertFalse(self.example["route_decision"]["global_search_required"])
        self.assertEqual("asymmetric_unit", self.example["coordinate_assessment"]["classification"])
        self.assertEqual(3, len(self.example["representations"]["source"]["atoms"]))
        reflection_input = next(item for item in self.example["diffraction_inputs"] if item["kind"] == "hkl_fobs")
        self.assertEqual(59, len(reflection_input["reflections"]))
        self.assertTrue(all(item["f_observed"] is not None for item in reflection_input["reflections"]))
        self.assertTrue(all(item["reported_f_calculated"] is not None for item in reflection_input["reflections"]))

    def test_source_occupancy_is_not_silently_filled(self) -> None:
        self.assertTrue(all(atom["occupancy"] is None for atom in self.example["representations"]["source"]["atoms"]))

    def test_source_displacement_parameters_are_preserved(self) -> None:
        source_atoms = self.example["representations"]["source"]["atoms"]
        carbon = next(atom for atom in source_atoms if atom["element"] == "C")
        hydrogen = next(atom for atom in source_atoms if atom["element"] == "H")
        self.assertEqual("diagonal_only", carbon["displacement_parameters"]["component_completeness"])
        self.assertEqual([0.076, 0.055, 0.05], [carbon["displacement_parameters"]["u_aniso_angstrom2"][i][i] for i in range(3)])
        self.assertEqual(0.101, hydrogen["displacement_parameters"]["u_iso_angstrom2"])

    def test_user_confirmation_makes_case_ready_for_s0(self) -> None:
        self.assertEqual([], list(self.validator.iter_errors(self.confirmed)))
        self.assertEqual("ready_for_s0", self.confirmed["route_decision"]["status"])
        self.assertEqual("complete", self.confirmed["crystallography_preparation"]["status"])
        self.assertTrue(
            all(
                atom["occupancy"] == 1.0
                for representation in self.confirmed["representations"].values()
                for atom in representation["atoms"]
            )
        )

    def test_s0_record_reproduces_reported_fcalc(self) -> None:
        Draft202012Validator.check_schema(self.s0_schema)
        validator = Draft202012Validator(self.s0_schema, format_checker=FormatChecker())
        self.assertEqual([], list(validator.iter_errors(self.s0_record)))
        metrics = self.s0_record["reflection_validation"]
        self.assertEqual(59, metrics["reflection_count"])
        self.assertLess(metrics["R1_recalculated_vs_reported_Fcalc"], 0.02)
        self.assertAlmostEqual(0.118, metrics["R1_vs_Fobs_all_rows"], delta=0.01)

    def test_s1_qe_input_is_fixed_cell_and_uses_converged_parameters(self) -> None:
        content = S1_INPUT_PATH.read_text(encoding="utf-8")
        self.assertIn("calculation = 'relax'", content)
        self.assertNotIn("cell_dynamics", content)
        self.assertIn("ecutwfc = 70.0", content)
        self.assertIn("ecutrho = 560.0", content)
        self.assertIn("2 3 6 0 0 0", content)
        self.assertIn("nosym = .false.", content)

    def test_s1_converges_and_preserves_structure(self) -> None:
        self.assertEqual("complete", self.s1_record["status"])
        self.assertTrue(self.s1_record["qe_run"]["job_done"])
        self.assertTrue(self.s1_record["qe_run"]["bfgs_converged"])
        self.assertLess(self.s1_record["qe_run"]["final_max_atom_force_Ry_per_Bohr"], 1e-4)
        validation = self.s1_record["structure_validation"]
        self.assertEqual(62, validation["detected_space_group_number"])
        self.assertEqual("pass", validation["periodic_bond_status"])
        self.assertLess(validation["displacement_from_S0"]["carbon_max_angstrom"], 0.05)

    def test_s1_diffraction_does_not_trigger_degradation_warning(self) -> None:
        diffraction = self.s1_record["diffraction_validation"]
        self.assertEqual("pass", diffraction["status"])
        self.assertLess(diffraction["delta_R1_all_rows"], diffraction["provisional_warning_threshold_absolute_R1"])
        occupancy_assumption = next(
            item for item in self.example["assumption_manifest"]
            if item["assumption_id"] == "unreported_occupancy_full"
        )
        self.assertEqual("proposed", occupancy_assumption["status"])

    def test_invalid_route_enum_is_rejected(self) -> None:
        invalid = copy.deepcopy(self.example)
        invalid["route_decision"]["route"] = "invented_route"
        self.assertTrue(list(self.validator.iter_errors(invalid)))

    def test_prepared_case_validates(self) -> None:
        self.assertEqual([], list(self.validator.iter_errors(self.prepared)))

    def test_asu_expansion_and_independent_space_group_check(self) -> None:
        report = self.prepared["crystallography_preparation"]
        self.assertTrue(report["automatic_steps_complete"])
        self.assertEqual("needs_review", report["status"])
        self.assertEqual(12, report["expanded_atom_count"])
        self.assertEqual({"C": 4, "H": 8}, report["element_counts"])
        self.assertEqual(2.0, report["chains_per_cell"])
        self.assertEqual(62, report["spglib_detected_number"])
        self.assertEqual("Pnma", report["spglib_detected_symbol"])
        self.assertEqual([], report["forbidden_observed_reflection_ids"])
        self.assertEqual([], report["reported_absence_mismatches"])

    def test_periodic_topology_has_polyethylene_valence(self) -> None:
        report = self.prepared["crystallography_preparation"]
        bonds = report["full_cell_bonds"]
        atoms = self.prepared["representations"]["working"]["atoms"]
        element_by_id = {atom["atom_site_id"]: atom["element"] for atom in atoms}
        degrees = {atom_id: 0 for atom_id in element_by_id}
        for bond in bonds:
            degrees[bond["atom_1"]] += 1
            degrees[bond["atom_2"]] += 1
        self.assertEqual(12, len(bonds))
        for atom_id, element in element_by_id.items():
            self.assertEqual(4 if element == "C" else 1, degrees[atom_id])

    def test_standard_and_working_settings_are_both_retained(self) -> None:
        standard = self.prepared["representations"]["standard"]
        working = self.prepared["representations"]["working"]
        self.assertEqual("Pnma", standard["symmetry"]["hm_symbol"])
        self.assertEqual("b", standard["chain_axis"])
        self.assertEqual("Pnam", working["symmetry"]["hm_symbol"])
        self.assertEqual("c", working["chain_axis"])
        self.assertEqual(8, len(working["symmetry"]["operations"]))



if __name__ == "__main__":
    unittest.main()
