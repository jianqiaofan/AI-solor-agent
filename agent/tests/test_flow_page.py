"""设计流程图的页面行为。

点一个没做完的节点，把对应的话填进输入框。
点一个做完的节点，先问要不要重做，确认了才填话。
后三个并行的成果输出做成按钮，第 6 步做完才放开。
"""

from __future__ import annotations

import re
import unittest
from pathlib import Path

from agent.settings import STATIC_DIR


def _script() -> str:
    return (STATIC_DIR / "app.js").read_text(encoding="utf-8")


def _style() -> str:
    return (STATIC_DIR / "app.css").read_text(encoding="utf-8")


def _html() -> str:
    return (STATIC_DIR / "index.html").read_text(encoding="utf-8")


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


class FlowMarkupTests(unittest.TestCase):
    def test_the_flow_container_is_in_the_page(self) -> None:
        html = _html()
        self.assertIn('id="flow"', html)
        self.assertIn('id="flow-svg"', html)
        self.assertIn('id="flow-hint"', html)

    def test_the_parallel_buttons_are_in_the_page(self) -> None:
        html = _html()
        self.assertIn('id="flow-buttons"', html)

    def test_the_flow_container_sits_above_the_result_body(self) -> None:
        html = _html()
        # 流程图在结果区的最上面，切换标签页时一直显示。
        self.assertLess(html.index('id="flow"'), html.index('id="result-body"'))

    def test_the_reopen_dialog_is_in_the_page(self) -> None:
        html = _html()
        self.assertIn('id="flow-dialog"', html)
        self.assertIn('id="flow-dialog-text"', html)
        self.assertIn('id="flow-cancel"', html)
        self.assertEqual(len(re.findall(r'id="flow-dialog"', html)), 1)

    def test_the_dialog_has_a_submit_and_a_cancel(self) -> None:
        html = _html()
        self.assertIn('id="flow-form"', html)
        self.assertIn('type="submit"', html)


class FlowClickTests(unittest.TestCase):
    def test_clicking_a_node_looks_up_the_node(self) -> None:
        body = _body(_script(), "onFlowClick")
        self.assertIn('data-node-id', body)
        self.assertIn("getAttribute(\"data-node-id\")", body)

    def test_a_finished_node_asks_before_it_fills_the_prompt(self) -> None:
        body = _body(_script(), "handleFlowPick")
        # 做完的节点先弹确认框。
        self.assertIn('node.state === "done"', body)
        self.assertIn("flowDialog.hidden = false", body)

    def test_a_finished_node_does_not_fill_the_prompt_right_away(self) -> None:
        body = _body(_script(), "handleFlowPick")
        # 弹框之前不填话。
        dialog_at = body.index("flowDialog.hidden = false")
        prompt_at = body.index("applyFlowPrompt(node)")
        self.assertLess(dialog_at, prompt_at)

    def test_an_unfinished_node_fills_the_prompt_directly(self) -> None:
        body = _body(_script(), "handleFlowPick")
        self.assertIn("applyFlowPrompt(node)", body)

    def test_the_running_node_is_not_clickable(self) -> None:
        body = _body(_script(), "handleFlowPick")
        self.assertIn("flowActive", body)
        self.assertIn("这一步正在做", body)

    def test_confirming_the_dialog_fills_the_prompt(self) -> None:
        body = _body(_script(), "confirmFlowDialog")
        self.assertIn("applyFlowPrompt(node)", body)

    def test_cancelling_the_dialog_fills_nothing(self) -> None:
        body = _body(_script(), "cancelFlowDialog")
        self.assertNotIn("applyFlowPrompt", body)

    def test_the_prompt_goes_through_the_shared_input_helper(self) -> None:
        body = _body(_script(), "applyFlowPrompt")
        # 沿用填输入框的既有做法：填进去不自动发，用户过目再发。
        self.assertIn("fillInput(node.prompt)", body)

    def test_the_button_uses_the_same_picking_logic(self) -> None:
        body = _body(_script(), "onFlowButtonClick")
        # 按钮和步骤条上的节点走同一套逻辑。
        self.assertIn("handleFlowPick", body)
        self.assertIn("data-node-id", body)


