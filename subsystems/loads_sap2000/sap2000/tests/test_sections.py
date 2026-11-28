"""正八角管截面参数、截面表增量追加和截面挑选。"""

from __future__ import annotations

import json
import math
import tempfile
import unittest
from pathlib import Path

from sap2000.check import lightest_section, member_ratio
from sap2000.sections import (
    MATERIALS,
    add_octagon_sections,
    load_sections,
    material_names,
    octagon_tube,
    select_material,
    table_materials,
    thickness_steps,
)


def _solid(inradius: float) -> tuple[float, float]:
    side = 2 * inradius * math.tan(math.pi / 8)
    area = 8 * inradius**2 * math.tan(math.pi / 8)
    return area, area * (12 * inradius**2 + side**2) / 48


class SectionTests(unittest.TestCase):
    def test_area_and_inertia_match_the_regular_octagon_formulas(self) -> None:
        section = octagon_tube(165, 3.0)
        outer_area, outer_inertia = _solid(82.5)
        inner_area, inner_inertia = _solid(79.5)
        self.assertAlmostEqual(section["area_mm2"], outer_area - inner_area, places=2)
        self.assertAlmostEqual(section["I_mm4"], outer_inertia - inner_inertia, places=1)
        self.assertAlmostEqual(section["polar_moment_mm4"], 2 * section["I_mm4"], places=1)
        self.assertAlmostEqual(section["mass_kg_per_m"], section["area_mm2"] * 7850e-6, places=3)
        self.assertLess(section["W_el_corner_mm3"], section["W_el_flat_mm3"])
        self.assertGreater(section["W_pl_flat_mm3"], section["W_el_flat_mm3"])
        self.assertEqual(section["name"], "OCT165x3.0")

    def test_steps_cover_two_to_four_millimetres(self) -> None:
        steps = thickness_steps(2.0, 4.0, 0.1)
        self.assertEqual(len(steps), 21)
        self.assertEqual(steps[0], 2.0)
        self.assertEqual(steps[-1], 4.0)

    def test_table_only_adds_missing_thicknesses(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secton-octagon-165.json"
            self.assertEqual(add_octagon_sections(path, 165, [2.0, 2.5]), ["OCT165x2.0", "OCT165x2.5"])
            table = json.loads(path.read_text(encoding="utf-8"))
            table["sections"][0]["note"] = "保留"
            path.write_text(json.dumps(table, ensure_ascii=False), encoding="utf-8")
            self.assertEqual(add_octagon_sections(path, 165, [2.0, 2.2, 2.5]), ["OCT165x2.2"])
            table = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual([item["t_mm"] for item in table["sections"]], [2.0, 2.2, 2.5])
            self.assertEqual(table["sections"][0]["note"], "保留")
            with self.assertRaises(ValueError):
                add_octagon_sections(path, 140, [2.0])

    def test_lightest_section_keeps_the_ratio_under_the_limit(self) -> None:
        sections = [octagon_tube(165, t) for t in thickness_steps(2.0, 4.0, 0.1)]
        rows = [{"case": "LRFD4_W_0_F", "P": 5, "V2": 0, "V3": 4, "T": 0, "M2": 0, "M3": -20}]
        picked = lightest_section(rows, sections, 355)
        self.assertIsNotNone(picked)
        ratio, governing = member_ratio(rows, picked, 355)
        self.assertLessEqual(ratio, 0.95)
        self.assertEqual(governing, "LRFD4_W_0_F")
        lighter = [item for item in sections if item["mass_kg_per_m"] < picked["mass_kg_per_m"]]
        self.assertTrue(all(member_ratio(rows, item, 355)[0] > 0.95 for item in lighter))
        too_big = [{"case": "X", "P": 0, "V2": 0, "V3": 0, "T": 0, "M2": 0, "M3": -100}]
        self.assertIsNone(lightest_section(too_big, sections, 355))

    def test_the_table_carries_two_materials_sharing_one_geometry(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secton-octagon-165.json"
            add_octagon_sections(path, 165, [2.0, 2.1])
            table = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(
                material_names(table),
                ["Q355B", "Q235B", "S350", "S420", "S450", "S550"],
            )
            # 几何参数只有一份，材质不复制截面行。
            self.assertEqual(len(table["sections"]), 2)
            self.assertEqual(table["sections"][0]["area_mm2"], octagon_tube(165, 2.0)["area_mm2"])

    def test_a_material_is_picked_by_name(self) -> None:
        table = {
            "materials": [
                {"name": "Q355B", "fy_mpa": 355.0},
                {"name": "Q235B", "fy_mpa": 235.0},
            ]
        }
        self.assertEqual(select_material(table)["name"], "Q355B")
        self.assertEqual(select_material(table, "Q235B")["fy_mpa"], 235.0)
        self.assertEqual(select_material(table, "  ")["name"], "Q355B")
        with self.assertRaises(ValueError):
            select_material(table, "Q345B")

    def test_the_old_single_material_table_still_works(self) -> None:
        table = {"material": {"name": "Q355B", "fy_mpa": 355.0}}
        self.assertEqual(len(table_materials(table)), 1)
        self.assertEqual(select_material(table)["name"], "Q355B")

    def test_every_shipped_material_is_in_the_table(self) -> None:
        root = Path(__file__).resolve().parents[4]
        table = load_sections(root / "products" / "qizhuo30" / "sections" / "secton-octagon-165.json")
        self.assertEqual(material_names(table), [item["name"] for item in MATERIALS])
        for item in table_materials(table):
            self.assertGreater(float(item["fy_mpa"]), 0)
            self.assertGreater(float(item["E_mpa"]), 0)
            self.assertTrue(str(item["fy_note"]).strip())

    def test_the_new_materials_have_the_expected_strengths(self) -> None:
        expected = {
            "Q355B": 355.0,
            "Q235B": 235.0,
            "S350": 350.0,
            "S420": 420.0,
            "S450": 450.0,
            "S550": 550.0,
        }
        for name, fy in expected.items():
            self.assertEqual(select_material({"materials": [{"name": name, "fy_mpa": fy}]}, name)["fy_mpa"], fy)

    def test_adding_a_material_writes_the_file_even_without_new_thicknesses(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "secton-octagon-165.json"
            add_octagon_sections(path, 165, [2.0], [{"name": "Q355B", "fy_mpa": 355.0}])
            table = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(material_names(table), ["Q355B"])
            # 厚度没有新增，但材质变了，文件要写回去。
            self.assertEqual(add_octagon_sections(path, 165, [2.0], list(MATERIALS)), [])
            table = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(table["materials"]), len(MATERIALS))


class Octagon141Tests(unittest.TestCase):
    """对边 141 mm 的正八角管截面表。"""

    def setUp(self) -> None:
        root = Path(__file__).resolve().parents[4]
        self.root = root
        self.path = root / "products" / "qizhuo30" / "sections" / "section-octagon-141.json"
        self.table = load_sections(self.path)
        self.reference = load_sections(root / "products" / "qizhuo30" / "sections" / "secton-octagon-165.json")

    def test_the_across_flats_is_141(self) -> None:
        self.assertEqual(float(self.table["across_flats_mm"]), 141.0)
        for row in self.table["sections"]:
            self.assertTrue(row["name"].startswith("OCT141x"))

    def test_the_structure_matches_the_165_table(self) -> None:
        self.assertEqual(list(self.table), list(self.reference))
        self.assertEqual(self.table["kind"], self.reference["kind"])
        self.assertEqual(self.table["family"], self.reference["family"])
        self.assertEqual(self.table["shape"], self.reference["shape"])
        self.assertEqual(self.table["units"], self.reference["units"])
        self.assertEqual(self.table["notes"], self.reference["notes"])

    def test_the_materials_are_identical_to_the_165_table(self) -> None:
        self.assertEqual(self.table["materials"], self.reference["materials"])
        self.assertEqual(material_names(self.table), [item["name"] for item in MATERIALS])

    def test_the_thicknesses_are_identical_to_the_165_table(self) -> None:
        self.assertEqual(
            [row["t_mm"] for row in self.table["sections"]],
            [row["t_mm"] for row in self.reference["sections"]],
        )

    def test_every_row_is_recomputed_for_141(self) -> None:
        for row in self.table["sections"]:
            self.assertEqual(row, octagon_tube(141.0, float(row["t_mm"])))

    def test_the_smaller_section_is_lighter(self) -> None:
        for row_141, row_165 in zip(self.table["sections"], self.reference["sections"]):
            # 对边变小，面积和质量都变小。
            self.assertLess(row_141["area_mm2"], row_165["area_mm2"])
            self.assertLess(row_141["mass_kg_per_m"], row_165["mass_kg_per_m"])
            # 惯性矩大致按对边的三次方缩（薄壁管壁厚不变时）。
            ratio = row_141["I_mm4"] / row_165["I_mm4"]
            self.assertAlmostEqual(ratio, (141.0 / 165.0) ** 3, delta=0.05)

    def test_the_shipped_table_is_idempotent_under_the_cli(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "section-octagon-141.json"
            # 先照原样写出一份，再跑追加命令。
            path.write_text(json.dumps(self.table, ensure_ascii=False, indent=2) + "\n", encoding="utf-8")
            self.assertEqual(add_octagon_sections(path, 141, thickness_steps(2.0, 4.0, 0.1)), [])
            # 追加命令不会改动已有的行。
            self.assertEqual(json.loads(path.read_text(encoding="utf-8")), self.table)

    def test_a_141_table_can_be_appended_to(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "section-octagon-141.json"
            add_octagon_sections(path, 141, [2.0])
            table = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(len(table["sections"]), 1)
            self.assertEqual(table["sections"][0]["name"], "OCT141x2.0")
            self.assertEqual(table["sections"][0]["area_mm2"], octagon_tube(141, 2.0)["area_mm2"])


if __name__ == "__main__":
    unittest.main()
