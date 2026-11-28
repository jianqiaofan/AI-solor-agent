"""设计流程图的九个节点，状态从产物推出来。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from agent import flow


class FlowShapeTests(unittest.TestCase):
    def test_there_are_nine_nodes(self) -> None:
        self.assertEqual(len(flow.NODES), 9)

    def test_the_first_six_are_circles_and_the_last_three_are_rectangles(self) -> None:
        shapes = [spec["shape"] for spec in flow.NODES]
        self.assertEqual(shapes[:6], [flow.CIRCLE] * 6)
        self.assertEqual(shapes[6:], [flow.RECT] * 3)

    def test_the_labels_are_in_order(self) -> None:
        labels = [spec["label"] for spec in flow.NODES]
        self.assertEqual(
            labels,
            [
                "上传提资",
                "提取设计参数",
                "计算荷载",
                "立柱布局设计",
                "力学分析",
                "截面材质分析",
                "BOM清单",
                "生成图纸",
                "生成计算书",
            ],
        )

    def test_the_first_six_are_chained_and_the_last_three_fork(self) -> None:
        edges = flow._edges()
        chain = [edge for edge in edges if edge[1] not in flow.PARALLEL]
        self.assertEqual(
            chain,
            [
                ["upload", "extract"],
                ["extract", "loads"],
                ["loads", "layout"],
                ["layout", "analysis"],
                ["analysis", "section"],
            ],
        )
        forks = [edge for edge in edges if edge[1] in flow.PARALLEL]
        self.assertEqual(
            forks,
            [["section", "bom"], ["section", "drawing"], ["section", "report"]],
        )


class FlowLayoutTests(unittest.TestCase):
    def test_the_chain_holds_the_first_six(self) -> None:
        self.assertEqual(
            list(flow.CHAIN),
            ["upload", "extract", "loads", "layout", "analysis", "section"],
        )

    def test_the_parallel_holds_the_last_three(self) -> None:
        self.assertEqual(list(flow.PARALLEL), ["bom", "drawing", "report"])

    def test_the_state_says_which_nodes_are_on_the_steps(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = flow.flow_state(root / "成果", root / "资料")
            self.assertEqual(state["chain"], list(flow.CHAIN))
            self.assertEqual(state["parallel"], list(flow.PARALLEL))

    def test_the_buttons_stay_locked_until_the_last_step_is_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = flow.flow_state(root / "成果", root / "资料")
            # 还没做完第 6 步，按钮不放行。
            self.assertFalse(state["unlocked"])

    def test_the_buttons_unlock_when_the_last_step_is_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_section(results)
            state = flow.flow_state(results, root / "资料")
            self.assertTrue(state["unlocked"])


class FlowStateTests(unittest.TestCase):
    def test_an_empty_project_starts_at_the_first_node(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            state = flow.flow_state(root / "成果", root / "资料")
            self.assertEqual(state["current"], "upload")
            self.assertEqual(state["hint"], "下一步：上传提资")
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(set(states.values()), {flow.TODO})

    def test_materials_make_the_first_node_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            materials = root / "资料"
            materials.mkdir(parents=True)
            (materials / "提资.pdf").write_bytes(b"pdf")
            state = flow.flow_state(root / "成果", materials)
            self.assertEqual(state["current"], "extract")
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(states["upload"], flow.DONE)

    def test_an_empty_materials_folder_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            materials = root / "资料"
            materials.mkdir(parents=True)
            state = flow.flow_state(root / "成果", materials)
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(states["upload"], flow.TODO)

    def test_the_case_makes_the_extraction_node_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            state = flow.flow_state(results, root / "资料")
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(states["extract"], flow.DONE)
            self.assertEqual(state["current"], "loads")

    def test_the_loads_make_the_loads_node_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            state = flow.flow_state(results, root / "资料")
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(states["loads"], flow.DONE)
            self.assertEqual(state["current"], "layout")

    def test_an_empty_loads_file_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            (results / "loads.json").write_text("{}", encoding="utf-8")
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["loads"], flow.TODO)

    def test_a_line_model_with_issues_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results, issues=["有一段放不下"])
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["layout"], flow.TODO)

    def test_the_analysis_needs_members(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            (results / "analysis_result.json").write_text(
                json.dumps({"members": []}), encoding="utf-8"
            )
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["analysis"], flow.TODO)

    def test_everything_done_leaves_no_next_step(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            materials = root / "资料"
            results.mkdir(parents=True)
            materials.mkdir(parents=True)
            (materials / "提资.pdf").write_bytes(b"pdf")
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results)
            (results / "bom.json").write_text("{}", encoding="utf-8")
            (results / "CAD").mkdir(parents=True)
            (results / "CAD" / "line_model.dwg").write_bytes(b"dwg")
            (results / "计算书.docx").write_bytes(b"doc")
            state = flow.flow_state(results, materials)
            self.assertIsNone(state["current"])
            self.assertEqual(state["hint"], "全部完成。")
            states = {node["id"]: node["state"] for node in state["nodes"]}
            self.assertEqual(set(states.values()), {flow.DONE})


class FlowInvalidationTests(unittest.TestCase):
    """上游改了，下游要跟着退回未完成。"""

    def test_a_changed_line_model_invalidates_the_analysis(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results, arrangement="11/11")
            _write_loads(results)
            _write_line_model(results, arrangement="11/11")
            _write_analysis(results)
            before = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(before["analysis"], flow.DONE)

            # 线模改了，布置列数对不上。
            _write_line_model(results, arrangement="12/12")
            after = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(after["layout"], flow.TODO)
            self.assertEqual(after["analysis"], flow.TODO)
            self.assertEqual(after["section"], flow.TODO)

    def test_a_mistake_that_changes_nothing_keeps_the_states(self) -> None:
        """点错了但没改数据，后面的状态不变。"""
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results)
            first = flow.flow_state(results, root / "资料")
            second = flow.flow_state(results, root / "资料")
            self.assertEqual(first, second)
            states = {node["id"]: node["state"] for node in second["nodes"]}
            self.assertEqual(states["analysis"], flow.DONE)
            self.assertEqual(states["section"], flow.DONE)

    def test_newer_loads_invalidate_the_analysis(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results)
            # 荷载比计算结果新。
            import os
            import time

            loads = results / "loads.json"
            os.utime(loads, (time.time() + 10, time.time() + 10))
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["analysis"], flow.TODO)
            self.assertEqual(states["section"], flow.TODO)

    def test_changed_materials_invalidate_only_the_section(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results, material="Q355B")
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results, material="Q355B")
            before = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(before["section"], flow.DONE)

            # 用户改了主梁材质，内力不算数，选型要重做，但内力本身还在。
            _write_case(results, material="S550")
            after = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(after["analysis"], flow.DONE)
            self.assertEqual(after["section"], flow.TODO)

    def test_changed_across_flats_invalidates_the_section(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results, across_flats="165")
            (results / "section_selection.json").write_text(
                json.dumps({"across_flats": "165"}), encoding="utf-8"
            )
            before = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(before["section"], flow.DONE)

            # 选了另一种主梁截面高，选型要重做。
            (results / "section_selection.json").write_text(
                json.dumps({"across_flats": "141"}), encoding="utf-8"
            )
            after = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(after["section"], flow.TODO)

    def test_an_older_drawing_is_not_done(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            import os
            import time

            root = Path(folder)
            results = root / "成果"
            results.mkdir(parents=True)
            _write_case(results)
            _write_loads(results)
            _write_line_model(results)
            _write_analysis(results)
            _write_section(results)
            (results / "CAD").mkdir(parents=True)
            drawing = results / "CAD" / "line_model.dwg"
            drawing.write_bytes(b"dwg")
            model = results / "line_model.json"
            os.utime(drawing, (time.time() - 100, time.time() - 100))
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["drawing"], flow.TODO)

            # 线模比图纸新，图就是按老线模画的。
            os.utime(model, (time.time(), time.time()))
            states = {node["id"]: node["state"] for node in flow.flow_state(results, root / "资料")["nodes"]}
            self.assertEqual(states["drawing"], flow.TODO)


class FlowEndpointTests(unittest.TestCase):
    def test_the_endpoint_reports_the_flow(self) -> None:
        from fastapi.testclient import TestClient
        from unittest import mock

        from agent.server import app
        from agent.store import Store

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = Store(root / "assistant.db", root / "projects")
            project = store.create_project("甲项目")
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                data = client.get(f"/api/projects/{project['id']}/flow").json()
                self.assertEqual(len(data["nodes"]), 9)
                self.assertEqual(data["current"], "upload")
                self.assertTrue(data["edges"])

    def test_an_unknown_project_is_reported(self) -> None:
        from fastapi.testclient import TestClient
        from unittest import mock

        from agent.server import app
        from agent.store import Store

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = Store(root / "assistant.db", root / "projects")
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                response = client.get("/api/projects/nosuch/flow")
                self.assertEqual(response.status_code, 404)


# ------------------------------------------------------------------ 写文件


def _write_case(
    root: Path,
    arrangement: str = "11/11",
    material: str = "Q355B",
) -> None:
    """写一份设计案例。"""
    case = {
        "revision": "r1",
        "status": "confirmed",
        "site": {"design_code": "USA(ASCE7-16)"},
        "code_pack": "USA(ASCE7-16)",
        "geometry": {
            "module_length_mm": 2278.0,
            "module_width_mm": 1134.0,
            "ground_clearance_mm": 1200.0,
            "module_weight_kg": 31.0,
            "arrangement_columns": arrangement,
        },
        "materials": {
            "steel_grade": material,
            "column_steel_grade": "Q235B",
        },
    }
    (root / "design_case.json").write_text(
        json.dumps(case, ensure_ascii=False), encoding="utf-8"
    )


def _write_loads(root: Path) -> None:
    (root / "loads.json").write_text(
        json.dumps({"cases": [{"id": "W_30", "name": "风", "value": 1.0}]}),
        encoding="utf-8",
    )


def _write_line_model(root: Path, arrangement: str = "11/11", issues: list[str] | None = None) -> None:
    """按布置规则写一份线模。参数和设计案例对得上。"""
    from agent.beam_layout import layout_view

    geometry = {
        "module_length_mm": 2278.0,
        "module_width_mm": 1134.0,
        "ground_clearance_mm": 1200.0,
        "arrangement_columns": arrangement,
    }
    view = layout_view(geometry)
    columns = [
        {
            "index": item["index"],
            "kind": item["kind"],
            "y_mm": item["y_mm"],
            "bottom": [0, item["y_mm"], 0],
            "top": [0, item["y_mm"], view["h_mm"]],
        }
        for item in view["columns"]
    ]
    model = {
        "kind": "line_model",
        "units": "mm",
        "tilt_angle_deg": 60,
        "arrangement_columns": arrangement,
        "h_mm": view["h_mm"],
        "length_mm": view["length_mm"],
        "beam": {"start": [0, 0, view["h_mm"]], "end": [0, view["length_mm"], view["h_mm"]]},
        "columns": columns,
        "issues": list(issues or []),
    }
    (root / "line_model.json").write_text(
        json.dumps(model, ensure_ascii=False), encoding="utf-8"
    )


def _write_analysis(root: Path) -> None:
    (root / "analysis_result.json").write_text(
        json.dumps(
            {
                "schema_version": "1.0.0",
                "members": [
                    {"id": "B1", "section": "OCT165x3.2", "length": 13.0, "forces": {}, "ratio": 0.5}
                ],
            }
        ),
        encoding="utf-8",
    )


def _write_section(
    root: Path,
    material: str = "Q355B",
    across_flats: str = "165",
) -> None:
    (root / "section_design.json").write_text(
        json.dumps(
            {
                "material": material,
                "column_material": "Q235B",
                "across_flats": across_flats,
                "members": [{"id": "B1", "role": "beam", "section": "OCT165x3.2", "ratio": 0.5}],
                "total_mass_kg": 1234.0,
            }
        ),
        encoding="utf-8",
    )


if __name__ == "__main__":
    unittest.main()
