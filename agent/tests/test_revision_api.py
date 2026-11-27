"""版本历史和恢复的接口。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent.case_edit import persist_updates
from agent.server import app


def _case() -> dict:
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
            "design_code": "Europe(Eurocode 1991-4)",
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
        "code_pack": "Europe(Eurocode 1991-4)",
        "parameters": [],
    }


class RevisionEndpointTests(unittest.TestCase):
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
        self.case = _case()
        self.path.write_text(json.dumps(self.case, ensure_ascii=False), encoding="utf-8")
        self.client_patcher = mock.patch("agent.server.store", self.store)
        self.client_patcher.start()
        self.addCleanup(mock.patch.stopall)
        from fastapi.testclient import TestClient

        self.client = TestClient(app)

    def test_a_project_without_a_case_has_no_revisions(self) -> None:
        self.path.unlink()
        response = self.client.get(f"/api/projects/{self.project['id']}/revisions")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["revisions"], [])
        self.assertIsNone(payload["current"])

    def test_the_current_version_and_status_are_reported(self) -> None:
        payload = self.client.get(f"/api/projects/{self.project['id']}/revisions").json()
        self.assertEqual(payload["current"], "r0")
        # 参数齐了，状态按参数推导出来是 confirmed，不看文件里记的旧值。
        self.assertEqual(payload["status"], "confirmed")
        self.assertEqual(payload["missing"], [])

    def test_a_change_shows_up_in_the_history(self) -> None:
        persist_updates(
            self.case,
            {"geometry.pile_embedment_depth_mm": 1500},
            self.path,
            "design_case.json",
        )
        payload = self.client.get(f"/api/projects/{self.project['id']}/revisions").json()
        self.assertEqual(payload["current"], "r1")
        self.assertEqual([item["revision"] for item in payload["revisions"]], ["r0"])
        self.assertEqual(payload["status"], "confirmed")

    def test_restoring_brings_the_old_value_back(self) -> None:
        persist_updates(
            self.case,
            {"geometry.pile_embedment_depth_mm": 1500},
            self.path,
            "design_case.json",
        )
        response = self.client.post(
            f"/api/projects/{self.project['id']}/revisions/r0/restore"
        )
        self.assertEqual(response.status_code, 200)
        self.assertIn("已恢复到 r0", response.json()["message"])
        saved = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertIsNone(saved["geometry"]["pile_embedment_depth_mm"])

    def test_restoring_an_unknown_version_fails(self) -> None:
        response = self.client.post(
            f"/api/projects/{self.project['id']}/revisions/r9/restore"
        )
        self.assertEqual(response.status_code, 400)

    def test_an_unknown_project_is_reported(self) -> None:
        response = self.client.get("/api/projects/nope/revisions")
        self.assertEqual(response.status_code, 404)

    def test_a_stale_status_on_disk_is_corrected(self) -> None:
        # 文件里写着 draft，但参数已经齐了，报出来的要是 confirmed。
        self.case["status"] = "draft"
        self.path.write_text(json.dumps(self.case, ensure_ascii=False), encoding="utf-8")
        payload = self.client.get(f"/api/projects/{self.project['id']}/revisions").json()
        self.assertEqual(payload["status"], "confirmed")

    def test_a_code_we_cannot_calculate_is_reported(self) -> None:
        self.case["site"]["design_code"] = "USA(ASCE7-05)"
        self.case["code_pack"] = "USA(ASCE7-05)"
        self.path.write_text(json.dumps(self.case, ensure_ascii=False), encoding="utf-8")
        payload = self.client.get(f"/api/projects/{self.project['id']}/revisions").json()
        # 规范认不了，就还是草稿。
        self.assertEqual(payload["status"], "draft")
        self.assertIn("USA(ASCE7-16)", payload["note"])


if __name__ == "__main__":
    unittest.main()
