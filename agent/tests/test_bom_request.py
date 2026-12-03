"""生成 BOM 清单。

清单只读成果目录里已有的文件，缺哪一步就指出缺哪一步，不自己算。
立柱和主梁按本项目实际数据填进去，其余材料保持模板原样。
"""

from __future__ import annotations

import json
import sys
import unittest
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import mock

from openpyxl import load_workbook

from agent import bom_request
from agent.intent import BOM, CHAT, REPORT

_PACKAGE = Path(__file__).resolve().parents[2] / "subsystems" / "bom"
if str(_PACKAGE) not in sys.path:
    sys.path.insert(0, str(_PACKAGE))

TEMPLATE = _PACKAGE / "assets" / "bom_template.xlsx"


def _case() -> dict:
    return {
        "site": {"project_name": "甲项目"},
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
        "columns": [
            {"y_mm": 1161, "kind": "normal"},
            {"y_mm": 6561, "kind": "normal"},
            {"y_mm": 11961, "kind": "drive"},
            {"y_mm": 17361, "kind": "normal"},
        ],
    }


def _section() -> dict:
    return {
        "material": "Q355B",
        "column_material": "Q235B",
        "across_flats": "141",
        "members": [
            {
                "id": "B1",
                "role": "beam",
                "section": "OCT141x2.0",
                "length_m": 1.161,
                "mass_kg_per_m": 7.2315,
                "ratio": 0.4927,
            },
            {
                "id": "B2",
                "role": "beam",
                "section": "OCT141x4.0",
                "length_m": 5.4,
                "mass_kg_per_m": 14.2549,
                "ratio": 0.51,
            },
            {
                "id": "C1",
                "role": "column",
                "section": "W6X15.5",
                "length_m": 1.396,
                "mass_kg_per_m": 23.0976,
                "ratio": 0.9896,
            },
            {
                "id": "C2",
                "role": "column",
                "section": "W6X6",
                "length_m": 1.396,
                "mass_kg_per_m": 8.649,
                "ratio": 0.8,
            },
        ],
    }


