"""线模分段、线荷载和最大内力不依赖 SAP2000 进程。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from sap2000.model import (
    beam_line_loads,
    extreme_forces,
    members_from_line_model,
    report,
)
from sap2000.runner import (
    COLUMN_TABLE,
    DEFAULT_ACROSS_FLATS,
    SECTION_TABLES,
    across_flats_key,
    run_design,
)
from sap2000.sections import load_sections


def _line_model() -> dict:
    return {
        "units": "mm",
        "issues": [],
        "beam": {"start": [0, 0, 1000], "end": [0, 10000, 1000]},
        "columns": [
            {
                "index": 1,
                "kind": "plain",
                "y_mm": 5000,
                "bottom": [0, 5000, 0],
                "top": [0, 5000, 1000],
            }
        ],
    }


class ModelTests(unittest.TestCase):
    def test_beam_is_split_at_each_column(self) -> None:
        members = members_from_line_model(_line_model())
        self.assertEqual([item["id"] for item in members], ["B1", "B2", "C1"])
        self.assertEqual(members[0]["role"], "beam")
        self.assertAlmostEqual(members[0]["length"], 5)
        self.assertAlmostEqual(members[2]["length"], 1)
        self.assertEqual(members[2]["base"], (0, 5, 0))

    def test_only_beam_line_loads_are_sent(self) -> None:
        loads = {
            "cases": [
                {"id": "W_QP_0", "target": "module", "value": 0.6, "unit": "kN/m2"},
                {"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"},
                {"id": "W_0_F_LINE", "target": "beam", "value": -1.5, "unit": "kN/m"},
            ]
        }
        cases = beam_line_loads(loads)
        self.assertEqual([item["id"] for item in cases], ["D_LINE", "W_0_F_LINE"])
        self.assertEqual(cases[0]["pattern"], 1)
        self.assertEqual(cases[1]["pattern"], 6)

    def test_extreme_keeps_the_signed_value_with_the_largest_magnitude(self) -> None:
        forces = extreme_forces(
            [
                {"P": 1, "V2": 0, "V3": 2, "T": 0, "M2": 0.2, "M3": -3},
                {"P": -4, "V2": 0, "V3": -1, "T": 0, "M2": -0.1, "M3": 2},
            ]
        )
        self.assertEqual(forces["N"], -4)
        self.assertEqual(forces["Vz"], 2)
        self.assertEqual(forces["Mz"], -3)

    def test_runner_selects_sections_and_checks_them_again_without_opening_sap(self) -> None:
        class FakeSession:
            def __init__(self) -> None:
                self.solved: list[dict[str, str]] = []

            def build(self, members, cases, combinations, table, model_path, material=None):
                self.members = [item["id"] for item in members]
                self.first = {item["id"]: item["section"] for item in members}
                self.cases = [item["id"] for item in cases]
                self.self_weight = {item["id"]: item["self_weight"] for item in cases}
                self.combinations = [item["id"] for item in combinations]
                self.materials = material
                self.material = material["beam"]["name"] if material else None
                self.column_material = material["column"]["name"] if material else None
                self.offered_close = False

            def offer_close(self):
                self.offered_close = True

            def solve(self, assignment):
                self.solved.append(dict(assignment))
                return {
                    member: [
                        {"case": "D_LINE", "P": 0, "V2": 0, "V3": 1.25, "T": 0, "M2": 0, "M3": -2.0},
                        {"case": "LRFD1", "P": 3, "V2": 0, "V3": 4.0, "T": 0, "M2": 0, "M3": -20.0},
                    ]
                    for member in assignment
                }

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
            session = FakeSession()
            result, design = run_design(
                {"revision": "r0"},
                {
                    "cases": [
                        {"id": "D", "target": "module", "value": 0.1, "unit": "kN/m2"},
                        {"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"},
                    ],
                    "combinations": [],
                },
                root / "sap",
                session,
            )
        self.assertEqual(session.members, ["B1", "B2", "C1"])
        # 第一轮每根杆件都用各自表里最轻的截面：主梁 OCT165x2.0，立柱 W6X6。
        self.assertEqual(session.first["B1"], "OCT165x2.0")
        self.assertEqual(session.first["C1"], "W6X6")
        self.assertEqual(session.material, "Q355B")
        self.assertEqual(session.column_material, "Q235B")
        self.assertEqual(session.cases, ["D_LINE"])
        self.assertEqual(session.self_weight, {"D_LINE": 1.0})
        self.assertEqual(session.combinations, ["LRFD1"])
        self.assertEqual(len(session.solved), 2)
        picked = session.solved[1]["B1"]
        self.assertNotEqual(picked, "OCT165x2.0")
        self.assertEqual(result["check_status"], "passed")
        self.assertEqual(result["members"][0]["section"], picked)
        self.assertLessEqual(result["members"][0]["ratio"], 0.95)
        self.assertEqual(result["members"][0]["forces"]["Mz"], -20.0)
        self.assertEqual(result["reactions"], [])
        self.assertEqual(design["members"][0]["governing"], "LRFD1")
        self.assertEqual(design["combinations"], [{"id": "LRFD1", "formula": "1.4D"}])
        self.assertEqual(len(design["rounds"]), 2)
        self.assertFalse(session.offered_close)
        text = report(result, "SAP2000.exe", design)
        self.assertIn("设计合格", text)
        self.assertIn("### 主梁", text)
        self.assertIn("| 编号 | L (m) | 截面 | 应力比 | 控制工况 |", text)
        self.assertIn("| B1 |", text)
        self.assertIn("| C1 |", text)
        self.assertNotIn("B1  L=", text)

    def test_weaker_material_needs_a_thicker_section(self) -> None:
        class FakeSession:
            def __init__(self) -> None:
                self.solved: list[dict[str, str]] = []

            def build(self, members, cases, combinations, table, model_path, material=None):
                self.material = material["beam"]["name"] if material else None
                self.column_material = material["column"]["name"] if material else None

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                self.solved.append(dict(assignment))
                return {
                    member: [
                        {"case": "D_LINE", "P": 0, "V2": 0, "V3": 1.25, "T": 0, "M2": 0, "M3": -2.0},
                        {"case": "LRFD1", "P": 3, "V2": 0, "V3": 4.0, "T": 0, "M2": 0, "M3": -20.0},
                    ]
                    for member in assignment
                }

        def thickness(name: str) -> float:
            return float(name.split("x")[1])

        picked: dict[str, str] = {}
        for material_name in ("Q235B", "Q355B", "S450", "S550"):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
                session = FakeSession()
                _result, design = run_design(
                    {"revision": "r0"},
                    {
                        "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                        "combinations": [],
                    },
                    root / "sap",
                    session,
                    material_name=material_name,
                )
            self.assertEqual(session.material, material_name)
            self.assertEqual(design["material"], material_name)
            picked[material_name] = design["members"][0]["section"]

        # fy 越低，同样的内力要越厚的壁厚才压得住应力比。
        self.assertGreater(thickness(picked["Q235B"]), thickness(picked["Q355B"]))
        self.assertGreater(thickness(picked["Q355B"]), thickness(picked["S450"]))
        self.assertGreater(thickness(picked["S450"]), thickness(picked["S550"]))

    def test_the_column_table_and_its_material_are_used_separately(self) -> None:
        class FakeSession:
            def __init__(self) -> None:
                self.solved: list[dict[str, str]] = []

            def build(self, members, cases, combinations, table, model_path, material=None):
                self.tables = table
                self.material = material

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                self.solved.append(dict(assignment))
                return {
                    member: [
                        {"case": "D_LINE", "P": 0, "V2": 0, "V3": 0.5, "T": 0, "M2": 0, "M3": -1.2},
                        {"case": "LRFD1", "P": 12, "V2": 0, "V3": 1.5, "T": 0, "M2": 0, "M3": -6.5},
                    ]
                    for member in assignment
                }

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
            session = FakeSession()
            _result, design = run_design(
                {"revision": "r0"},
                {
                    "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                    "combinations": [],
                },
                root / "sap",
                session,
                material_name="S450",
                column_material_name="Q460",
            )
        # 两张表、两种材质各归各位。
        self.assertEqual(session.tables["beam"]["family"], "正八角管")
        self.assertEqual(session.tables["column"]["family"], "W 形宽翼缘工字钢")
        self.assertEqual(session.material["beam"]["name"], "S450")
        self.assertEqual(session.material["column"]["name"], "Q460")
        self.assertEqual(design["column_material"], "Q460")
        self.assertEqual(design["column_fy_mpa"], 460.0)
        self.assertEqual(design["column_table"], "section-column-w.json")
        self.assertEqual(
            design["column_materials_available"],
            ["Q235B", "Q355B", "Q420", "Q460", "A572G R50", "A572G R65"],
        )
        # 主梁和立柱选的截面来自各自的表。
        rows = {item["role"]: item for item in design["members"]}
        self.assertTrue(rows["beam"]["section"].startswith("OCT165"))
        self.assertTrue(rows["column"]["section"].startswith("W"))

    def test_a_stronger_column_material_picks_a_lighter_section(self) -> None:
        class FakeSession:
            def build(self, members, cases, combinations, table, model_path, material=None):
                return None

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                return {
                    member: [
                        {"case": "LRFD1", "P": 12, "V2": 0, "V3": 1.5, "T": 0, "M2": 0, "M3": -6.5},
                    ]
                    for member in assignment
                }

        picked: dict[str, str] = {}
        for grade in ("Q235B", "A572G R50", "Q355B", "Q420", "A572G R65", "Q460"):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
                _result, design = run_design(
                    {"revision": "r0"},
                    {
                        "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                        "combinations": [],
                    },
                    root / "sap",
                    FakeSession(),
                    column_material_name=grade,
                )
            column = next(item for item in design["members"] if item["role"] == "column")
            picked[grade] = column["section"]

        def mass(name: str) -> float:
            table = load_sections(COLUMN_TABLE)
            return float(next(i for i in table["sections"] if i["name"] == name)["mass_kg_per_m"])

        # fy 越高，同一组内力下立柱可以选越轻的截面。
        # A572G R50 是 345 MPa，A572G R65 是 450 MPa，Q420 是 420 MPa，Q460 是 460 MPa。
        self.assertGreater(mass(picked["Q235B"]), mass(picked["A572G R50"]))
        self.assertGreater(mass(picked["A572G R50"]), mass(picked["Q355B"]))
        self.assertGreater(mass(picked["Q355B"]), mass(picked["Q420"]))
        self.assertGreater(mass(picked["Q420"]), mass(picked["A572G R65"]))
        # A572G R65 和 Q460 的 fy 接近，都落到同一个最轻截面。
        self.assertEqual(mass(picked["A572G R65"]), mass(picked["Q460"]))

    def test_the_141_beam_table_can_be_used_instead_of_the_165_one(self) -> None:
        class FakeSession:
            def __init__(self) -> None:
                self.first: dict[str, str] = {}

            def build(self, members, cases, combinations, table, model_path, material=None):
                self.tables = table
                self.first = {item["id"]: item["section"] for item in members}
                return None

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                return {
                    member: [
                        {"case": "LRFD1", "P": 3, "V2": 0, "V3": 4.0, "T": 0, "M2": 0, "M3": -20.0},
                    ]
                    for member in assignment
                }

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
            session = FakeSession()
            _result, design = run_design(
                {"revision": "r0"},
                {
                    "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                    "combinations": [],
                },
                root / "sap",
                session,
                table_path=SECTION_TABLES["141"],
            )
        # 主梁用的是 141 表，立柱仍用 W 形表。
        self.assertEqual(design["table"], "section-octagon-141.json")
        self.assertEqual(design["column_table"], "section-column-w.json")
        beam = next(item for item in design["members"] if item["role"] == "beam")
        self.assertTrue(beam["section"].startswith("OCT141x"))
        # 立柱截面来自 W 形表，不受主梁表影响。
        column = next(item for item in design["members"] if item["role"] == "column")
        self.assertTrue(column["section"].startswith("W"))

    def test_the_across_flats_picks_the_table(self) -> None:
        class FakeSession:
            def build(self, members, cases, combinations, table, model_path, material=None):
                self.tables = table
                return None

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                return {
                    member: [
                        {"case": "LRFD1", "P": 3, "V2": 0, "V3": 4.0, "T": 0, "M2": 0, "M3": -20.0},
                    ]
                    for member in assignment
                }

        picked: dict[str, str] = {}
        for key in ("141", "165"):
            with tempfile.TemporaryDirectory() as folder:
                root = Path(folder)
                (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
                _result, design = run_design(
                    {"revision": "r0"},
                    {
                        "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                        "combinations": [],
                    },
                    root / "sap",
                    FakeSession(),
                    across_flats=key,
                )
            picked[key] = design["table"]
            self.assertEqual(design["across_flats"], key)
            beam = next(item for item in design["members"] if item["role"] == "beam")
            self.assertTrue(beam["section"].startswith(f"OCT{key}x"))
        self.assertEqual(picked["141"], "section-octagon-141.json")
        self.assertEqual(picked["165"], "secton-octagon-165.json")

    def test_the_across_flats_accepts_a_number(self) -> None:
        self.assertEqual(across_flats_key(141), "141")
        self.assertEqual(across_flats_key("165"), "165")
        self.assertEqual(across_flats_key(165.0), "165")
        # 认不出来的就用缺省值。
        self.assertEqual(across_flats_key(None), DEFAULT_ACROSS_FLATS)
        self.assertEqual(across_flats_key(200), DEFAULT_ACROSS_FLATS)

    def test_each_beam_segment_gets_its_own_thickness(self) -> None:
        """主梁各段的壁厚各自独立挑选，截面高是同一个。"""

        class FakeSession:
            def build(self, members, cases, combinations, table, model_path, material=None):
                return None

            def offer_close(self) -> None:
                return None

            def solve(self, assignment):
                # 端部段弯矩小，中间段弯矩大。
                out = {}
                for member in assignment:
                    big = member.startswith("B") and member not in ("B1", "B3")
                    moment = -60.0 if big else -8.0
                    out[member] = [
                        {"case": "LRFD1", "P": 0, "V2": 0, "V3": 1.0, "T": 0, "M2": 0, "M3": moment},
                    ]
                return out

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            (root / "line_model.json").write_text(json.dumps(_line_model()), encoding="utf-8")
            _result, design = run_design(
                {"revision": "r0"},
                {
                    "cases": [{"id": "D_LINE", "target": "beam", "value": 0.2, "unit": "kN/m"}],
                    "combinations": [],
                },
                root / "sap",
                FakeSession(),
                across_flats="141",
            )
        beams = [item for item in design["members"] if item["role"] == "beam"]
        thicknesses = {item["id"]: item["section"] for item in beams}
        # 端部段选薄壁，中间段选厚壁。
        self.assertNotEqual(thicknesses["B1"], thicknesses["B2"])
        # 截面高是同一个。
        for name in thicknesses.values():
            self.assertTrue(name.startswith("OCT141x"))


class FullViewPaneTests(unittest.TestCase):
    def test_inner_panes_are_used_instead_of_the_outer_frame(self) -> None:
        from sap2000.api import _full_view_panes

        panes = _full_view_panes(
            [
                (1, 1400, 800, 0, 0, (2, 3, 4)),
                (2, 48, 700, 0, 40, ()),
                (3, 640, 700, 48, 40, ()),
                (4, 640, 700, 688, 40, ()),
                (5, 1400, 24, 0, 760, ()),
            ]
        )
        self.assertEqual(panes, [3, 4])

    def test_a_single_graphics_window_is_kept(self) -> None:
        from sap2000.api import _full_view_panes

        self.assertEqual(_full_view_panes([(7, 900, 600, 10, 20, ())]), [7])


class ClosePromptTests(unittest.TestCase):
    def test_yes_closes_sap_without_saving_again(self) -> None:
        from unittest.mock import Mock, patch

        from sap2000.api import SapSession

        session = SapSession(Path("SAP2000.exe"))
        application = Mock()
        application.ApplicationExit.return_value = 0
        session._application = application
        session.model = object()
        with patch("sap2000.api._ask_close_sap", return_value=True):
            session.offer_close()
        application.ApplicationExit.assert_called_once_with(False)
        self.assertIsNone(session.model)
        self.assertIsNone(session._application)

    def test_no_leaves_sap_open(self) -> None:
        from unittest.mock import Mock, patch

        from sap2000.api import SapSession

        session = SapSession(Path("SAP2000.exe"))
        application = Mock()
        session._application = application
        session.model = object()
        with patch("sap2000.api._ask_close_sap", return_value=False):
            session.offer_close()
        application.ApplicationExit.assert_not_called()
        self.assertIsNotNone(session.model)

    def test_a_failed_exit_does_not_drop_the_result(self) -> None:
        from unittest.mock import Mock, patch

        from sap2000.api import SapSession

        session = SapSession(Path("SAP2000.exe"))
        application = Mock()
        application.ApplicationExit.return_value = 1
        session._application = application
        session.model = object()
        with patch("sap2000.api._ask_close_sap", return_value=True):
            session.offer_close()
        self.assertIsNotNone(session.model)