class FlowButtonTests(unittest.TestCase):
    def test_the_buttons_are_rendered_as_buttons(self) -> None:
        body = _body(_script(), "paintFlowButtons")
        self.assertIn("<button", body)
        self.assertIn("flow-button", body)

    def test_the_buttons_carry_the_node_id(self) -> None:
        body = _body(_script(), "paintFlowButtons")
        self.assertIn("data-node-id", body)

    def test_the_buttons_are_locked_until_the_last_step_is_done(self) -> None:
        body = _body(_script(), "paintFlowButtons")
        # 第 6 步没做完，按钮是 disabled 的。
        self.assertIn("flowUnlocked", body)
        self.assertIn("disabled", body)

    def test_a_locked_button_explains_why_it_is_locked(self) -> None:
        body = _body(_script(), "onFlowButtonClick")
        self.assertIn("button.disabled", body)
        self.assertIn("先做完截面材质分析", body)

    def test_the_unlock_flag_comes_from_the_backend(self) -> None:
        body = _body(_script(), "renderFlow")
        self.assertIn("data.unlocked", body)


class FlowStateTests(unittest.TestCase):
    def test_three_states_are_styled(self) -> None:
        style = _style()
        self.assertIn(".flow-node.is-done", style)
        self.assertIn(".flow-node.is-active", style)
        self.assertIn(".flow-node.is-todo", style)

    def test_the_running_state_pulses(self) -> None:
        style = _style()
        self.assertIn("@keyframes flow-pulse", style)
        self.assertIn("animation: flow-pulse", style)

    def test_the_track_scrolls_sideways(self) -> None:
        style = _style()
        self.assertIn(".flow-track", style)
        self.assertIn("overflow-x: auto", style)

    def test_the_done_edge_is_a_different_colour(self) -> None:
        style = _style()
        self.assertIn(".flow-line.is-done", style)

    def test_the_steps_use_the_element_colour(self) -> None:
        style = _style()
        # Element 步骤条的主色。
        self.assertIn("#409eff", style)

    def test_the_locked_button_is_styled(self) -> None:
        style = _style()
        self.assertIn(".flow-button.is-locked", style)

    def test_the_script_reports_the_running_activity(self) -> None:
        source = _script()
        body = _body(source, "setFlowActivity")
        self.assertIn("FLOW_ACTIVITY", body)
        self.assertIn("paintFlow()", body)

    def test_every_step_has_an_activity_name(self) -> None:
        source = _script()
        for node_id in ("extract", "loads", "layout", "analysis", "section"):
            self.assertIn(f'"{node_id}"', source, f"{node_id} 没有对应的活动文字")

    def test_the_flow_is_reloaded_after_a_turn(self) -> None:
        source = _script()
        body = _body(source, "refreshFlow")
        self.assertIn("renderFlow()", body)

    def test_the_running_state_is_cleared_when_the_turn_ends(self) -> None:
        source = _script()
        self.assertIn('setFlowActivity("")', source)


class FlowStepsTests(unittest.TestCase):
    def test_the_steps_are_drawn_as_dots(self) -> None:
        body = _body(_script(), "flowNodeSvg")
        self.assertIn("flow-dot", body)

    def test_the_node_keeps_its_click_handle(self) -> None:
        body = _body(_script(), "flowNodeSvg")
        # 改样式不能把点击用的句柄弄丢。
        self.assertIn("data-node-id", body)
        self.assertIn('role="button"', body)

    def test_the_nodes_are_numbered_in_order(self) -> None:
        body = _body(_script(), "paintFlow")
        self.assertIn("flowNodeSvg(node, spot, index + 1)", body)

    def test_the_steps_are_laid_out_in_one_row(self) -> None:
        body = _body(_script(), "placeFlowNodes")
        self.assertIn("FLOW_STEP_W", body)
        self.assertIn("chain", body)

    def test_the_three_states_are_still_drawn(self) -> None:
        body = _body(_script(), "flowStateOf")
        self.assertIn('"active"', body)
        self.assertIn('"done"', body)
        self.assertIn('"todo"', body)

    def test_the_subtitle_tells_the_state(self) -> None:
        body = _body(_script(), "flowSubtitle")
        self.assertIn("进行中", body)
        self.assertIn("已完成", body)
        self.assertIn("未完成", body)

    def test_the_buttons_have_right_angle_corners(self) -> None:
        style = _style()
        # 用户要求那三个是直角的长方形按钮。
        body = _style().split(".flow-button {")[1].split("}")[0]
        self.assertIn("border-radius: 0", body)

    def test_the_step_bar_stays_short(self) -> None:
        source = _script()
        # 步骤条压扁，别把下面的内容挤下去。
        self.assertIn("FLOW_STEP_R = 12", source)
        self.assertIn("FLOW_STEP_W = 122", source)