class BomRequestTests(unittest.TestCase):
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
        self._write("section_design.json", _section())
        self._write("line_model.json", _line_model())

    # ------------------------------------------------------------ 意图路由

    def test_asking_for_a_bom_goes_to_the_bom_step(self) -> None:
        for text in ("生成 BOM 清单", "出BOM清单", "要物料清单", "重新生成BOM清单"):
            self.assertEqual(
                bom_request.resolve_bom_intent(CHAT, text, []),
                BOM,
                text,
            )

    def test_a_report_request_is_not_taken_over(self) -> None:
        self.assertEqual(
            bom_request.resolve_bom_intent(CHAT, "生成计算书", []),
            CHAT,
        )

    def test_a_bom_request_beats_the_report_step(self) -> None:
        self.assertEqual(
            bom_request.resolve_bom_intent(REPORT, "生成 BOM 清单", []),
            BOM,
        )

    def test_asking_about_the_word_is_chat(self) -> None:
        self.assertEqual(
            bom_request.resolve_bom_intent(CHAT, "BOM是什么意思", []),
            CHAT,
        )

    # ------------------------------------------------------------ 生成

    def test_the_bom_is_written(self) -> None:
        self._write_all()
        answer, wrote = bom_request.answer_bom_request(
            "甲项目", self.results / "design_case.json"
        )
        self.assertTrue(wrote)
        self.assertTrue((self.results / "BOM清单.xlsx").is_file())
        self.assertTrue((self.results / "bom.json").is_file())
        self.assertIn("已生成 BOM 清单", answer)

    def test_a_missing_input_names_what_is_missing(self) -> None:
        self._write("design_case.json", _case())
        answer, wrote = bom_request.answer_bom_request(
            "甲项目", self.results / "design_case.json"
        )
        self.assertFalse(wrote)
        self.assertIn("section_design.json", answer)

    def test_nothing_is_written_without_a_design_case(self) -> None:
        answer, wrote = bom_request.answer_bom_request("甲项目", None)
        self.assertFalse(wrote)
        self.assertFalse((self.results / "BOM清单.xlsx").exists())
        self.assertIn("没有生成 BOM 清单", answer)

    def test_a_missing_dependency_says_which_one(self) -> None:
        self._write_all()
        with mock.patch.object(
            bom_request, "_missing_dependency", return_value="openpyxl"
        ):
            answer, wrote = bom_request.answer_bom_request(
                "甲项目", self.results / "design_case.json"
            )
        self.assertFalse(wrote)
        self.assertFalse((self.results / "BOM清单.xlsx").exists())
        self.assertIn("openpyxl", answer)

    # ------------------------------------------------------------ 清单内容

    def test_the_posts_and_beams_are_the_project_ones(self) -> None:
        self._write_all()
        bom_request.answer_bom_request("甲项目", self.results / "design_case.json")
        sheet = load_workbook(self.results / "BOM清单.xlsx").worksheets[0]
        names = [sheet.cell(row, 2).value for row in (3, 4, 5, 6)]
        specs = [sheet.cell(row, 4).value for row in (3, 4, 5, 6)]
        self.assertEqual(
            names,
            [
                "非驱动立柱Non-Drive Post 1",
                "非驱动立柱Non-Drive Post 2",
                "Torque Tube1",
                "Torque Tube2",
            ],
        )
        # 八角管写成 S，H 型钢写成 *。
        self.assertEqual(specs, ["W6*15.5", "W6*6", "S141x2.0", "S141x4.0"])

    def test_the_other_materials_are_left_alone(self) -> None:
        self._write_all()
        bom_request.answer_bom_request("甲项目", self.results / "design_case.json")
        sheet = load_workbook(self.results / "BOM清单.xlsx").worksheets[0]
        # 模板上第 9 行起是檩条。立柱主梁占 4 行，比模板少 2 行，
        # 檩条就往上挪 2 行，落在第 7 行。
        self.assertEqual(sheet.cell(7, 2).value, "Purlin1")
        self.assertEqual(sheet.cell(8, 2).value, "Purlin2")
        # 模板上紧固件那一段的标题在第 30 行第 7 列，现在挪到第 28 行。
        self.assertEqual(sheet.cell(28, 7).value, "紧固件")
        # 电气&机械那一段的标题在第 50 行第 7 列，现在挪到第 48 行。
        self.assertEqual(sheet.cell(48, 7).value, "电气&机械")

    def test_the_row_numbering_does_not_break(self) -> None:
        self._write_all()
        bom_request.answer_bom_request("甲项目", self.results / "design_case.json")
        sheet = load_workbook(self.results / "BOM清单.xlsx").worksheets[0]
        numbers = [sheet.cell(row, 1).value for row in range(3, 7)]
        self.assertEqual(numbers, [1, 2, 3, 4])
        self.assertEqual(sheet.cell(5, 1).value, 3)
        self.assertEqual(sheet.cell(6, 1).value, 4)

    def test_the_merged_cells_and_conditions_move_with_the_rows(self) -> None:
        self._write_all()
        bom_request.answer_bom_request("甲项目", self.results / "design_case.json")
        sheet = load_workbook(self.results / "BOM清单.xlsx").worksheets[0]
        merged = {str(item) for item in sheet.merged_cells.ranges}
        # 模板上 P51:P62，删掉 2 行后变成 P49:P60。
        self.assertIn("P49:P60", merged)
        ranges = {str(group.sqref) for group in sheet.conditional_formatting}
        self.assertIn("D3:D27", ranges)
        self.assertIn("D49:D60", ranges)

    def test_the_json_carries_the_rows(self) -> None:
        self._write_all()
        bom_request.answer_bom_request("甲项目", self.results / "design_case.json")
        document = json.loads((self.results / "bom.json").read_text(encoding="utf-8"))
        self.assertEqual(document["kind"], "bom")
        self.assertEqual(len(document["posts"]), 2)
        self.assertEqual(len(document["beams"]), 2)
        self.assertEqual(document["posts"][0]["spec"], "W6X15.5")
        self.assertEqual(document["totals"]["post_count"], 2)
        self.assertEqual(document["totals"]["beam_count"], 2)


if __name__ == "__main__":
    unittest.main()
