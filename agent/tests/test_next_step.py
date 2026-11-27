"""每做完一步，下面挂一个「下一步」的按钮。"""

from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent import next_step


class NextActionTests(unittest.TestCase):
    def test_starts_with_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            self.assertEqual(next_step.next_action(Path(folder)), next_step.EXTRACT)

    def test_after_the_case_it_asks_for_loads(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, next_step.ASCE)
            self.assertEqual(next_step.next_action(root), next_step.LOADS)

    def test_an_unknown_code_asks_the_user_to_choose(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, "USA(ASCE7-05)")
            self.assertEqual(next_step.next_action(root), next_step.CHOOSE_CODE)

    def test_a_missing_code_asks_the_user_to_choose(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, None)
            self.assertEqual(next_step.next_action(root), next_step.CHOOSE_CODE)

    def test_choosing_a_code_gives_the_two_buttons(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, "USA(ASCE7-05)")
            choices = next_step.options(next_step.next_action(root))
            self.assertEqual(len(choices), 2)
            labels = [item["next_label"] for item in choices]
            self.assertIn("按USA(ASCE7-16) 计算", labels)
            self.assertIn("按Europe(Eurocode 1991-4)计算", labels)
            self.assertEqual(
                [item["next_action"] for item in choices],
                [next_step.LOADS_ASCE, next_step.LOADS_EURO],
            )

    def test_after_the_loads_it_asks_for_the_line_model(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, next_step.ASCE)
            (root / "loads.json").write_text(
                json.dumps({"cases": [{"id": "w", "name": "风"}]}),
                encoding="utf-8",
            )
            self.assertEqual(next_step.next_action(root), next_step.LINE)

    def test_after_the_line_model_it_asks_for_sap(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, next_step.ASCE)
            (root / "loads.json").write_text(
                json.dumps({"cases": [{"id": "w", "name": "风"}]}),
                encoding="utf-8",
            )
            (root / "line_model.json").write_text("{}", encoding="utf-8")
            self.assertEqual(next_step.next_action(root), next_step.SAP)

    def test_an_empty_loads_file_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, next_step.ASCE)
            (root / "loads.json").write_text("{}", encoding="utf-8")
            self.assertEqual(next_step.next_action(root), next_step.LOADS)

    def test_a_broken_loads_file_does_not_count(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            _write_case(root, next_step.ASCE)
            (root / "loads.json").write_text("not json", encoding="utf-8")
            self.assertEqual(next_step.next_action(root), next_step.LOADS)

    def test_every_action_has_a_label_and_a_text(self) -> None:
        for action in (next_step.EXTRACT, next_step.LOADS, next_step.LINE, next_step.SAP):
            self.assertTrue(next_step.label(action))
            self.assertTrue(next_step.text(action))

    def test_the_load_button_says_to_calculate_the_loads(self) -> None:
        self.assertIn("荷载", next_step.label(next_step.LOADS))
        self.assertEqual(next_step.text(next_step.LOADS), "计算荷载")


class StateEndpointTests(unittest.TestCase):
    def test_state_reports_the_next_action(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            store = _store(root)
            project = store.create_project("甲项目")
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                before = client.get(f"/api/projects/{project['id']}/state").json()
                self.assertEqual(before["next_action"], next_step.EXTRACT)
                self.assertTrue(before["next_label"])
                self.assertTrue(before["next_text"])

                results = root / "projects" / "甲项目" / "成果"
                results.mkdir(parents=True, exist_ok=True)
                (results / "design_case.json").write_text("{}", encoding="utf-8")
                after = client.get(f"/api/projects/{project['id']}/state").json()
                self.assertEqual(after["next_action"], next_step.CHOOSE_CODE)
                self.assertEqual(len(after["next_options"]), 2)

                _write_case(results, next_step.ASCE)
                settled = client.get(f"/api/projects/{project['id']}/state").json()
                self.assertEqual(settled["next_action"], next_step.LOADS)
                self.assertEqual(settled["next_text"], "计算荷载")


class DoneEventTests(unittest.TestCase):
    def test_the_done_event_carries_the_next_step(self) -> None:
        from agent.server import _next_step_payload

        with tempfile.TemporaryDirectory() as folder:
            root = Path(folder)
            payload = _next_step_payload(root)
            self.assertEqual(payload["next_action"], next_step.EXTRACT)

            _write_case(root, next_step.ASCE)
            payload = _next_step_payload(root)
            self.assertEqual(payload["next_action"], next_step.LOADS)
            self.assertIn("荷载", payload["next_label"])


class ChooseCodeTests(unittest.TestCase):
    def test_the_two_buttons_parse_into_the_two_codes(self) -> None:
        from agent.load_check import collect_updates

        asce = next_step.options(next_step.CHOOSE_CODE)[0]
        euro = next_step.options(next_step.CHOOSE_CODE)[1]
        self.assertEqual(
            collect_updates(asce["next_text"]),
            {"site.design_code": next_step.ASCE},
        )
        self.assertEqual(
            collect_updates(euro["next_text"]),
            {"site.design_code": next_step.EURO},
        )

    def test_picking_a_code_writes_it_and_the_matching_averaging(self) -> None:
        from agent.case_edit import persist_updates
        from agent.load_check import collect_updates
        from agent.settings import ROOT

        sample = json.loads(
            (ROOT / "fixtures" / "design_case.sample.json").read_text(encoding="utf-8")
        )
        sample["site"]["design_code"] = "USA(ASCE7-05)"
        sample["code_pack"] = "USA(ASCE7-05)"
        sample["site"]["wind_speed_averaging"] = "3 s gust"
        with tempfile.TemporaryDirectory() as folder:
            path = Path(folder) / "design_case.json"
            path.write_text(json.dumps(sample, ensure_ascii=False, indent=2), encoding="utf-8")
            _changed, wrote, saved = persist_updates(
                sample,
                collect_updates(next_step.options(next_step.CHOOSE_CODE)[1]["next_text"]),
                path,
                "design_case.json",
            )
            self.assertTrue(wrote, saved)
            after = json.loads(path.read_text(encoding="utf-8"))
            self.assertEqual(after["site"]["design_code"], next_step.EURO)
            self.assertEqual(after["code_pack"], next_step.EURO)
            # EN 要 10 min mean，不能留着 ASCE 的 3 s gust。
            self.assertEqual(after["site"]["wind_speed_averaging"], "10 min mean")


def _write_case(root: Path, code: str | None) -> None:
    """写一份只带设计规范的设计案例。"""
    case = {"site": {"design_code": code}, "code_pack": code}
    (root / "design_case.json").write_text(
        json.dumps(case, ensure_ascii=False),
        encoding="utf-8",
    )


def _store(folder: str) -> "Store":  # type: ignore[name-defined]
    from agent.store import Store

    return Store(Path(folder) / "assistant.db", Path(folder) / "projects")


if __name__ == "__main__":
    unittest.main()
