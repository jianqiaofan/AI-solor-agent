"""主梁截面高的选型：认话里的 141/165，记住选定的那个。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent.beam_section import (
    ACROSS_FLATS_OPTIONS,
    chosen_across_flats,
    parse_across_flats,
    read_selection,
    write_selection,
)


class ParseAcrossFlatsTests(unittest.TestCase):
    def test_the_two_product_sizes_are_recognized(self) -> None:
        self.assertEqual(parse_across_flats("主梁用 141"), "141")
        self.assertEqual(parse_across_flats("主梁用 165"), "165")
        self.assertEqual(parse_across_flats("主梁改成 165"), "165")
        self.assertEqual(parse_across_flats("换成 141"), "141")
        self.assertEqual(parse_across_flats("主梁截面用 141 规格"), "141")
        self.assertEqual(parse_across_flats("选 165"), "165")

    def test_other_numbers_are_not_mistaken_for_a_size(self) -> None:
        self.assertIsNone(parse_across_flats("确认"))
        self.assertIsNone(parse_across_flats("立柱间距 5000"))
        self.assertIsNone(parse_across_flats("组件长度 2384"))
        self.assertIsNone(parse_across_flats(""))
        self.assertIsNone(parse_across_flats("主梁用 200"))

    def test_a_number_inside_a_longer_number_is_not_matched(self) -> None:
        self.assertIsNone(parse_across_flats("用 1410"))
        self.assertIsNone(parse_across_flats("用 1165"))


class SelectionFileTests(unittest.TestCase):
    def test_nothing_is_chosen_at_the_start(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertIsNone(chosen_across_flats(root))
            self.assertEqual(read_selection(root), {})

    def test_the_choice_is_remembered(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            self.assertTrue(write_selection(root, "141"))
            self.assertEqual(chosen_across_flats(root), "141")
            self.assertEqual(read_selection(root)["across_flats"], "141")
            # 换一次就换掉。
            write_selection(root, "165")
            self.assertEqual(chosen_across_flats(root), "165")

    def test_the_two_options_are_the_two_product_sizes(self) -> None:
        self.assertEqual(sorted(ACROSS_FLATS_OPTIONS), ["141", "165"])


class MaterialChangeTests(unittest.TestCase):
    """用户在对话里改立柱材质之后，已有的结果要算作过期。"""

    def test_a_changed_column_material_makes_the_saved_result_stale(self) -> None:
        from agent.sap_request import _materials_changed

        design = {"material": "Q355B", "column_material": "Q235B"}
        case = json.dumps({"materials": {"steel_grade": "Q355B", "column_steel_grade": "Q420"}})
        self.assertTrue(_materials_changed(case, design))

    def test_an_unchanged_material_keeps_the_saved_result(self) -> None:
        from agent.sap_request import _materials_changed

        design = {"material": "Q355B", "column_material": "Q420"}
        case = json.dumps({"materials": {"steel_grade": "Q355B", "column_steel_grade": "Q420"}})
        self.assertFalse(_materials_changed(case, design))

    def test_a_missing_material_is_not_a_change(self) -> None:
        from agent.sap_request import _materials_changed

        design = {"material": "Q355B", "column_material": "Q420"}
        case = json.dumps({"materials": {"steel_grade": None, "column_steel_grade": None}})
        self.assertFalse(_materials_changed(case, design))


if __name__ == "__main__":
    unittest.main()
