"""MCP 面写判断：条件与例外必须由人说，缺了就拒，不许机器编一句占位。

背景：`intent learn` 在缺条件/例外时是拒的（「learn 缺这些字段，不代填」），而同一库的
MCP 写入路径缺了会填「用户明说过的场景」「用户没有说明的例外」两句空话，把边界写进库里，
再经 brief 交给下一个 agent——看起来有边界，实际一句都不是用户说的。
"""

from __future__ import annotations

import importlib.util
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


SKILL_ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(SKILL_ROOT / "scripts"))

import intent  # noqa: E402


def load_mcp():
    spec = importlib.util.spec_from_file_location(
        "mcp_server", SKILL_ROOT / "scripts/mcp_server.py"
    )
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


mcp = load_mcp()

PLACEHOLDER_CONDITION = "用户明说过的场景"
PLACEHOLDER_EXCLUSION = "用户没有说明的例外"


class McpLearnBoundariesTest(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.root = Path(self.tmp.name)
        subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SKILL_ROOT / "scripts/intent.py"),
                "--root",
                str(self.root),
                "init",
            ],
            check=True,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        (self.root / "data/authorization.json").write_text(
            json.dumps(
                {"enabled": True, "source": "test", "quote": "自己写"},
                ensure_ascii=False,
            ),
            encoding="utf-8",
        )

    def tearDown(self):
        self.tmp.cleanup()

    def base_args(self, **overrides):
        args = {
            "statement": "接口超时不能超过 8 秒",
            "reason": "超过 8 秒的请求会被网关先掐断，用户只看到报错。",
            "quote": "这个接口不许超过八秒。",
            "conditions": ["对外接口"],
            "exclusions": ["导出和批量任务"],
            "reference": "synthetic-fixture",
        }
        args.update(overrides)
        return args

    def revision(self):
        return json.loads(mcp.handle_call(self.root, "memory_check", {}))["revision"]

    def refusal(self, args):
        with self.assertRaises(ValueError) as caught:
            mcp.handle_call(self.root, "memory_learn", args)
        return str(caught.exception)

    def test_missing_conditions_is_refused_by_name(self):
        """没给「什么情况下成立」就拒，并点名缺哪个字段。"""
        message = self.refusal(self.base_args(conditions=None))
        self.assertIn("conditions", message)
        self.assertNotIn(PLACEHOLDER_CONDITION, message)

    def test_missing_exclusions_is_refused_by_name(self):
        message = self.refusal(self.base_args(exclusions=None))
        self.assertIn("exclusions", message)
        self.assertNotIn(PLACEHOLDER_EXCLUSION, message)

    def test_empty_or_blank_entries_count_as_missing(self):
        """空数组、全是空白的条目，都不算说了边界。"""
        for broken in ([], ["   "], [""]):
            with self.subTest(entries=broken):
                self.assertIn("conditions", self.refusal(self.base_args(conditions=broken)))

    def test_refusal_writes_nothing(self):
        """拒了就不能留痕：库里不该多出一条规则，revision 不动。"""
        before = self.revision()
        with self.assertRaises(ValueError):
            mcp.handle_call(self.root, "memory_learn", self.base_args(conditions=None))
        after = self.revision()
        self.assertEqual(before, after)
        state = json.loads((self.root / "data/state.json").read_text(encoding="utf-8-sig"))
        self.assertEqual(len(state.get("rules", [])), 0)

    def test_what_was_said_is_what_gets_stored(self):
        """写了就必须原样是用户那句话里的边界，不许掺任何东西。"""
        args = self.base_args(conditions=["对外接口", "移动端接口"], exclusions=["导出任务"])
        learned = json.loads(mcp.handle_call(self.root, "memory_learn", args))
        shown = json.loads(
            mcp.handle_call(self.root, "memory_show", {"id": learned["event_id"]})
        )
        rule = shown["items"][0] if "items" in shown else shown
        self.assertEqual(rule["conditions"], ["对外接口", "移动端接口"])
        self.assertEqual(rule["exclusions"], ["导出任务"])

    def test_brief_never_carries_placeholder_boundaries(self):
        """brief 是给下一个 agent 的入口，占位话一旦进去就等于假边界。"""
        mcp.handle_call(self.root, "memory_learn", self.base_args())
        brief = mcp.handle_call(self.root, "memory_brief", {"query": "接口 超时"})
        self.assertNotIn(PLACEHOLDER_CONDITION, brief)
        self.assertNotIn(PLACEHOLDER_EXCLUSION, brief)
        self.assertIn("对外接口", brief)

    def test_schema_marks_boundaries_required(self):
        """说明书属契约：代码要求的字段，schema 里也要标必填。"""
        tools = {tool["name"]: tool for tool in mcp.TOOLS}
        required = tools["memory_learn"]["inputSchema"]["required"]
        self.assertIn("conditions", required)
        self.assertIn("exclusions", required)

    def test_cli_learn_refuses_the_same_gap(self):
        """CLI 与 MCP 两条写入路径要拒同一件事，别一边拒一边编。"""
        result = subprocess.run(
            [
                sys.executable,
                "-X",
                "utf8",
                str(SKILL_ROOT / "scripts/intent.py"),
                "--root",
                str(self.root),
                "learn",
                "--statement",
                "接口超时不能超过 8 秒",
                "--reason",
                "超过 8 秒的请求会被网关先掐断。",
                "--quote",
                "这个接口不许超过八秒。",
                "--when",
                "对外接口",
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
            env=dict(os.environ, INTENT_HOME=str(self.root)),
        )
        self.assertNotEqual(result.returncode, 0)
        self.assertIn("except", result.stderr + result.stdout)
        self.assertNotIn(PLACEHOLDER_EXCLUSION, result.stderr + result.stdout)


if __name__ == "__main__":
    unittest.main()
