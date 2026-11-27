"""设计案例的修订快照和状态升降。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent import case_revisions, case_status
from agent.case_edit import persist_updates, restore_revision


def _complete_case(code: str = "Europe(Eurocode 1991-4)") -> dict:
    """一份参数齐了的设计案例。"""
    return {
        "schema_version": "1.0.0",
        "project_id": "甲项目",
        "revision": "r0",
        "product_family": "fixed_tilt",
        "status": "draft",
        "site": {
            "client_name": None,
            "project_name": None,
            "country": None,
            "capacity_mw_dc": None,
            "longitude": None,
            "longitude_hemisphere": None,
            "latitude": None,
            "latitude_hemisphere": None,
            "altitude_m": None,
            "design_code": code,
            "wind_speed": 25.3,
            "wind_speed_unit": "m/s",
            "wind_speed_averaging": "10 min mean",
            "snow_load": 1.5,
            "snow_load_unit": "KN/m2",
            "seismic_load": None,
            "seismic_load_unit": None,
            "temperature_low_c": -25,
            "temperature_high_c": 50,
            "risk_category": "I",
            "geological_type": None,
            "documents": {
                "module_datasheet": None,
                "layout": None,
                "site_geological_plan": None,
                "pull_out_test_report": None,
                "topographic_drawing": None,
                "cable_route_plan": None,
            },
            "remarks": None,
            "terrain_category": "II",
            "snow_exposure": "windswept",
        },
        "geometry": {
            "mounting_type": None,
            "module_length_mm": 2384,
            "module_width_mm": 1303,
            "module_thickness_mm": None,
            "module_weight_kg": 37.7,
            "module_power_wp": None,
            "modules_per_string": None,
            "module_type": None,
            "module_orientation": None,
            "arrangement_rows": 2,
            "arrangement_columns": "22/22",
            "foundation_type": None,
            "pile_embedment_depth_mm": None,
            "tilt_angle_deg": None,
            "ground_clearance_mm": 800,
        },
        "materials": {"corrosion_category": None},
        "code_pack": code,
        "parameters": [],
    }


class StatusTests(unittest.TestCase):
    def test_a_complete_case_is_confirmed(self) -> None:
        case = _complete_case()
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.CONFIRMED)
        self.assertEqual(missing, [])

    def test_a_case_without_a_code_stays_draft(self) -> None:
        case = _complete_case()
        case["site"]["design_code"] = None
        case["code_pack"] = None
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertIn("site.design_code", missing)

    def test_missing_snow_load_keeps_it_draft(self) -> None:
        case = _complete_case()
        case["site"]["snow_load"] = None
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertIn("site.snow_load", missing)

    def test_asce_needs_the_risk_category(self) -> None:
        case = _complete_case("USA(ASCE7-16)")
        case["site"]["wind_speed_averaging"] = "3 s gust"
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.CONFIRMED)
        case["site"]["risk_category"] = None
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertIn("site.risk_category", missing)

    def test_eurocode_needs_the_terrain_and_exposure(self) -> None:
        case = _complete_case()
        case["site"]["terrain_category"] = None
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertIn("site.terrain_category", missing)

    def test_the_averaging_must_match_the_code(self) -> None:
        case = _complete_case()
        case["site"]["wind_speed_averaging"] = "3 s gust"
        status, missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertIn("site.wind_speed_averaging", missing)

    def test_zero_snow_load_is_allowed(self) -> None:
        case = _complete_case()
        case["site"]["snow_load"] = 0
        status, _missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.CONFIRMED)

    def test_a_code_we_cannot_calculate_stays_draft(self) -> None:
        # 参数再齐，规范认不了也不算齐。
        case = _complete_case("USA(ASCE7-05)")
        case["site"]["wind_speed_averaging"] = "3 s gust"
        status, _missing = case_status.evaluate(case)
        self.assertEqual(status, case_status.DRAFT)
        self.assertFalse(case_status.supported("USA(ASCE7-05)"))

    def test_the_supported_codes_are_recognised(self) -> None:
        self.assertTrue(case_status.supported(case_status.ASCE))
        self.assertTrue(case_status.supported(case_status.EURO))
        self.assertFalse(case_status.supported(None))

    def test_the_reason_names_the_two_codes_we_take(self) -> None:
        reason = case_status.describe_code("USA(ASCE7-05)")
        self.assertIn("USA(ASCE7-16)", reason)
        self.assertIn("Europe(Eurocode 1991-4)", reason)


class RevisionNumberTests(unittest.TestCase):
    def test_the_first_version_is_r0(self) -> None:
        self.assertEqual(case_revisions.next_revision(None), "r0")

    def test_the_next_version_is_one_more(self) -> None:
        self.assertEqual(case_revisions.next_revision({"revision": "r0"}), "r1")
        self.assertEqual(case_revisions.next_revision({"revision": "r7"}), "r8")

    def test_a_case_without_a_revision_starts_at_r0(self) -> None:
        self.assertEqual(case_revisions.next_revision({}), "r0")

    def test_the_first_write_lands_on_r0(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            case["revision"] = ""
            case_revisions.commit(path, None, case)
            self.assertEqual(case["revision"], "r0")


class WriteCaseTests(unittest.TestCase):
    def test_writing_bumps_the_revision(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            _changed, wrote, _saved = persist_updates(
                case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json"
            )
            self.assertTrue(wrote)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["revision"], "r1")

    def test_the_old_version_is_kept_as_a_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(
                case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json"
            )
            snapshot = case_revisions.read_snapshot(path, "r0")
            self.assertIsNotNone(snapshot)
            assert snapshot is not None
            # r0 是改之前的样子。
            self.assertIsNone(snapshot["geometry"]["pile_embedment_depth_mm"])
            self.assertEqual(snapshot["revision"], "r0")

    def test_each_write_adds_one_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1800}, path, "design_case.json")
            revisions = case_revisions.list_revisions(path)
            self.assertEqual([item["revision"] for item in revisions], ["r1", "r0"])
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["revision"], "r2")
            self.assertEqual(saved["geometry"]["pile_embedment_depth_mm"], 1800)

    def test_the_status_goes_up_when_the_parameters_are_complete(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            case["status"] = "draft"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "confirmed")

    def test_the_status_goes_down_when_a_value_is_cleared(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            case["status"] = "confirmed"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"site.snow_load": None}, path, "design_case.json")
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(saved["status"], "draft")

    def test_a_rejected_value_leaves_the_file_alone(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case("USA(ASCE7-16)")
            case["site"]["wind_speed_averaging"] = "3 s gust"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            before = path.read_text(encoding="utf-8")
            _changed, wrote, saved = persist_updates(
                case, {"site.wind_speed_averaging": "fastest-mile"}, path, "design_case.json"
            )
            self.assertFalse(wrote)
            self.assertIn("没有写入", saved)
            self.assertEqual(path.read_text(encoding="utf-8"), before)
            # 校验没过，就不该留下快照。
            self.assertFalse(case_revisions.revisions_dir(path).exists())


class RestoreTests(unittest.TestCase):
    def test_restoring_brings_the_old_values_back(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            restored, message = restore_revision(path, "r0")
            self.assertTrue(restored, message)
            saved = json.loads(path.read_text(encoding="utf-8"))
            self.assertIsNone(saved["geometry"]["pile_embedment_depth_mm"])

    def test_restoring_something_that_is_not_there_fails(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_complete_case(), ensure_ascii=False), encoding="utf-8")
            restored, message = restore_revision(path, "r9")
            self.assertFalse(restored)
            self.assertIn("没有找到", message)

    def test_restoring_keeps_the_current_version_as_a_snapshot(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            restore_revision(path, "r0")
            # 恢复之前那一版（r1）也还在，可以再退回去。
            snapshot = case_revisions.read_snapshot(path, "r1")
            self.assertIsNotNone(snapshot)
            assert snapshot is not None
            self.assertEqual(snapshot["geometry"]["pile_embedment_depth_mm"], 1500)


class IndexTests(unittest.TestCase):
    def test_the_index_records_what_changed(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            index = case_revisions.read_index(path)
            self.assertTrue(index)
            notes = [item["note"] for item in index]
            self.assertTrue(any("桩入土深度" in note for note in notes))

    def test_the_index_lists_the_newest_first(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _complete_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1500}, path, "design_case.json")
            persist_updates(case, {"geometry.pile_embedment_depth_mm": 1800}, path, "design_case.json")
            index = case_revisions.read_index(path)
            self.assertEqual([item["revision"] for item in index], ["r2", "r1"])


if __name__ == "__main__":
    unittest.main()
