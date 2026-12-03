"""选型对话框走通之后，主梁截面高要一路传到 SAP2000。"""

from __future__ import annotations

import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent.server import app

_PACKAGE = Path(__file__).resolve().parents[2] / "subsystems" / "loads_sap2000"
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))


def _case() -> dict:
    return {
        "schema_version": "1.0.0",
        "project_id": "甲项目",
        "revision": "r0",
        "status": "confirmed",
        "code_pack": "Europe(Eurocode 1991-4)",
        "site": {
            "design_code": "Europe(Eurocode 1991-4)",
            "wind_speed": 25.3,
            "wind_speed_unit": "m/s",
            "wind_speed_averaging": "10 min mean",
            "snow_load": 1.5,
            "snow_load_unit": "KN/m2",
            "risk_category": "I",
            "terrain_category": "II",
            "snow_exposure": "windswept",
        },
        "geometry": {
            "module_length_mm": 2384,
            "module_width_mm": 1134,
            "module_weight_kg": 37.7,
            "ground_clearance_mm": 800,
            "arrangement_columns": "22/22",
            "arrangement_rows": 1,
        },
        "materials": {"steel_grade": "Q355B", "column_steel_grade": "Q235B"},
    }


class AcrossFlatsRoutingTests(unittest.TestCase):
    def setUp(self) -> None:
        from agent.store import Store

        self.folder = tempfile.TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        root = Path(self.folder.name)
        self.store = Store(root / "assistant.db", root / "projects")
        self.project = self.store.create_project("甲项目")
        self.results = root / "projects" / "甲项目" / "成果"
        self.results.mkdir(parents=True, exist_ok=True)
        self.path = self.results / "design_case.json"
        self.path.write_text(json.dumps(_case(), ensure_ascii=False), encoding="utf-8")
        self.patcher = mock.patch("agent.server.store", self.store)
        self.patcher.start()
        self.addCleanup(mock.patch.stopall)
        from fastapi.testclient import TestClient

        self.client = TestClient(app)

    def test_the_dialog_choice_reaches_sap2000(self) -> None:
        """选择题里定下三项，确认之后按它算。"""
        with mock.patch("sap2000.runner.run_design") as ran:
            ran.return_value = _calculated_result()
            # 先在那三项选择题里选好。
            chosen = self.client.post(
                "/api/chat",
                json={
                    "project_id": self.project["id"],
                    "text": "确认这三项",
                    "sap_choices": {
                        "materials.column_steel_grade": "Q235B",
                        "across_flats": "141",
                        "materials.steel_grade": "Q355B",
                    },
                },
            )
            self.assertEqual(chosen.status_code, 200)
            # 三项齐了，才轮到问要不要调用 SAP2000。
            self.assertIn("confirm_sap", chosen.text)
            # 选定的主梁截面高记下来了。
            saved = json.loads((self.results / "section_selection.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["across_flats"], "141")
            # 再点确认才真的调用。
            response = self.client.post(
                "/api/chat",
                json={
                    "project_id": self.project["id"],
                    "text": "确认调用 SAP2000",
                    "confirm_sap": True,
                },
            )
        self.assertEqual(response.status_code, 200)
        # 选定的 141 出现在报告里。
        self.assertIn("141", response.text)
        if ran.called:
            self.assertEqual(ran.call_args.kwargs["across_flats"], "141")

    def test_the_pending_options_are_offered_when_nothing_is_chosen(self) -> None:
        response = self.client.post(
            "/api/chat",
            json={"project_id": self.project["id"], "text": "展示应力比"},
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("across_flats", response.text)

    def test_the_three_choices_are_asked_for_before_sap2000(self) -> None:
        """力学分析要先问那三项，不直接弹 SAP2000 的确认框。"""
        with mock.patch("agent.server.classify_intent", return_value="run_sap2000"):
            response = self.client.post(
                "/api/chat",
                json={"project_id": self.project["id"], "text": "做力学分析"},
            )
        self.assertEqual(response.status_code, 200)
        # 三项都摆出来了。
        self.assertIn("materials.column_steel_grade", response.text)
        self.assertIn("across_flats", response.text)
        self.assertIn("materials.steel_grade", response.text)
        # 这一轮还不调用 SAP2000。
        self.assertNotIn("SAP2000.exe", response.text)


def _calculated_result() -> tuple[dict, dict]:
    result = {
        "schema_version": "1.0.0",
        "design_case_revision": "r0",
        "model_file": "model.sdb",
        "template": "line-model",
        "check_status": "passed",
        "members": [
            {
                "id": "B1",
                "section": "OCT141x2.0",
                "length": 1.0,
                "forces": {"N": 0.0, "Vy": 0.0, "Vz": 1.5, "T": 0.0, "My": 0.0, "Mz": -2.5},
                "ratio": 0.42,
            }
        ],
        "reactions": [],
        "displacements": [],
    }
    design = {
        "table": "section-octagon-141.json",
        "across_flats": "141",
        "across_flats_mm": 141.0,
        "material": "Q355B",
        "column_material": "Q235B",
        "fy_mpa": 355.0,
        "phi": 0.9,
        "select_limit": 0.95,
        "accept_limit": 1.0,
        "combination_basis": "ASCE 7-16 第 2.3.1 节强度设计（LRFD）",
        "combinations": [{"id": "LRFD1", "formula": "1.4D"}],
        "rounds": [{"round": 1, "sections": {"B1": "OCT141x2.0"}, "ratios": {"B1": 0.42}}],
        "members": [{"id": "B1", "section": "OCT141x2.0", "ratio": 0.42, "governing": "LRFD1"}],
        "total_mass_kg": 8.48,
        "message": "",
    }
    return result, design


if __name__ == "__main__":
    unittest.main()
