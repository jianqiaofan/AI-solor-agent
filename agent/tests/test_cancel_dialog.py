"""取消「调用 SAP2000」对话框以后，输入框和发送按钮要还能用。

点「确认」才调用 SAP2000。点「取消」就是这次不调用，
但话要还给用户，发送按钮也得跟着恢复，不能让人卡住。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from agent.settings import STATIC_DIR


def _script() -> str:
    return (STATIC_DIR / "app.js").read_text(encoding="utf-8")


def _body(source: str, name: str) -> str:
    """取出一个函数的函数体，用来检查它做了哪几件事。"""
    start = source.index(f"function {name}(")
    depth = 0
    opened = False
    for index in range(start, len(source)):
        char = source[index]
        if char == "{":
            depth += 1
            opened = True
        elif char == "}":
            depth -= 1
            if opened and depth == 0:
                return source[start : index + 1]
    raise AssertionError(f"没有找到函数 {name}")


class CancelDialogTests(unittest.TestCase):
    def test_cancelling_restores_the_composer(self) -> None:
        source = _script()
        for name in ("cancelSapDialog", "cancelCadDialog"):
            body = _body(source, name)
            self.assertIn("releaseComposer()", body, f"{name} 应当把输入框还给用户")

    def test_the_triggering_message_is_remembered_and_given_back(self) -> None:
        source = _script()
        # 记住是用户哪句话触发的对话框。
        self.assertIn("pendingDialog = { kind: \"sap\"", source)
        self.assertIn("pendingDialog = { kind: \"cad\"", source)
        # 取消时把这句话放回输入框。
        restore = _body(source, "releaseComposer")
        self.assertIn("inputEl.value = restored", restore)

    def test_the_send_button_is_synced_after_cancelling(self) -> None:
        restore = _body(_script(), "releaseComposer")
        # 发送按钮按输入框里的内容决定能不能点，这里要重新算一次。
        self.assertIn("syncSend()", restore)

    def test_confirming_still_calls_sap_and_does_not_restore_the_text(self) -> None:
        source = _script()
        confirm = _body(source, "confirmSap")
        self.assertIn("sendMessage(\"确认调用 SAP2000\"", confirm)
        # 确认以后不再把那句话还回去。
        self.assertNotIn("releaseComposer()", confirm)

    def test_the_cancel_button_is_wired_to_the_cancel_handler(self) -> None:
        source = _script()
        self.assertIn(
            'getElementById("sap-cancel").addEventListener("click", cancelSapDialog)',
            source,
        )
        self.assertIn(
            'getElementById("cad-cancel").addEventListener("click", cancelCadDialog)',
            source,
        )

    def test_escape_also_cancels_instead_of_only_closing(self) -> None:
        source = _script()
        self.assertIn("if (!sapDialog.hidden) cancelSapDialog();", source)
        self.assertIn("if (!cadDialog.hidden) cancelCadDialog();", source)

    def test_cancelling_says_that_sap_was_not_called(self) -> None:
        source = _script()
        self.assertIn("没有调用 SAP2000", source)
        self.assertIn("没有关闭 AutoCAD", source)

    def test_the_dialog_markup_is_unchanged(self) -> None:
        html = (STATIC_DIR / "index.html").read_text(encoding="utf-8")
        self.assertIn('id="sap-cancel"', html)
        self.assertIn('id="cad-cancel"', html)
        # 确认是提交按钮，取消是普通按钮，两个都要在。
        self.assertEqual(len(re.findall(r'id="sap-cancel"', html)), 1)
        self.assertEqual(len(re.findall(r'id="cad-cancel"', html)), 1)


class ComposerStateTests(unittest.TestCase):
    def test_the_send_button_follows_the_input_content(self) -> None:
        body = _body(_script(), "syncSend")
        # 输入框是空的，发送按钮就不能点。
        self.assertIn('inputEl.value.trim() === ""', body)

    def test_the_composer_is_not_left_disabled_by_the_dialog(self) -> None:
        source = _script()
        # 对话框开着的时候不能把输入框整个禁掉，只能盖住。
        self.assertNotIn("inputEl.disabled = true", source)


if __name__ == "__main__":
    unittest.main()
