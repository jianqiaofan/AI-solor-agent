"""生成结构计算书。

计算书只读成果目录里已有的文件，缺哪一步就指出缺哪一步，不自己算。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from agent import report_request
from agent.intent import CHAT, REPORT, SAP

_PACKAGE = Path(__file__).resolve().parents[2] / "subsystems" / "report"
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))


def _case() -> dict:
    return {
        "revision": "v1",
        "code_pack": "USA(ASCE7-16)",
        "site": {
            "project_name": "甲项目",
            "client_name": "乙客户",
            "country": "甲地",
            "capacity_mw_dc": 1.2528,
            "latitude": "13.25",
            "latitude_hemisphere": "N",
            "longitude": "176.2",
            "longitude_hemisphere": "E",
            "altitude_m": 5.0,
            "geological_type": "Type 2",
            "design_code": "USA(ASCE7-16)",
            "wind_speed": 36,
            "wind_speed_unit": "m/s",
            "wind_speed_averaging": "3 s gust",
            "snow_load": 0.5,
            "snow_load_unit": "KN/m2",
            "seismic_load": None,
            "seismic_load_unit": "KN/m2",
            "temperature_low_c": -25,
            "temperature_high_c": 50,
            "risk_category": "II",
            "documents": {
                "module_datasheet": False,
                "layout": False,
                "site_geological_plan": False,
                "pull_out_test_report": False,
                "topographic_drawing": False,
                "cable_route_plan": False,
            },
            "remarks": "Pitch: 6.13m",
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
            "tilt_angle_deg": 15,
            "foundation_type": "Ramming Pile",
            "pile_embedment_depth_mm": 1500,
            "ground_clearance_mm": 800,
        },
        "materials": {
            "corrosion_category": "C5",
            "steel_grade": "Q355B",
            "column_steel_grade": "Q235B",
        },
    }


def _line_model() -> dict:
    return {
        "h_mm": 1396,
        "length_mm": 18522,
        "tilt_angle_deg": 60,
        "columns": [
            {"y_mm": 1161, "kind": "normal"},
            {"y_mm": 6561, "kind": "normal"},
            {"y_mm": 11961, "kind": "drive"},
            {"y_mm": 17361, "kind": "normal"},
        ],
    }


def _loads() -> dict:
    return {
        "cases": [
            {
                "id": "W_QH_0",
                "name": "速度风压 qh（倾角 0°）",
                "unit": "kN/m2",
                "value": 0.5736,
                "target": "module",
            },
            {
                "id": "D",
                "name": "组件自重",
                "unit": "kN/m2",
                "value": 1.2091,
                "target": "module",
            },
            {
                "id": "D_LINE",
                "name": "组件自重线荷载",
                "unit": "kN/m",
                "value": 2.8825,
                "target": "beam",
            },
        ],
        "combinations": [
            {
                "id": "LRFD1",
                "factors": [{"case_id": "D", "factor": 1.4}],
            },
            {
                "id": "LRFD2_S_0",
                "factors": [
                    {"case_id": "D", "factor": 1.2},
                    {"case_id": "S_0", "factor": 0.5},
                ],
            },
        ],
        "trace": [
            {
                "formula_id": "wind.ke",
                "clause": "ASCE 7-16 式 26.9-1",
                "expression": "Ke = exp(-0.0000362·zg)",
                "substitution": "zg = 0.0 ft",
                "result": 1.0,
                "unit": "",
            }
        ],
    }


def _analysis() -> dict:
    return {
        "check_status": "passed",
        "model_file": "D:/projects/甲项目/成果/SAP2000/model.sdb",
        "members": [
            {
                "id": "B1",
                "section": "OCT141x2.0",
                "length": 1.161,
                "forces": {
                    "N": 0.0,
                    "Vy": 8.1988,
                    "Vz": 0.0,
                    "T": 0.0,
                    "My": 0.0,
                    "Mz": -4.7594,
                },
                "ratio": 0.4927,
            },
            {
                "id": "C1",
                "section": "W6X15.5",
                "length": 1.396,
                "forces": {
                    "N": -27.5054,
                    "Vy": 0.0,
                    "Vz": 8.0133,
                    "T": 0.0,
                    "My": -11.1865,
                    "Mz": 0.0,
                },
                "ratio": 0.9896,
            },
        ],
    }


def _section() -> dict:
    return {
        "table": "section-octagon-141.json",
        "across_flats_mm": 141,
        "column_table": "section-w.json",
        "material": "Q355B",
        "fy_mpa": 355,
        "materials_available": ["Q355B", "Q235B"],
        "column_material": "Q235B",
        "column_fy_mpa": 235,
        "column_materials_available": ["Q235B", "Q355B"],
        "phi": 0.9,
        "select_limit": 0.95,
        "accept_limit": 1,
        "combination_basis": "ASCE 7-16 第 2.3.1 节强度设计（LRFD）。",
        "check": "每个输出点：σ = |N|/A + √(M2²+M3²)/W。",
        "rounds": [
            {
                "round": 1,
                "sections": {"B1": "OCT141x2.0", "C1": "W6X6"},
                "ratios": {"B1": 0.4927, "C1": 6.0231},
            },
            {
                "round": 2,
                "sections": {"B1": "OCT141x2.0", "C1": "W6X15.5"},
                "ratios": {"B1": 0.4927, "C1": 0.9896},
            },
        ],
        "members": [
            {
                "id": "B1",
                "role": "beam",
                "section": "OCT141x2.0",
                "length_m": 1.161,
                "mass_kg_per_m": 7.2315,
                "mass_kg": 8.4,
                "ratio": 0.4927,
                "governing": "LRFD3_S_0_W_0_A_W",
            },
            {
                "id": "C1",
                "role": "column",
                "section": "W6X15.5",
                "length_m": 1.396,
                "mass_kg_per_m": 23.0976,
                "mass_kg": 32.24,
                "ratio": 0.9896,
                "governing": "LRFD3_S_0_W_0_A_W",
            },
        ],
        "total_mass_kg": 336.36,
        "message": "全部杆件满足验收限值。",
    }


class ReportRequestTests(unittest.TestCase):
    def setUp(self) -> None:
        self.folder = TemporaryDirectory()
        self.addCleanup(self.folder.cleanup)
        self.results = Path(self.folder.name)

    def _write(self, name: str, payload: dict) -> None:
        (self.results / name).write_text(
            json.dumps(payload, ensure_ascii=False), encoding="utf-8"
        )

    def _write_all(self) -> None:
        self._write("design_case.json", _case())
        self._write("loads.json", _loads())
        self._write("analysis_result.json", _analysis())
        self._write("section_design.json", _section())
        self._write("line_model.json", _line_model())

    # ------------------------------------------------------------ 意图路由

    def test_asking_for_a_report_goes_to_the_report_step(self) -> None:
        for text in ("生成计算书", "出结构计算书", "写一份结构计算报告"):
            self.assertEqual(
                report_request.resolve_report_intent(CHAT, text, []),
                REPORT,
                text,
            )

    def test_asking_about_the_word_is_chat(self) -> None:
        self.assertEqual(
            report_request.resolve_report_intent(CHAT, "计算书是什么", []),
            CHAT,
        )

    def test_sap_first_keeps_the_sap_step(self) -> None:
        self.assertEqual(
            report_request.resolve_report_intent(CHAT, "调用 SAP2000 然后出计算书", []),
            SAP,
        )

    def test_a_plain_sap_request_is_not_taken_over(self) -> None:
        self.assertEqual(
            report_request.resolve_report_intent(CHAT, "调用SAP2000", []),
            CHAT,
        )

    # ------------------------------------------------------------ 生成

    def test_the_report_is_written(self) -> None:
        self._write_all()
        answer, wrote = report_request.answer_report_request(
            "甲项目", self.results / "design_case.json"
        )
        self.assertTrue(wrote)
        self.assertTrue((self.results / "计算书.docx").is_file())
        self.assertIn("已生成结构计算书", answer)
        self.assertIn("0.990", answer)

    def test_a_missing_input_names_what_is_missing(self) -> None:
        self._write("design_case.json", _case())
        answer, wrote = report_request.answer_report_request(
            "甲项目", self.results / "design_case.json"
        )
        self.assertFalse(wrote)
        self.assertIn("loads.json", answer)

    def test_nothing_is_written_without_a_design_case(self) -> None:
        answer, wrote = report_request.answer_report_request("甲项目", None)
        self.assertFalse(wrote)
        self.assertFalse((self.results / "计算书.docx").exists())
        self.assertIn("没有生成计算书", answer)

    def test_the_generated_document_has_the_chapters(self) -> None:
        from docx import Document

        self._write_all()
        report_request.answer_report_request(
            "甲项目", self.results / "design_case.json"
        )
        document = Document(self.results / "计算书.docx")
        texts = [p.text.strip() for p in document.paragraphs if p.text.strip()]
        for title in (
            "一、设计依据",
            "二、项目概况与设计条件",
            "三、结构布置与几何",
            "四、材料与截面",
            "五、荷载计算",
            "六、荷载组合",
            "七、计算模型与边界条件",
            "八、内力计算结果",
            "九、强度验算",
        ):
            self.assertIn(title, texts, title)
        # 十一章：设计依据到结论。
        self.assertTrue(any(t.startswith("十、") for t in texts))

    def test_the_document_carries_the_project_numbers(self) -> None:
        from docx import Document

        self._write_all()
        report_request.answer_report_request(
            "甲项目", self.results / "design_case.json"
        )
        document = Document(self.results / "计算书.docx")
        blob = "\n".join(p.text for p in document.paragraphs)
        for table in document.tables:
            for row in table.rows:
                for cell in row.cells:
                    blob += "\n" + cell.text
        self.assertIn("甲项目", blob)
        self.assertIn("OCT141x2.0", blob)
        self.assertIn("0.9896", blob)

    def test_the_table_of_contents_is_a_field(self) -> None:
        from docx import Document

        self._write_all()
        report_request.answer_report_request(
            "甲项目", self.results / "design_case.json"
        )
        document = Document(self.results / "计算书.docx")
        xml = document.element.xml
        self.assertIn("TOC", xml)
        self.assertIn("fldChar", xml)


if __name__ == "__main__":
    unittest.main()
