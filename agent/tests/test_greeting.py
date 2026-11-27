"""项目建好以后主动打招呼的开场白。"""

from __future__ import annotations

import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest import mock

from agent.greeting import fallback_greeting, greeting_messages, stream_greeting
from agent.settings import Settings


class GreetingTests(unittest.TestCase):
    def test_fallback_has_three_paragraphs(self) -> None:
        text = fallback_greeting()
        parts = [item for item in text.split("\n\n") if item.strip()]
        self.assertEqual(len(parts), 3)
        self.assertIn("你好", parts[0])
        self.assertIn("设计助手", parts[0])
        self.assertIn("SAP2000", parts[1])
        self.assertIn("范工", parts[2])
        self.assertIn("联系", parts[2])

    def test_fallback_names_the_project(self) -> None:
        text = fallback_greeting("甲项目")
        self.assertIn("甲项目", text)
        parts = [item for item in text.split("\n\n") if item.strip()]
        self.assertEqual(len(parts), 3)

    def test_messages_ask_for_introduction_and_start(self) -> None:
        messages = greeting_messages("甲项目")
        system = messages[0].content
        self.assertIn("甲项目", system)
        self.assertIn("你是谁", messages[1].content)
        self.assertIn("三件事", system)
        self.assertIn("缔造者", system)
        self.assertIn("范工", system)
        self.assertIn("联系", system)

    def test_stream_yields_the_model_text(self) -> None:
        settings = Settings(api_key="sk-test", base_url="https://api.deepseek.com", model="deepseek-flash")

        class _Model:
            async def astream(self, messages):
                yield type("Chunk", (), {"content": "你好，我是助手。"})()
                yield type("Chunk", (), {"content": "把资料拖进来。"})()

        async def run() -> str:
            with mock.patch("agent.greeting.build_model", return_value=_Model()):
                return "".join([piece async for piece in stream_greeting(settings, "甲项目")])

        import asyncio

        text = asyncio.run(run())
        self.assertEqual(text, "你好，我是助手。把资料拖进来。")


class GreetingStoreTests(unittest.TestCase):
    def test_greeting_becomes_the_first_message(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            self.assertFalse(store.has_greeting(project["id"]))
            summary = store.add_greeting(project["id"], "你好，我是助手。")
            self.assertTrue(store.has_greeting(project["id"]))
            saved = store.get(summary["id"])
            self.assertEqual([item["role"] for item in saved["messages"]], ["assistant"])
            self.assertEqual(saved["messages"][0]["content"], "你好，我是助手。")
            self.assertEqual(store.list_summaries(project["id"])[0]["id"], summary["id"])

    def test_greeting_does_not_stop_the_first_real_question(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            greeting = store.add_greeting(project["id"], "你好，我是助手。")
            turn = store.start_turn(project["id"], greeting["id"], "从资料提取设计参数")
            self.assertEqual(turn["title"], "从资料提取设计参数")
            saved = store.get(greeting["id"])
            self.assertEqual(
                [item["role"] for item in saved["messages"]],
                ["assistant", "user"],
            )

    def test_greeting_is_only_generated_once(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            store.add_greeting(project["id"], "你好。")
            again = store.add_greeting(project["id"], "又说一遍。")
            saved = store.get(again["id"])
            self.assertEqual(len(saved["messages"]), 2)
            self.assertEqual(len(store.list_summaries(project["id"])), 1)

    def test_a_project_without_a_greeting_is_not_flagged(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            store.start_turn(project["id"], None, "先算个荷载")
            self.assertFalse(store.has_greeting(project["id"]))


class AwaitingExtractionTests(unittest.TestCase):
    def test_new_project_waits_for_extraction(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            self.assertFalse(store.awaiting_extraction(project["id"]))
            store.add_greeting(project["id"], "你好，我是助手。")
            self.assertTrue(store.awaiting_extraction(project["id"]))

    def test_the_option_goes_away_after_the_user_asks(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            greeting = store.add_greeting(project["id"], "你好，我是助手。")
            store.start_turn(project["id"], greeting["id"], "从资料提取设计参数")
            self.assertFalse(store.awaiting_extraction(project["id"]))

    def test_an_ordinary_conversation_is_not_waiting(self) -> None:
        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            store.start_turn(project["id"], None, "你好")
            self.assertFalse(store.awaiting_extraction(project["id"]))

    def test_state_endpoint_reports_the_option(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                before = client.get(f"/api/projects/{project['id']}/state")
                self.assertFalse(before.json()["awaiting_extraction"])
                store.add_greeting(project["id"], "你好。")
                after = client.get(f"/api/projects/{project['id']}/state")
                self.assertTrue(after.json()["awaiting_extraction"])


class GreetingEndpointTests(unittest.TestCase):
    def test_endpoint_streams_and_saves_the_greeting(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")

            async def fake_stream(settings, project_name=""):
                yield "你好，我是助手。"
                yield "把资料拖到右侧。"

            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}), mock.patch(
                "agent.server.store", store
            ), mock.patch("agent.server.stream_greeting", fake_stream):
                client = TestClient(app)
                response = client.post(f"/api/projects/{project['id']}/greeting")
            self.assertEqual(response.status_code, 200)
            self.assertIn("你好，我是助手。", response.text)
            self.assertIn("done", response.text)
            self.assertTrue(store.has_greeting(project["id"]))
            saved = store.get(store.list_summaries(project["id"])[0]["id"])
            self.assertEqual(saved["messages"][0]["content"], "你好，我是助手。把资料拖到右侧。")

    def test_endpoint_falls_back_when_the_model_fails(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")

            async def failing_stream(settings, project_name=""):
                raise RuntimeError("model down")
                yield  # pragma: no cover

            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "sk-test"}), mock.patch(
                "agent.server.store", store
            ), mock.patch("agent.server.stream_greeting", failing_stream):
                client = TestClient(app)
                response = client.post(f"/api/projects/{project['id']}/greeting")
            self.assertEqual(response.status_code, 200)
            self.assertIn("范工", response.text)
            self.assertTrue(store.has_greeting(project["id"]))

    def test_endpoint_falls_back_without_an_api_key(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            with mock.patch.dict(os.environ, {"DEEPSEEK_API_KEY": "  "}), mock.patch(
                "agent.server.store", store
            ):
                client = TestClient(app)
                response = client.post(f"/api/projects/{project['id']}/greeting")
            self.assertEqual(response.status_code, 200)
            self.assertIn("范工", response.text)
            self.assertTrue(store.has_greeting(project["id"]))

    def test_endpoint_rejects_a_second_greeting(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            project = store.create_project("甲项目")
            store.add_greeting(project["id"], "你好。")
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                response = client.post(f"/api/projects/{project['id']}/greeting")
            self.assertEqual(response.status_code, 409)

    def test_endpoint_answers_an_unknown_project(self) -> None:
        from fastapi.testclient import TestClient

        from agent.server import app

        with tempfile.TemporaryDirectory() as folder:
            store = _store(folder)
            with mock.patch("agent.server.store", store):
                client = TestClient(app)
                response = client.post("/api/projects/aaaaaaaaaaaa/greeting")
            self.assertEqual(response.status_code, 404)


def _store(folder: str):
    from agent.store import Store

    root = Path(folder)
    return Store(root / "assistant.db", projects_root=root / "projects")


if __name__ == "__main__":
    unittest.main()
