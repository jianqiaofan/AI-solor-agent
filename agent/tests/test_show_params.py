"""展示设计参数：把整张参数表摆出来，确认后存成新的一版。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent import case_revisions, case_status, param_form
from agent.case_edit import save_form
from agent.intent import SHOW_PARAMS, asks_to_show_parameters, parse_intent, resolve_project_inquiry
from agent.server import app


def _case() -> dict:
    """一份 Eurocode 的设计案例。"""
    return {
        "schema_version": "1.0.0",
        "project_id": "甲项目",
        "revision": "r0",
        "product_family": "fixed_tilt",
        "status": "draft",
        "site": {
            "client_name": "客户甲",
            "project_name": "甲项目",
            "country": "法国",
            "capacity_mw_dc": 1.25,
            "longitude": "176.2",
            "longitude_hemisphere": "E",
            "latitude": "13.25",
            "latitude_hemisphere": "N",
            "altitude_m": None,
            "design_code": "Europe(Eurocode 1991-4)",
            "wind_speed": 36,
            "wind_speed_unit": "m/s",
            "wind_speed_averaging": "10 min mean",
            "snow_load": 0.5,
            "snow_load_unit": "KN/m2",
            "seismic_load": None,
            "seismic_load_unit": None,
            "temperature_low_c": -25,
            "temperature_high_c": 50,
            "risk_category": "II",
            "geological_type": "Type 2",
            "documents": {
                "module_datasheet": True,
                "layout": False,
                "site_geological_plan": None,
                "pull_out_test_report": False,
                "topographic_drawing": False,
                "cable_route_plan": False,
            },
            "remarks": "备注",
            "terrain_category": "II",
            "snow_exposure": "windswept",
        },
        "geometry": {
            "mounting_type": "Dual post",
            "module_length_mm": 2384,
            "module_width_mm": 1303,
            "module_thickness_mm": 33,
            "module_weight_kg": 383,
            "module_power_wp": 720,
            "modules_per_string": 14,
            "module_type": "Bifacial",
            "module_orientation": "Portrait",
            "arrangement_rows": 2,
            "arrangement_columns": "14",
            "foundation_type": "Ramming Pile",
            "pile_embedment_depth_mm": 1500,
            "tilt_angle_deg": 15,
            "ground_clearance_mm": 800,
        },
        "materials": {"corrosion_category": "C5"},
        "code_pack": "Europe(Eurocode 1991-4)",
        "parameters": [],
    }


class FormBuildTests(unittest.TestCase):
    def test_every_parameter_is_listed(self) -> None:
        form = param_form.build(_case())
        keys = [row["key"] for group in form["groups"] for row in group["fields"]]
        # 设计案例里能改的都列出来了。
        for key in (
            "site.client_name",
            "site.design_code",
            "site.wind_speed",
            "site.terrain_category",
            "site.snow_exposure",
            "geometry.module_length_mm",
            "geometry.pile_embedment_depth_mm",
            "materials.corrosion_category",
            "site.documents.layout",
        ):
            self.assertIn(key, keys)

    def test_the_parameters_are_grouped(self) -> None:
        form = param_form.build(_case())
        labels = [group["label"] for group in form["groups"]]
        self.assertIn("设计条件", labels)
        self.assertIn("组件参数", labels)
        self.assertIn("资料清单", labels)

    def test_the_current_values_are_filled_in(self) -> None:
        form = param_form.build(_case())
        rows = {row["key"]: row for group in form["groups"] for row in group["fields"]}
        self.assertEqual(rows["site.client_name"]["value"], "客户甲")
        self.assertEqual(rows["geometry.module_length_mm"]["value"], "2384")
        self.assertEqual(rows["site.design_code"]["value"], "Europe(Eurocode 1991-4)")
        self.assertEqual(rows["site.terrain_category"]["value"], "II")

    def test_empty_values_are_marked(self) -> None:
        form = param_form.build(_case())
        rows = {row["key"]: row for group in form["groups"] for row in group["fields"]}
        self.assertTrue(rows["site.altitude_m"]["empty"])
        self.assertEqual(rows["site.altitude_m"]["value"], "")

    def test_choices_are_given_for_the_pick_ones(self) -> None:
        form = param_form.build(_case())
        rows = {row["key"]: row for group in form["groups"] for row in group["fields"]}
        terrain = rows["site.terrain_category"]
        self.assertEqual(terrain["type"], param_form.SELECT)
        self.assertEqual(
            [item["value"] for item in terrain["choices"]], ["0", "I", "II", "III", "IV"]
        )
        # 风险类别和地形类别用下拉框，选项短，挤在一起不占地方。
        self.assertEqual(rows["site.risk_category"]["type"], param_form.SELECT)
        orientation = rows["geometry.module_orientation"]
        self.assertEqual(orientation["type"], param_form.RADIO)

    def test_plain_values_are_inputs(self) -> None:
        form = param_form.build(_case())
        rows = {row["key"]: row for group in form["groups"] for row in group["fields"]}
        self.assertEqual(rows["site.wind_speed"]["type"], param_form.INPUT)
        self.assertEqual(rows["geometry.module_length_mm"]["type"], param_form.INPUT)

    def test_the_document_list_is_a_three_way_pick(self) -> None:
        form = param_form.build(_case())
        rows = {row["key"]: row for group in form["groups"] for row in group["fields"]}
        layout = rows["site.documents.layout"]
        self.assertEqual(layout["type"], param_form.RADIO)
        self.assertEqual(len(layout["choices"]), 3)
        self.assertEqual(layout["value"], "false")

    def test_a_case_with_no_values_still_builds(self) -> None:
        form = param_form.build(None)
        self.assertTrue(form["groups"])
        for group in form["groups"]:
            for row in group["fields"]:
                self.assertEqual(row["value"], "")


class CoerceTests(unittest.TestCase):
    def test_numbers_become_numbers(self) -> None:
        spec = {"value_type": param_form.NUMBER}
        self.assertEqual(param_form.coerce(spec, "2384"), 2384)
        self.assertEqual(param_form.coerce(spec, "13.25"), 13.25)
        self.assertIsNone(param_form.coerce(spec, ""))

    def test_booleans_become_booleans(self) -> None:
        spec = {"value_type": param_form.BOOLEAN}
        self.assertIs(param_form.coerce(spec, "true"), True)
        self.assertIs(param_form.coerce(spec, "false"), False)
        self.assertIsNone(param_form.coerce(spec, ""))

    def test_unknown_keys_are_dropped(self) -> None:
        values = param_form.coerce_all(None, {"site.wind_speed": "36", "site.nope": "1"})
        self.assertEqual(values, {"site.wind_speed": 36})


class SaveFormTests(unittest.TestCase):
    def test_saving_makes_a_new_revision(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_case(), ensure_ascii=False), encoding="utf-8")
            saved, message = save_form(path, {"geometry.pile_embedment_depth_mm": 1800})
            self.assertTrue(saved, message)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written["revision"], "r1")
            self.assertEqual(written["geometry"]["pile_embedment_depth_mm"], 1800)
            # 旧版留成快照。
            snapshot = case_revisions.read_snapshot(path, "r0")
            self.assertIsNotNone(snapshot)
            assert snapshot is not None
            self.assertEqual(snapshot["geometry"]["pile_embedment_depth_mm"], 1500)

    def test_saving_the_same_values_changes_nothing(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_case(), ensure_ascii=False), encoding="utf-8")
            saved, message = save_form(path, {"geometry.pile_embedment_depth_mm": 1500})
            self.assertFalse(saved)
            self.assertIn("没有改动", message)

    def test_saving_recomputes_the_status(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_case(), ensure_ascii=False), encoding="utf-8")
            saved, _message = save_form(path, {"site.altitude_m": 100})
            self.assertTrue(saved)
            written = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(written["status"], case_status.status_of(written))

    def test_saving_a_rejected_value_leaves_the_file_alone(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_case(), ensure_ascii=False), encoding="utf-8")
            before = path.read_text(encoding="utf-8")
            saved, message = save_form(path, {"site.terrain_category": "不存在的"})
            self.assertFalse(saved)
            self.assertIn("没有保存", message)
            self.assertEqual(path.read_text(encoding="utf-8"), before)

    def test_saving_without_a_case_fails(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            saved, message = save_form(path, {"site.wind_speed": 30})
            self.assertFalse(saved)
            self.assertIn("还没有设计案例", message)


class IntentTests(unittest.TestCase):
    def test_the_intent_is_recognised(self) -> None:
        self.assertEqual(
            parse_intent('{"intent":"show_design_parameters"}'), SHOW_PARAMS
        )

    def test_the_phrase_is_recognised_without_the_model(self) -> None:
        for text in ("展示设计参数", "显示设计参数", "列出所有设计参数", "看看设计参数"):
            self.assertTrue(asks_to_show_parameters(text), text)

    def test_showing_parameters_wins_over_a_plain_question(self) -> None:
        found = resolve_project_inquiry("inquire_project", "展示设计参数")
        self.assertEqual(found, SHOW_PARAMS)

    def test_calculating_still_wins(self) -> None:
        found = resolve_project_inquiry("inquire_project", "展示设计参数然后计算风荷载")
        self.assertNotEqual(found, SHOW_PARAMS)

    def test_the_other_resolvers_do_not_hijack_it(self) -> None:
        from agent.cad_request import resolve_cad_intent
        from agent.line_model import resolve_design_intent
        from agent.load_check import resolve_parameter_edit
        from agent.sap_request import resolve_sap_intent

        text = "展示设计参数"
        self.assertEqual(resolve_parameter_edit(SHOW_PARAMS, text), SHOW_PARAMS)
        self.assertEqual(resolve_design_intent(SHOW_PARAMS, text, []), SHOW_PARAMS)
        self.assertEqual(resolve_sap_intent(SHOW_PARAMS, text, []), SHOW_PARAMS)
        self.assertEqual(resolve_cad_intent(SHOW_PARAMS, text, []), SHOW_PARAMS)


class ParameterEndpointTests(unittest.TestCase):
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
        self.client_patcher = mock.patch("agent.server.store", self.store)
        self.client_patcher.start()
        self.addCleanup(mock.patch.stopall)
        from fastapi.testclient import TestClient

        self.client = TestClient(app)

    def test_the_table_is_served(self) -> None:
        response = self.client.get(f"/api/projects/{self.project['id']}/parameters")
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["mode"], "save")
        self.assertTrue(payload["groups"])

    def test_saving_through_the_api_makes_a_new_revision(self) -> None:
        response = self.client.post(
            f"/api/projects/{self.project['id']}/parameters",
            json={"values": {"geometry.pile_embedment_depth_mm": "1800"}},
        )
        self.assertEqual(response.status_code, 200)
        payload = response.json()
        self.assertEqual(payload["revision"], "r1")
        written = json.loads(self.path.read_text(encoding="utf-8"))
        self.assertEqual(written["geometry"]["pile_embedment_depth_mm"], 1800)

    def test_saving_an_unknown_parameter_is_ignored(self) -> None:
        response = self.client.post(
            f"/api/projects/{self.project['id']}/parameters",
            json={"values": {"site.nope": "1"}},
        )
        self.assertEqual(response.status_code, 400)

    def test_an_unknown_project_is_reported(self) -> None:
        response = self.client.get("/api/projects/nope/parameters")
        self.assertEqual(response.status_code, 404)


if __name__ == "__main__":
    unittest.main()
