"""第一次用的人看得懂报错：别报内部字段名，别把 Windows 路径转义成四个反斜杠。

两处都是 0.7.10 真跑出来的：

- `intent authorize` 不带参数回 `{"error": "Missing non-empty text: authorization.source"}`，
  字段名是内部实现的，人不知道该补哪个 flag。
- 库还没建就跑 `intent import scan` 回 `[Errno 2] No such file or directory:
  'D:\\\\Temp\\\\home\\\\data\\\\state.json'`——路径被 JSON 再转义一遍，读起来像程序坏了。
"""

from __future__ import annotations

import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest

SCRIPT = Path(__file__).resolve().parents[1] / "scripts" / "intent.py"


def run(args: list[str], home: Path, cwd: Path) -> subprocess.CompletedProcess:
    env = dict(os.environ)
    env["INTENT_HOME"] = str(home)
    env["PYTHONUTF8"] = "1"
    return subprocess.run(
        [sys.executable, "-X", "utf8", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        cwd=str(cwd),
        env=env,
    )


def error_text(done: subprocess.CompletedProcess) -> str:
    return (done.stderr or done.stdout).strip()


class ErrorWordingTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.work = Path(tempfile.mkdtemp())

    def test_authorize_without_flags_names_both_flags(self) -> None:
        done = run(["authorize"], self.home, self.work)
        self.assertEqual(done.returncode, 1)
        text = error_text(done)
        self.assertIn("--source", text)
        self.assertIn("--quote", text)
        self.assertNotIn("authorization.source", text)

    def test_import_scan_without_store_says_what_to_run(self) -> None:
        (self.work / "AGENTS.md").write_text("# 一句规则\n", encoding="utf-8")
        done = run(
            ["import", "scan", "--from", "AGENTS.md", "--out", "import.json"],
            self.home,
            self.work,
        )
        self.assertEqual(done.returncode, 1)
        payload = json.loads(error_text(done))
        self.assertIn("intent init", payload["error"])
        self.assertNotIn("Errno", payload["error"])
        self.assertNotIn("\\\\", payload["error"])

    def test_read_commands_before_init_name_the_store_and_the_fix(self) -> None:
        """装完先跑 brief / search / assets / index 是常态，这四个不能只回 Errno 2。"""
        for command in ("brief", "search", "assets", "index"):
            with self.subTest(command=command):
                done = run([command], self.home, self.work)
                self.assertEqual(done.returncode, 1, done.stdout)
                payload = json.loads(error_text(done))
                message = payload["error"]
                self.assertIn("intent init", message)
                self.assertNotIn("Errno", message)
                self.assertNotIn("\\\\", message)

    def test_export_outside_store_points_at_exports(self) -> None:
        """导出写到库外，原来回 `'/x.zip' is not in the subpath of '/home'`。"""
        outside = Path(tempfile.mkdtemp()) / "x.zip"
        done = run(["export", "--mode", "public", "--out", str(outside)], self.home, self.work)
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("exports", message)
        self.assertNotIn("subpath", message)

    def test_record_input_missing_file_says_which_file(self) -> None:
        done = run(["record", "--input", str(self.work / "nope.json")], self.home, self.work)
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("找不到这个文件", message)
        self.assertNotIn("Errno", message)

    def test_record_input_bad_json_names_the_line(self) -> None:
        """坏 JSON 原来回 `Expecting property name enclosed in double quotes: line 1 column 8`。"""
        broken = self.work / "broken.json"
        broken.write_text('{"kind": "preference",}', encoding="utf-8")
        done = run(["record", "--input", str(broken)], self.home, self.work)
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("不是合法 JSON", message)
        self.assertIn("第 1 行", message)
        self.assertNotIn("Expecting", message)

    def test_record_input_not_an_object_points_at_braces(self) -> None:
        listed = self.work / "listed.json"
        listed.write_text("[1, 2]\n", encoding="utf-8")
        done = run(["record", "--input", str(listed)], self.home, self.work)
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("顶层不是对象", message)
        self.assertNotIn("Expected JSON object", message)

    def test_report_path_through_a_file_says_which_part_blocks_it(self) -> None:
        """`--report <一个文件>/r.md` 原来回 `[Errno 20] Not a directory`。"""
        blocked = self.work / "blocked.md"
        blocked.write_text("not a directory\n", encoding="utf-8")
        run(["init"], self.home, self.work)
        for args in (
            ["gate", "--text", "把接口超时从 5 秒调到 30 秒", "--report", f"{blocked}/r.md"],
            ["check", "--report", f"{blocked}/r.md"],
        ):
            with self.subTest(command=args[0]):
                done = run(args, self.home, self.work)
                self.assertEqual(done.returncode, 1, done.stdout)
                message = json.loads(error_text(done))["error"]
                self.assertIn("报告写不进这个路径", message)
                self.assertIn("--report", message)
                self.assertNotIn("Errno", message)
                self.assertNotIn("Not a directory", message)
    def _prepare_writable_store(self) -> None:
        run(["init"], self.home, self.work)
        run(
            [
                "authorize",
                "--source",
                "2026-12-30 的对话",
                "--quote",
                "订单列表以后按 50 条一页",
            ],
            self.home,
            self.work,
        )
        run(
            [
                "project",
                "--id",
                "shop",
                "--name",
                "店铺",
                "--intent",
                "订单后台",
                "--workspace",
                str(self.work),
            ],
            self.home,
            self.work,
        )

    def test_learn_unknown_kind_lists_the_real_ones(self) -> None:
        """`intent learn --kind rule` 原来只回 `Unknown event kind`：连能写哪几种都不说。"""
        self._prepare_writable_store()
        done = run(
            [
                "learn",
                "--kind",
                "rule",
                "--project",
                "shop",
                "--statement",
                "订单列表一页最多 50 条",
                "--when",
                "分页列表页",
                "--except",
                "报表导出不分页",
                "--reason",
                "超过 50 条用户找不到自己那行",
                "--quote",
                "订单列表以后按 50 条一页",
                "--reference",
                "2026-12-30 的对话",
            ],
            self.home,
            self.work,
        )
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("不认识", message)
        self.assertIn("rule", message)
        self.assertIn("project-decision", message)
        self.assertIn("preference", message)
        self.assertNotIn("Unknown event kind", message)

    def test_record_unknown_kind_points_at_the_real_ones(self) -> None:
        """record 走的是同一条校验，别只在 learn 那一头说人话。"""
        self._prepare_writable_store()
        event = {
            "kind": "rule",
            "scope": "global",
            "statement": "订单列表一页最多 50 条",
            "reason": "超过 50 条找不到自己那行",
            "conditions": ["分页列表页"],
            "exclusions": ["报表导出不分页"],
            "source": {
                "type": "explicit_user",
                "reference": "2026-12-30 的对话",
                "quote": "订单列表以后按 50 条一页",
            },
            "status": "active",
        }
        path = self.work / "event.json"
        path.write_text(json.dumps(event, ensure_ascii=False), encoding="utf-8")
        done = run(["record", "--input", str(path)], self.home, self.work)
        self.assertEqual(done.returncode, 1, done.stdout)
        message = json.loads(error_text(done))["error"]
        self.assertIn("不认识", message)
        self.assertIn("business-fact", message)
        self.assertNotIn("Unknown event kind", message)


if __name__ == "__main__":
    unittest.main()
