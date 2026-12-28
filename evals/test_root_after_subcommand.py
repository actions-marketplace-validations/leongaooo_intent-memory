"""`intent check --root <库>` 是几乎每个新用户都会写的顺序，不该回「看不懂的参数」。

0.7.36 真跑：

    $ intent check --root D:\\Temp\\demo-store
    intent: error: unrecognized arguments: --root D:\\Temp\\demo-store

--root 是全局参数，argparse 只认写在子命令前面。用户没法从这句话里知道「换个顺序就行」，
所以这里把写在后面的 --root（含 --root=<库>）挪到最前面，其余参数照旧交给 argparse 判断。
"""

from __future__ import annotations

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


class RootAfterSubcommandTest(unittest.TestCase):
    def setUp(self) -> None:
        self.home = Path(tempfile.mkdtemp())
        self.work = Path(tempfile.mkdtemp())
        self.store = Path(tempfile.mkdtemp()) / "store"
        done = run(["--root", str(self.store), "init"], self.home, self.work)
        self.assertEqual(done.returncode, 0, done.stderr)

    def test_root_after_subcommand_answers_like_root_before(self) -> None:
        before = run(["--root", str(self.store), "check"], self.home, self.work)
        after = run(["check", "--root", str(self.store)], self.home, self.work)
        self.assertEqual(after.returncode, before.returncode, after.stderr)
        self.assertEqual(after.stdout, before.stdout)

    def test_root_equals_form_after_subcommand(self) -> None:
        before = run(["--root", str(self.store), "check"], self.home, self.work)
        after = run([f"check", f"--root={self.store}"], self.home, self.work)
        self.assertEqual(after.returncode, before.returncode, after.stderr)
        self.assertEqual(after.stdout, before.stdout)

    def test_root_after_subcommand_with_its_own_options(self) -> None:
        done = run(["brief", "--limit", "3", "--root", str(self.store)], self.home, self.work)
        self.assertEqual(done.returncode, 0, done.stderr)
        plain = run(["--root", str(self.store), "brief", "--limit", "3"], self.home, self.work)
        self.assertEqual(done.stdout, plain.stdout)

    def test_root_without_value_still_complains_about_root(self) -> None:
        done = run(["check", "--root"], self.home, self.work)
        self.assertEqual(done.returncode, 2)
        self.assertIn("--root", done.stderr)

    def test_other_unknown_options_are_not_absorbed(self) -> None:
        done = run(["check", "--json"], self.home, self.work)
        self.assertEqual(done.returncode, 2)
        self.assertIn("--json", done.stderr)


if __name__ == "__main__":
    unittest.main()
