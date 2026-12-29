"""会话注入的那一行必须带上条件：条件是这条判断的适用边界。"""

from __future__ import annotations

import argparse
import contextlib
import importlib.util
import io
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import intent  # noqa: E402


def load():
    spec = importlib.util.spec_from_file_location("hook_context", HERE.parent / "scripts" / "hook_context.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["hook_context"] = module
    spec.loader.exec_module(module)
    return module


def rule(statement: str, conditions=None, exclusions=None) -> dict:
    return {
        "id": "e-condition-test",
        "kind": "project-decision",
        "scope": "project",
        "project_id": "demo",
        "status": "active",
        "statement": statement,
        "conditions": list(conditions or []),
        "exclusions": list(exclusions or []),
    }


class HookLineTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load()

    def test_condition_and_exception_both_carried(self):
        line = self.mod.line_of(
            rule("接口超时不能超过 8 秒", ["下单链路的同步 HTTP 接口"], ["离线批处理任务不受此限制"])
        )
        self.assertIn("接口超时不能超过 8 秒", line)
        self.assertIn("条件：下单链路的同步 HTTP 接口", line)
        self.assertIn("例外：离线批处理任务不受此限制", line)

    def test_condition_only_rule(self):
        line = self.mod.line_of(rule("列表每页 50 条", ["后台列表页"]))
        self.assertIn("条件：后台列表页", line)
        self.assertNotIn("例外", line)

    def test_plain_rule_unchanged(self):
        self.assertEqual(self.mod.line_of(rule("回复先给结论")), "- 回复先给结论")

    def test_long_boundary_keeps_statement_and_points_to_show(self):
        line = self.mod.line_of(rule("接口超时不能超过 8 秒", ["适配范围很宽的一条判断适用条件" * 30]))
        self.assertIn("接口超时不能超过 8 秒", line)
        self.assertIn("用 show 展开", line)

    def test_long_statement_still_points_to_show(self):
        line = self.mod.line_of(rule("长" * 260))
        self.assertTrue(line.startswith("- 长"))
        self.assertIn("用 show 展开", line)

    def test_line_stays_within_budget(self):
        line = self.mod.line_of(rule("接口超时不能超过 8 秒", ["下单链路"], ["批处理"]), max_line=200)
        self.assertLessEqual(len(line), 202)


class HookSpeaksConditionsTest(unittest.TestCase):
    """走真入口：库里带条件的判断，注入文本和 --json 里都得有这些条件。"""

    @classmethod
    def setUpClass(cls):
        cls.mod = load()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        base = Path(self.temporary.name)
        self.home = base / "store"
        self.workspace = base / "repo"
        self.workspace.mkdir(parents=True)
        self.home.mkdir(parents=True)
        intent.initialize(self.home)
        intent.set_authorization(self.home, "hook-test", "测试环境写入")
        revision = intent.load_state(self.home)["revision"]
        intent.register_project(
            self.home,
            argparse.Namespace(
                id="demo",
                name="示例项目",
                intent="验证注入",
                workspace=[str(self.workspace)],
                expected_revision=revision,
            ),
        )
        revision = intent.load_state(self.home)["revision"]
        intent.learn(
            self.home,
            {
                "kind": "project-decision",
                "operation": "upsert",
                "scope": "project",
                "project_id": "demo",
                "statement": "接口超时不能超过 8 秒",
                "reason": "超时会拖垮下单链路。",
                "conditions": ["下单链路的同步 HTTP 接口"],
                "exclusions": ["离线批处理任务不受此限制"],
                "source": {"type": "explicit_user", "reference": "hook-test", "quote": "下单链路同步接口一律不超过 8 秒，离线批处理除外"},
                "status": "active",
            },
            revision,
        )

    def tearDown(self):
        self.temporary.cleanup()

    def run_hook(self, *argv: str) -> str:
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.mod.main(["--root", str(self.home), "--cwd", str(self.workspace), *argv])
        self.assertEqual(code, 0)
        return buffer.getvalue()

    def test_text_carries_condition(self):
        out = self.run_hook()
        self.assertIn("条件：下单链路的同步 HTTP 接口", out)

    def test_json_keeps_conditions(self):
        out = self.run_hook("--json")
        self.assertIn("下单链路的同步 HTTP 接口", out)


class ReviewCommentCarriesConditionTest(unittest.TestCase):
    """PR 评论也是给人看的边界：候选里带着条件，就不能只贴例外。"""

    @classmethod
    def setUpClass(cls):
        spec = importlib.util.spec_from_file_location("review_pr", HERE.parent / "scripts" / "review_pr.py")
        cls.mod = importlib.util.module_from_spec(spec)
        sys.modules["review_pr"] = cls.mod
        spec.loader.exec_module(cls.mod)

    def test_conditions_printed(self):
        text = self.mod.render(
            [
                {
                    "place": "x.py:2",
                    "text": "timeout = 10",
                    "statement": "接口超时不能超过 8 秒",
                    "similarity": 0.5,
                    "id": "e-1",
                    "conditions": ["下单链路的同步 HTTP 接口"],
                    "exclusions": ["离线批处理任务不受此限制"],
                    "matched_in": "statement",
                    "reason": "超时会拖垮下单链路",
                }
            ],
            1,
            2,
        )
        self.assertIn("条件：下单链路的同步 HTTP 接口", text)
        self.assertIn("例外：离线批处理任务不受此限制", text)
        self.assertIn("理由：超时会拖垮下单链路", text)

    def test_rule_without_conditions_unchanged(self):
        text = self.mod.render(
            [{"place": "x.py:2", "text": "t", "statement": "回复先给结论", "similarity": 0.4, "id": "e-2", "matched_in": "statement"}],
            1,
            1,
        )
        self.assertNotIn("条件：", text)

if __name__ == "__main__":
    unittest.main()
