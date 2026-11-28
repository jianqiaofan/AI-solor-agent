"""W 形钢截面表：数据、排序和立柱材质。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sap2000.sections import (
    COLUMN_MATERIALS,
    column_table,
    load_sections,
    material_names,
    select_material,
    table_materials,
    write_column_table,
)
from sap2000.w_shapes import (
    AISC_W_SHAPES,
    COLUMN_SECTION_NAMES,
    parse_name,
    w_shape,
)


class WShapeTests(unittest.TestCase):
    def test_the_real_aisc_shapes_keep_their_published_values(self) -> None:
        for name, raw in AISC_W_SHAPES.items():
            section = w_shape(name)
            self.assertTrue(section["rolled"])
            # 换算回英制，应与 AISC 原值一致。
            self.assertAlmostEqual(section["area_mm2"] / 25.4**2, raw["A"], places=2)
            self.assertAlmostEqual(section["depth_mm"] / 25.4, raw["d"], places=3)
            self.assertAlmostEqual(section["flange_width_mm"] / 25.4, raw["bf"], places=3)
            self.assertAlmostEqual(section["web_thickness_mm"] / 25.4, raw["tw"], places=4)
            self.assertAlmostEqual(section["flange_thickness_mm"] / 25.4, raw["tf"], places=4)
            self.assertAlmostEqual(section["I_mm4"] / 25.4**4, raw["Ix"], places=1)
            self.assertAlmostEqual(section["I_weak_mm4"] / 25.4**4, raw["Iy"], places=1)
            self.assertAlmostEqual(section["W_el_mm3"] / 25.4**3, raw["Sx"], places=1)
            self.assertAlmostEqual(section["W_el_weak_mm3"] / 25.4**3, raw["Sy"], places=2)

    def test_the_mass_matches_the_nominal_weight(self) -> None:
        # AISC 的 1 lb/ft = 0.45359237 kg / 0.3048 m。
        for name, raw in AISC_W_SHAPES.items():
            section = w_shape(name)
            expect = float(raw["A"]) * 25.4**2 * 1e-6 * 7850.0
            self.assertAlmostEqual(section["mass_kg_per_m"], expect, places=1)

    def test_the_requested_shapes_are_all_there_and_sorted(self) -> None:
        wanted = {
            "W6X6", "W6X6.5", "W6X7", "W6X7.5", "W6X8", "W6X8.5", "W6X9", "W6X9.5",
            "W6X10", "W6X10.5", "W6X11", "W6X11.5", "W6X12", "W6X12.5", "W6X13",
            "W6X13.5", "W6X14", "W6X14.5", "W6X15", "W6X15.5",
            "W8X10", "W8X10.5", "W8X11", "W8X11.5", "W8X12", "W8X12.5", "W8X13",
            "W8X13.5", "W8X14", "W8X14.5", "W8X15", "W8X15.5", "W8X16", "W8X16.5",
            "W8X17", "W8X17.5", "W8X18", "W8X18.5", "W8X19", "W8X19.5", "W8X20",
            "W8X20.5", "W8X21", "W8X21.5", "W8X22", "W8X22.5", "W8X23", "W8X23.5",
            "W8X24", "W8X24.5", "W8X25",
        }
        self.assertEqual(set(COLUMN_SECTION_NAMES), wanted)
        # 先 W6 后 W8，同系列按重量从小到大，.5 档排在整数档之后。
        keys = [
            (parse_name(name)[0], parse_name(name)[1], parse_name(name)[1] != int(parse_name(name)[1]))
            for name in COLUMN_SECTION_NAMES
        ]
        self.assertEqual(keys, sorted(keys))
        self.assertEqual(COLUMN_SECTION_NAMES[0], "W6X6")
        self.assertEqual(COLUMN_SECTION_NAMES[1], "W6X6.5")
        self.assertEqual(COLUMN_SECTION_NAMES[-1], "W8X25")

    def test_the_non_rolled_shapes_are_marked_and_say_where_they_came_from(self) -> None:
        for name in COLUMN_SECTION_NAMES:
            section = w_shape(name)
            if name in AISC_W_SHAPES:
                self.assertTrue(section["rolled"], name)
                self.assertIn("AISC Shapes Database", section["aisc_source"])
            else:
                self.assertFalse(section["rolled"], name)
                self.assertIn("非轧制型钢", section["aisc_source"])

    def test_the_derived_shapes_are_physically_consistent(self) -> None:
        # 面积、惯性矩、回转半径出自同一组外形尺寸，所以互相自洽。
        # 表里的值各自有取舍位数，比较时留出取整的余量。
        for name in COLUMN_SECTION_NAMES:
            section = w_shape(name)
            area = section["area_mm2"]
            self.assertGreater(area, 0.0)
            self.assertAlmostEqual(
                section["radius_of_gyration_mm"] ** 2,
                section["I_mm4"] / area,
                delta=0.1,
            )
            self.assertAlmostEqual(
                section["radius_of_gyration_weak_mm"] ** 2,
                section["I_weak_mm4"] / area,
                delta=0.1,
            )
            # 强轴截面模量 = 惯性矩 / 半高。
            self.assertAlmostEqual(
                section["W_el_mm3"],
                section["I_mm4"] / (section["depth_mm"] / 2.0),
                delta=section["W_el_mm3"] * 0.01,
            )
            # 弱轴截面模量 = 惯性矩 / 半宽。
            self.assertAlmostEqual(
                section["W_el_weak_mm3"],
                section["I_weak_mm4"] / (section["flange_width_mm"] / 2.0),
                delta=section["W_el_weak_mm3"] * 0.01,
            )

    def test_larger_shapes_are_never_lighter(self) -> None:
        for series in ("W6", "W8"):
            names = [name for name in COLUMN_SECTION_NAMES if name.startswith(series)]
            masses = [w_shape(name)["mass_kg_per_m"] for name in names]
            self.assertEqual(masses, sorted(masses), series)

    def test_the_column_table_has_the_six_column_materials(self) -> None:
        table = column_table()
        self.assertEqual(
            material_names(table),
            ["Q235B", "Q355B", "Q420", "Q460", "A572G R50", "A572G R65"],
        )
        self.assertEqual([item["name"] for item in COLUMN_MATERIALS], material_names(table))
        self.assertEqual(len(table["sections"]), 51)

    def test_the_column_materials_have_the_expected_strengths(self) -> None:
        table = column_table()
        expected = {
            "Q235B": 235.0,
            "Q355B": 355.0,
            "Q420": 420.0,
            "Q460": 460.0,
            "A572G R50": 345.0,
            "A572G R65": 450.0,
        }
        for name, fy in expected.items():
            self.assertEqual(select_material(table, name)["fy_mpa"], fy)

    def test_the_table_file_can_be_written_and_read_back(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "section-column-w.json"
            table = write_column_table(path)
            saved = load_sections(path)
            self.assertEqual(saved["shape"], "wide_flange")
            self.assertEqual(len(saved["sections"]), len(table["sections"]))
            self.assertEqual(saved["sections"][0]["name"], "W6X6")
            self.assertEqual(material_names(saved), material_names(table))

    def test_the_shipped_column_table_is_up_to_date(self) -> None:
        root = Path(__file__).resolve().parents[4]
        path = root / "products" / "qizhuo30" / "sections" / "section-column-w.json"
        saved = load_sections(path)
        fresh = column_table()
        self.assertEqual(material_names(saved), material_names(fresh))
        self.assertEqual(
            [item["name"] for item in saved["sections"]],
            [item["name"] for item in fresh["sections"]],
        )
        self.assertEqual(
            [item["mass_kg_per_m"] for item in saved["sections"]],
            [item["mass_kg_per_m"] for item in fresh["sections"]],
        )


if __name__ == "__main__":
    unittest.main()
