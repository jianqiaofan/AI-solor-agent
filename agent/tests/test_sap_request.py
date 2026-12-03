"""调用 SAP2000 前先备齐荷载和线模。齐备后弹出对话框，点击确认才调用。draft 也可以调用。"""

from __future__ import annotations

import json
import os
import sys
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from agent.activity import SAP_RUNNING, bind_activity, reset_activity
from agent.intent import CHAT, DESIGN, LOADS
from agent.sap_request import answer_sap_request, resolve_sap_intent

_PACKAGE = Path(__file__).resolve().parents[2] / "subsystems" / "loads_sap2000"
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))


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
                "section": "OCT165x2.0",
                "length": 1.0,
                "forces": {"N": 0.0, "Vy": 0.0, "Vz": 1.5, "T": 0.0, "My": 0.0, "Mz": -2.5},
                "ratio": 0.42,
            }
        ],
        "reactions": [],
        "displacements": [],
    }
    design = {
        "table": "secton-octagon-165.json",
        "across_flats": "165",
        "across_flats_mm": 165.0,
        "material": "Q355B",
        "fy_mpa": 355.0,
        "phi": 0.9,
        "select_limit": 0.95,
        "accept_limit": 1.0,
        "combination_basis": "ASCE 7-16 第 2.3.1 节强度设计（LRFD）",
        "combinations": [{"id": "LRFD1", "formula": "1.4D"}],
        "rounds": [{"round": 1, "sections": {"B1": "OCT165x2.0"}, "ratios": {"B1": 0.42}}],
        "members": [{"id": "B1", "section": "OCT165x2.0", "ratio": 0.42, "governing": "LRFD1"}],
        "total_mass_kg": 8.48,
        "message": "",
    }
    return result, design


def _ready_case() -> dict:
    return {
        "schema_version": "1.0.0",
        "project_id": "SAMPLE",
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
    }


def _all_three() -> set[str]:
    """立柱材质、主梁截面高、主梁材质这三项。"""
    from agent import sap_choice

    return {
        sap_choice.COLUMN_MATERIAL,
        sap_choice.ACROSS_FLATS,
        sap_choice.BEAM_MATERIAL,
    }


ALL_THREE = _all_three()


def _set_choices(path: Path, column: str = "Q235B", across: str = "165", beam: str = "Q355B") -> None:
    """把三项定下来，写进设计案例和截面选择文件。

    立柱材质和主梁材质写进 design_case.json，主梁截面高写进 section_selection.json。
    """
    case = json.loads(path.read_text(encoding="utf-8"))
    case["materials"] = {
        "corrosion_category": None,
        "steel_grade": beam,
        "column_steel_grade": column,
    }
    path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
    (path.parent / "section_selection.json").write_text(
        json.dumps({"across_flats": across}), encoding="utf-8"
    )


class SapIntentTests(unittest.TestCase):
    def test_sap_request_is_not_a_load_or_a_line_model(self) -> None:
        self.assertEqual(resolve_sap_intent(CHAT, "调用SAP2000", []), "run_sap2000")
        self.assertEqual(resolve_sap_intent(LOADS, "计算内力", []), "run_sap2000")
        self.assertEqual(resolve_sap_intent(CHAT, "计算荷载", []), CHAT)
        self.assertEqual(resolve_sap_intent(DESIGN, "设计支架", []), DESIGN)
        self.assertEqual(resolve_sap_intent(CHAT, "什么是内力", []), CHAT)
        self.assertEqual(resolve_sap_intent(CHAT, "什么是应力比", []), CHAT)
        self.assertEqual(resolve_sap_intent(CHAT, "查看结构计算结果", []), "run_sap2000")
        self.assertEqual(resolve_sap_intent(CHAT, "展示应力比", []), "run_sap2000")
        self.assertEqual(resolve_sap_intent(CHAT, "重新力学计算", []), "run_sap2000")
        self.assertEqual(resolve_sap_intent(LOADS, "重新计算风荷载", []), LOADS)

    def test_follow_up_stays_on_sap(self) -> None:
        asking = [
            {"role": "assistant", "content": "还不能调用 SAP2000。\n还不能计算风荷载。"},
            {"role": "user", "content": "地形类别 II，暴露条件 windswept"},
        ]
        self.assertEqual(
            resolve_sap_intent(CHAT, "地形类别 II，暴露条件 windswept", asking),
            "run_sap2000",
        )
        holding = [
            {"role": "assistant", "content": "线模和荷载已经齐备。请在对话框里点击确认。点击确认之后才调用 SAP2000。"},
            {"role": "user", "content": "确认"},
        ]
        self.assertEqual(resolve_sap_intent(CHAT, "确认", holding), "run_sap2000")


class SapRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.ran = patch("sap2000.runner.run_design", return_value=_calculated_result()).start()
        self.addCleanup(patch.stopall)

    def test_missing_parameters_are_asked_and_sap_is_not_called(self) -> None:
        from agent.settings import ROOT

        sample = json.loads((ROOT / "fixtures" / "design_case.sample.json").read_text(encoding="utf-8"))
        sample["site"]["design_code"] = "Europe(Eurocode 1991-4)"
        sample["status"] = "confirmed"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(sample, ensure_ascii=False), encoding="utf-8")
            reply, _wrote, show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            self.assertTrue(reply.startswith("还不能调用 SAP2000"))
            self.assertIn("还不能设计支架线模", reply)
            self.assertIn("还不能计算", reply)
            self.assertNotIn("这次没有运行", reply)
            self.assertFalse(self.ran.called)
            self.assertNotIn("确认之前不会调用", reply)
            self.assertFalse(show)
            self.assertFalse(dialog)
            self.assertFalse((path.parent / "loads.json").exists())
            self.assertFalse((path.parent / "analysis_result.json").exists())

    def test_new_results_wait_for_confirmation(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            form: dict = {}
            reply, wrote, show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用 SAP2000 做结构计算"}],
                path,
                form_out=form,
            )
            self.assertTrue(wrote)
            self.assertTrue(show)
            # 三项还没定下来，先摆选择题，不弹 SAP2000 的确认框。
            self.assertFalse(dialog)
            self.assertIn("立柱材质", reply)
            self.assertIn("主梁截面高", reply)
            self.assertIn("主梁材质", reply)
            self.assertNotIn("SAP2000.exe", reply)
            self.assertIn("组件自重", reply)
            self.assertTrue((path.parent / "line_model.json").is_file())
            self.assertTrue((path.parent / "loads.json").is_file())
            self.assertFalse((path.parent / "analysis_result.json").exists())
            # 选择题一次问三项，每项都带上候选。
            self.assertEqual(form["mode"], "sap_choice")
            self.assertEqual(len(form["fields"]), 3)
            labels = {field["label"] for field in form["fields"]}
            self.assertIn("立柱钢构件材质", labels)
            self.assertIn("主梁截面高", labels)
            self.assertIn("主梁钢构件材质", labels)
            saved = json.loads((path.parent / "loads.json").read_text(encoding="utf-8"))
            by_id = {item["id"]: item for item in saved["cases"]}
            self.assertIn("D", by_id)
            self.assertIn("D_LINE", by_id)
            self.assertEqual(by_id["D_LINE"]["unit"], "kN/m")
            self.assertEqual(by_id["D_LINE"]["target"], "beam")
            self.assertEqual(by_id["D_LINE"]["value"], round(by_id["D"]["value"] * 2.384, 4))
            self.assertNotIn("W_QP_0_LINE", by_id)
            self.assertIn("W_0_F_LINE", by_id)
            self.assertIn("S_0_LINE", by_id)
            self.assertTrue(any(item.startswith("W_") for item in by_id))
            self.assertTrue(any(item.startswith("S_") for item in by_id))
            self.assertIn("主梁线荷载", reply)
            combos = {item["id"]: item["factors"] for item in saved["combinations"]}
            self.assertEqual(combos["LRFD1"], [{"case_id": "D", "factor": 1.4}])
            self.assertIn("LRFD5_W_0_F", combos)
            self.assertIn("LRFD4_W_0_F_S_0", combos)
            self.assertNotIn("LRFD4_W_60_0_F_S_0", combos)

    def test_confirmation_reaches_sap_without_inventing_forces(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            first, _wrote, _show, first_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "计算内力"}],
                path,
            )
            # 三项还没定下来，先摆选择题，不弹确认框。
            self.assertFalse(first_dialog)
            self.assertIn("立柱材质", first)
            self.assertFalse(self.ran.called)
            # 用户在选择题里把三项都定了。
            _set_choices(path)
            reply, wrote, show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [
                    {"role": "user", "content": "计算内力"},
                    {"role": "assistant", "content": first},
                    {"role": "user", "content": "确认这三项"},
                ],
                path,
                choices_ok=ALL_THREE,
            )
            # 三项齐了，这时候才等用户点确认。
            self.assertTrue(dialog)
            self.assertFalse(wrote)
            self.assertFalse(self.ran.called)
            called, called_wrote, called_show, called_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [
                    {"role": "user", "content": "计算内力"},
                    {"role": "assistant", "content": first},
                    {"role": "user", "content": "确认调用 SAP2000"},
                ],
                path,
                True,
            )
            self.assertTrue(called_wrote)
            self.assertFalse(called_show)
            self.assertFalse(called_dialog)
            self.assertIn("已用 SAP2000 完成计算", called)
            self.assertIn("SAP2000.exe", called)
            self.assertIn("B1", called)
            self.assertNotIn("这次没有运行", called)
            self.assertNotIn("请先确认设计案例", called)
            self.assertIn("设计合格", called)
            self.assertIn("OCT165x2.0", called)
            design = json.loads((path.parent / "section_design.json").read_text(encoding="utf-8"))
            self.assertEqual(design["members"][0]["governing"], "LRFD1")
            # 选定的截面高记下来了。
            self.assertEqual(
                json.loads((path.parent / "section_selection.json").read_text(encoding="utf-8"))["across_flats"],
                "165",
            )

    def test_the_three_choices_come_before_the_confirmation(self) -> None:
        """三项一次全问，问完才弹 SAP2000 的确认框。"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            form: dict = {}
            reply, _wrote, _show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                form_out=form,
            )
            self.assertFalse(dialog)
            self.assertIn("立柱材质", reply)
            self.assertIn("主梁截面高", reply)
            self.assertIn("主梁材质", reply)
            # 三项都带着候选，主梁截面高有 141 和 165。
            across = next(item for item in form["fields"] if item["key"] == "across_flats")
            self.assertEqual(
                [choice["value"] for choice in across["choices"]], ["141", "165"]
            )
            # 这一步还没调用 SAP2000。
            self.assertFalse(self.ran.called)

    def test_the_three_choices_are_asked_again_on_every_run(self) -> None:
        """每次调用之前都再确认一次这三项，默认选中上次定的那一个。"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            _set_choices(path, column="Q235B", across="141", beam="Q355B")
            form: dict = {}
            reply, _wrote, _show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "重新力学计算"}],
                path,
                form_out=form,
            )
            # 上次定过了也照样再问一遍，这时候才轮到问要不要调用。
            self.assertFalse(dialog)
            self.assertIn("立柱材质", reply)
            self.assertIn("主梁截面高", reply)
            self.assertIn("主梁材质", reply)
            # 默认建议就是上次定的那一个。
            values = {field["key"]: field["value"] for field in form["fields"]}
            self.assertEqual(values["materials.column_steel_grade"], "Q235B")
            self.assertEqual(values["across_flats"], "141")
            self.assertEqual(values["materials.steel_grade"], "Q355B")
            self.assertFalse(self.ran.called)

    def test_a_spoken_across_flats_becomes_the_default_choice(self) -> None:
        """对话里说了 141，就把它作为选择题里的默认值。"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            form: dict = {}
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                form_out=form,
            )
            reply, _wrote, _show, _dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "主梁用 141"}],
                path,
                form_out=form,
            )
            # 说了也不直接算，还是要过这三项。
            self.assertFalse(self.ran.called)
            self.assertIn("主梁材质", reply)
            values = {field["key"]: field["value"] for field in form["fields"]}
            self.assertEqual(values["across_flats"], "141")

    def test_existing_files_can_be_called_without_calculating_again(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _ready_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            before = (path.parent / "loads.json").read_text(encoding="utf-8")
            _set_choices(path)
            reply, _wrote, show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                choices_ok=ALL_THREE,
            )
            self.assertFalse(show)
            self.assertTrue(dialog)
            self.assertNotIn("SAP2000.exe", reply)
            self.assertEqual((path.parent / "loads.json").read_text(encoding="utf-8"), before)
            self.ran.reset_mock()
            called, _wrote, called_show, called_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                True,
            )
            self.assertFalse(called_show)
            self.assertFalse(called_dialog)
            self.assertIn("已用 SAP2000 完成计算", called)
            self.assertIn("SAP2000.exe", called)
            self.ran.assert_called_once()
            self.assertEqual((path.parent / "loads.json").read_text(encoding="utf-8"), before)

    def test_changed_arrangement_rebuilds_the_old_line_model(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _ready_case()
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            case["geometry"]["arrangement_columns"] = "11/22"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            _set_choices(path)
            reply, wrote, show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                choices_ok=ALL_THREE,
            )
            self.assertTrue(wrote)
            self.assertTrue(show)
            self.assertTrue(dialog)
            self.assertIn("点击确认之后才调用 SAP2000", reply)
            saved = json.loads((path.parent / "line_model.json").read_text(encoding="utf-8"))
            self.assertEqual(saved["arrangement_columns"], "11/22")
            self.assertIn("11 *", reply)

    def test_draft_case_can_be_sent_after_the_dialog(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _ready_case()
            case["status"] = "draft"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            _set_choices(path)
            reply, _wrote, _show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                choices_ok=ALL_THREE,
            )
            self.assertTrue(dialog)
            self.assertNotIn("请先确认设计案例", reply)
            self.assertNotIn("SAP2000.exe", reply)
            self.ran.reset_mock()
            called, _called_wrote, _called_show, called_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                True,
            )
            self.assertFalse(called_dialog)
            self.assertIn("已用 SAP2000 完成计算", called)
            self.assertIn("SAP2000.exe", called)
            self.assertNotIn("请先确认设计案例", called)
            self.ran.assert_called_once()
            self.assertEqual(json.loads(path.read_text(encoding="utf-8"))["status"], "draft")

    def test_saved_result_is_shown_with_its_time_and_sap_is_not_called(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            result, design = _calculated_result()
            result_path = path.parent / "analysis_result.json"
            result_path.write_text(json.dumps(result), encoding="utf-8")
            (path.parent / "section_design.json").write_text(json.dumps(design), encoding="utf-8")
            stamp = datetime.fromtimestamp(result_path.stat().st_mtime).strftime("%Y-%m-%d %H:%M")
            notes: list[str] = []
            token = bind_activity(notes.append)
            try:
                reply, wrote, show, dialog = answer_sap_request(
                    path.read_text(encoding="utf-8"),
                    "甲项目",
                    [{"role": "user", "content": "查看结构计算结果"}],
                    path,
                )
            finally:
                reset_activity(token)
            self.assertNotIn(SAP_RUNNING, notes)
            self.assertFalse(wrote)
            self.assertFalse(show)
            self.assertFalse(dialog)
            self.assertIn(f"计算时间是 {stamp}", reply)
            self.assertIn("这次没有重新调用 SAP2000", reply)
            self.assertIn("### 主梁", reply)
            self.assertIn("| B1 |", reply)
            self.assertNotIn("线模或荷载在这次计算之后有改动", reply)
            self.assertFalse(self.ran.called)
            again, _wrote, _show, again_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            self.assertFalse(again_dialog)
            self.assertIn("这次没有重新调用 SAP2000", again)
            self.assertFalse(self.ran.called)
            later = result_path.stat().st_mtime + 5
            os.utime(path.parent / "loads.json", (later, later))
            stale, _wrote, _show, stale_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "展示应力比"}],
                path,
            )
            self.assertFalse(stale_dialog)
            self.assertIn("线模或荷载在这次计算之后有改动", stale)
            self.assertIn("| B1 |", stale)
            self.assertFalse(self.ran.called)

    def test_explicit_recalculation_still_calls_sap(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            result, design = _calculated_result()
            (path.parent / "analysis_result.json").write_text(json.dumps(result), encoding="utf-8")
            (path.parent / "section_design.json").write_text(json.dumps(design), encoding="utf-8")
            # 三项都定过了，重算就按定的来。
            _set_choices(path)
            reply, _wrote, _show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "重新力学计算"}],
                path,
                choices_ok=ALL_THREE,
            )
            self.assertTrue(dialog)
            self.assertNotIn("这次没有重新调用 SAP2000", reply)
            self.assertFalse(self.ran.called)
            notes: list[str] = []
            token = bind_activity(notes.append)
            try:
                called, called_wrote, _show, called_dialog = answer_sap_request(
                    path.read_text(encoding="utf-8"),
                    "甲项目",
                    [{"role": "user", "content": "重新力学计算"}],
                    path,
                    True,
                )
            finally:
                reset_activity(token)
            self.assertIn(SAP_RUNNING, notes)
            self.assertTrue(called_wrote)
            self.assertFalse(called_dialog)
            self.assertIn("已用 SAP2000 完成计算", called)
            self.assertNotIn("这次没有重新调用 SAP2000", called)
            self.ran.assert_called_once()

    def test_view_without_a_saved_result_prepares_sap(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(_ready_case(), ensure_ascii=False), encoding="utf-8")
            _set_choices(path)
            reply, _wrote, _show, dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "查看结构计算结果"}],
                path,
                choices_ok=ALL_THREE,
            )
            self.assertTrue(reply.startswith("还没有 SAP2000 计算结果。"))
            self.assertTrue(dialog)
            self.assertIn("点击确认之后才调用 SAP2000", reply)
            self.assertFalse((path.parent / "analysis_result.json").exists())
            self.assertFalse(self.ran.called)

    def test_a_changed_column_material_marks_the_result_stale(self) -> None:
        """用户在对话里改立柱材质之后，已有的结果要提示重算。"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _ready_case()
            case["materials"] = {"steel_grade": "Q355B", "column_steel_grade": "Q235B"}
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "主梁用 165"}],
                path,
            )
            result, design = _calculated_result()
            design["column_material"] = "Q235B"
            (path.parent / "analysis_result.json").write_text(json.dumps(result), encoding="utf-8")
            (path.parent / "section_design.json").write_text(json.dumps(design), encoding="utf-8")
            # 材质没动，已有结果照旧能用。
            fresh, _wrote, _show, fresh_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "展示应力比"}],
                path,
            )
            self.assertIn("这次没有重新调用 SAP2000", fresh)
            self.assertNotIn("钢构件材质在这次计算之后有改动", fresh)
            # 用户在对话里把立柱材质改了。
            case["materials"]["column_steel_grade"] = "Q420"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            stale, _wrote, _show, stale_dialog = answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "展示应力比"}],
                path,
            )
            self.assertIn("钢构件材质在这次计算之后有改动", stale)
            self.assertIn("重新计算", stale)

    def test_a_changed_column_material_is_used_on_the_next_run(self) -> None:
        """立柱材质改了之后重算，SAP2000 收到的是新材质。"""
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            case = _ready_case()
            case["materials"] = {"steel_grade": "Q355B", "column_steel_grade": "Q235B"}
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            # 先备线模和荷载，再定那三项，才真的调用 SAP2000。
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
            )
            _set_choices(path)
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "确认这三项"}],
                path,
                choices_ok=ALL_THREE,
            )
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "调用SAP2000"}],
                path,
                True,
            )
            self.ran.assert_called_once()
            self.assertEqual(self.ran.call_args.kwargs["column_material_name"], "Q235B")
            case["materials"]["column_steel_grade"] = "Q420"
            path.write_text(json.dumps(case, ensure_ascii=False), encoding="utf-8")
            answer_sap_request(
                path.read_text(encoding="utf-8"),
                "甲项目",
                [{"role": "user", "content": "重新力学计算"}],
                path,
                True,
            )
            self.assertEqual(self.ran.call_count, 2)
            self.assertEqual(self.ran.call_args.kwargs["column_material_name"], "Q420")
