"""缺参数时，做出来一张表单让用户填。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent import param_gaps
from agent.load_check import answer_load_request, collect_updates
from agent.settings import ROOT


def _euro_case() -> dict:
    """一份 Eurocode 的案例，缺地形类别、暴露条件和雪荷载。"""
    sample = json.loads(
        (ROOT / "fixtures" / "design_case.sample.json").read_text(encoding="utf-8")
    )
    sample["site"]["design_code"] = "Europe(Eurocode 1991-4)"
    sample["code_pack"] = "Europe(Eurocode 1991-4)"
    sample["site"]["wind_speed_averaging"] = "10 min mean"
    sample["site"]["snow_load"] = None
    sample["site"]["snow_load_unit"] = None
    sample["site"].pop("terrain_category", None)
    sample["site"].pop("snow_exposure", None)
    return sample


class FieldSpecTests(unittest.TestCase):
    def test_terrain_is_a_dropdown(self) -> None:
        field = param_gaps.field("site.terrain_category")
        self.assertIsNotNone(field)
        self.assertEqual(field["type"], param_gaps.SELECT)
        values = [item["value"] for item in field["choices"]]
        self.assertEqual(values, ["0", "I", "II", "III", "IV"])

    def test_risk_category_is_a_dropdown(self) -> None:
        field = param_gaps.field("site.risk_category")
        self.assertIsNotNone(field)
        self.assertEqual(field["type"], param_gaps.SELECT)
        values = [item["value"] for item in field["choices"]]
        self.assertEqual(values, ["I", "II", "III", "IV"])

    def test_snow_load_is_an_input(self) -> None:
        field = param_gaps.field("site.snow_load")
        self.assertIsNotNone(field)
        self.assertEqual(field["type"], param_gaps.INPUT)

    def test_snow_exposure_is_a_radio_group(self) -> None:
        field = param_gaps.field("site.snow_exposure")
        self.assertIsNotNone(field)
        self.assertEqual(field["type"], param_gaps.RADIO)
        values = [item["value"] for item in field["choices"]]
        self.assertEqual(values, ["windswept", "normal", "sheltered"])

    def test_form_for_keeps_the_order(self) -> None:
        form = param_gaps.form_for(
            ["site.terrain_category", "site.snow_load", "site.snow_exposure"]
        )
        self.assertIsNotNone(form)
        keys = [item["key"] for item in form["fields"]]
        self.assertEqual(
            keys, ["site.terrain_category", "site.snow_load", "site.snow_exposure"]
        )

    def test_form_for_returns_none_when_nothing_is_fillable(self) -> None:
        self.assertIsNone(param_gaps.form_for(["site.not_a_field"]))
        self.assertIsNone(param_gaps.form_for([]))


class LoadFormTests(unittest.TestCase):
    def test_missing_values_produce_a_form(self) -> None:
        form: dict = {}
        answer, _wrote = answer_load_request(
            "calculate_loads",
            json.dumps(_euro_case(), ensure_ascii=False),
            "甲项目",
            [{"role": "user", "content": "计算荷载"}],
            None,
            form,
        )
        self.assertIn("还不能计算", answer)
        self.assertTrue(form)
        keys = [item["key"] for item in form["fields"]]
        self.assertIn("site.terrain_category", keys)
        self.assertIn("site.snow_exposure", keys)
        self.assertIn("site.snow_load", keys)

    def test_the_form_has_the_right_controls(self) -> None:
        form: dict = {}
        answer_load_request(
            "calculate_loads",
            json.dumps(_euro_case(), ensure_ascii=False),
            "甲项目",
            [{"role": "user", "content": "计算荷载"}],
            None,
            form,
        )
        by_key = {item["key"]: item for item in form["fields"]}
        self.assertEqual(by_key["site.terrain_category"]["type"], param_gaps.SELECT)
        self.assertEqual(by_key["site.snow_exposure"]["type"], param_gaps.RADIO)
        self.assertEqual(by_key["site.snow_load"]["type"], param_gaps.INPUT)

    def test_no_form_when_everything_is_there(self) -> None:
        case = _euro_case()
        case["site"]["terrain_category"] = "II"
        case["site"]["snow_exposure"] = "windswept"
        case["site"]["snow_load"] = 1.5
        case["site"]["snow_load_unit"] = "KN/m2"
        case["site"]["wind_speed"] = 25.3
        case["site"]["wind_speed_unit"] = "m/s"
        case["geometry"].update(
            {
                "module_length_mm": 2384,
                "module_width_mm": 1303,
                "ground_clearance_mm": 800,
                "module_weight_kg": 383,
            }
        )
        form: dict = {}
        answer_load_request(
            "calculate_loads",
            json.dumps(case, ensure_ascii=False),
            "甲项目",
            [{"role": "user", "content": "计算荷载"}],
            None,
            form,
        )
        self.assertFalse(form)

    def test_the_filled_values_are_understood(self) -> None:
        # 表单提交时说的是中文名字，这些都要认得出来。
        updates = collect_updates(
            "地形类别 是 II，雪荷载 是 1.5，雪荷载单位 是 KN/m2，雪荷载暴露条件 是 windswept"
        )
        self.assertEqual(updates["site.terrain_category"], "II")
        self.assertEqual(updates["site.snow_exposure"], "windswept")
        self.assertEqual(updates["site.snow_load"], 1.5)
        self.assertEqual(updates["site.snow_load_unit"], "KN/m2")

    def test_every_form_label_round_trips(self) -> None:
        """表单上填的值，助手都要认得出来。"""
        text = (
            "风速 是 25.3，风速单位 是 m/s，组件长度 是 2384，组件宽度 是 1303，"
            "组件下沿离地高度 是 800，地形类别 是 II，雪荷载 是 1.5，"
            "雪荷载单位 是 KN/m2，雪荷载暴露条件 是 windswept，组件重量 是 383"
        )
        updates = collect_updates(text)
        self.assertEqual(updates["site.wind_speed"], 25.3)
        self.assertEqual(updates["site.wind_speed_unit"], "m/s")
        self.assertEqual(updates["geometry.module_length_mm"], 2384)
        self.assertEqual(updates["geometry.module_width_mm"], 1303)
        self.assertEqual(updates["geometry.ground_clearance_mm"], 800)
        self.assertEqual(updates["site.terrain_category"], "II")
        self.assertEqual(updates["site.snow_load"], 1.5)
        self.assertEqual(updates["site.snow_load_unit"], "KN/m2")
        self.assertEqual(updates["site.snow_exposure"], "windswept")
        self.assertEqual(updates["geometry.module_weight_kg"], 383)

    def test_the_filled_values_reach_the_case(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _euro_case()
            path.write_text(json.dumps(case, ensure_ascii=False, indent=2), encoding="utf-8")
            answer_load_request(
                "calculate_loads",
                path.read_text(encoding="utf-8"),
                "甲项目",
                [
                    {
                        "role": "user",
                        "content": "地形类别 是 II，雪荷载暴露条件 是 windswept，雪荷载 是 1.5",
                    }
                ],
                path,
            )
            after = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(after["site"]["terrain_category"], "II")
            self.assertEqual(after["site"]["snow_exposure"], "windswept")
            self.assertEqual(after["site"]["snow_load"], 1.5)


class PendingFormTests(unittest.TestCase):
    """刷新页面以后，表单还要在。"""

    def test_pending_form_lists_the_missing_values(self) -> None:
        from agent.load_check import pending_form

        form = pending_form(_euro_case())
        self.assertIsNotNone(form)
        keys = [item["key"] for item in form["fields"]]
        self.assertIn("site.terrain_category", keys)
        self.assertIn("site.snow_exposure", keys)
        self.assertIn("site.snow_load", keys)

    def test_pending_form_is_none_when_nothing_is_missing(self) -> None:
        from agent.load_check import pending_form

        case = _euro_case()
        case["site"]["terrain_category"] = "II"
        case["site"]["snow_exposure"] = "windswept"
        case["site"]["snow_load"] = 1.5
        case["site"]["snow_load_unit"] = "KN/m2"
        case["site"]["wind_speed"] = 25.3
        case["site"]["wind_speed_unit"] = "m/s"
        case["geometry"].update(
            {
                "module_length_mm": 2384,
                "module_width_mm": 1303,
                "ground_clearance_mm": 800,
                "module_weight_kg": 383,
            }
        )
        self.assertIsNone(pending_form(case))

    def test_pending_form_is_none_when_the_code_is_not_chosen(self) -> None:
        from agent.load_check import pending_form

        case = _euro_case()
        case["site"]["design_code"] = "USA(ASCE7-05)"
        case["code_pack"] = "USA(ASCE7-05)"
        self.assertIsNone(pending_form(case))


class LineModelFormTests(unittest.TestCase):
    def test_missing_geometry_produces_a_form(self) -> None:
        from agent.line_model import answer_line_model

        case = {
            "site": {"design_code": "USA(ASCE7-16)"},
            "geometry": {"module_length_mm": None, "module_width_mm": None},
        }
        form: dict = {}
        reply, _wrote, _show = answer_line_model(
            json.dumps(case, ensure_ascii=False),
            "甲项目",
            [{"role": "user", "content": "设计支架"}],
            None,
            form,
        )
        self.assertIn("还不能设计支架线模", reply)
        keys = [item["key"] for item in form.get("fields", [])]
        self.assertIn("geometry.module_length_mm", keys)
        self.assertIn("geometry.module_width_mm", keys)


if __name__ == "__main__":
    unittest.main()
