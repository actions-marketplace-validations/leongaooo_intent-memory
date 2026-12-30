"""验证资产契约的模板：打印出来就能存、能记，不用读源码猜字段。"""

import json
from pathlib import Path
import subprocess
import sys
import tempfile
import unittest


KIND_DETAILS = {
    "module": {"reuse_points", "interface"},
    "pitfall": {"triggers", "prechecks", "recovery"},
    "workflow": {"steps", "acceptance"},
}


class AssetExampleTests(unittest.TestCase):
    """模板是给人照抄的输入，必须原样过校验，而不是只长得像。"""

    def setUp(self) -> None:
        self.directory = tempfile.TemporaryDirectory()
        self.root = Path(self.directory.name)
        self.script = Path(__file__).resolve().parents[1] / "scripts/intent.py"
        self.run_cli("init")
        (self.root / "data/authorization.json").write_text(
            json.dumps(
                {
                    "enabled": True,
                    "source": "synthetic test",
                    "quote": "仅授权隔离测试资料写入",
                    "scope": "isolated fixture",
                }
            ),
            encoding="utf-8",
        )
        self.run_cli(
            "project",
            "--id", "example-product",
            "--name", "合成项目",
            "--intent", "模板契约验证",
            "--expected-revision", "0",
        )

    def tearDown(self) -> None:
        self.directory.cleanup()

    def run_cli(self, *arguments: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [
                sys.executable,
                "-B",
                "-X",
                "utf8",
                str(self.script),
                "--root",
                str(self.root),
                *arguments,
            ],
            capture_output=True,
            text=True,
            encoding="utf-8",
        )

    def save(self, payload: Path, revision: int) -> subprocess.CompletedProcess:
        return self.run_cli(
            "asset-save",
            "--input", str(payload),
            "--expected-revision", str(revision),
        )

    def make_active(self, kind: str = "pitfall") -> dict:
        example = json.loads(
            self.run_cli("asset-save", "--example", kind).stdout
        )
        example["status"] = "active"
        example["evidence"] = ["2026-12-26 的复核记录"]
        return example

    def test_every_kind_example_saves_as_is(self) -> None:
        payload = self.root / "asset.json"
        for revision, kind in enumerate(("module", "pitfall", "workflow")):
            with self.subTest(kind=kind):
                example = json.loads(
                    self.run_cli("asset-save", "--example", kind).stdout
                )
                self.assertEqual(example["kind"], kind)
                self.assertEqual(example["project_id"], "example-product")
                self.assertEqual(
                    set(example["details"]), KIND_DETAILS[kind]
                )
                payload.write_text(json.dumps(example), encoding="utf-8")
                saved = self.save(payload, revision)
                self.assertEqual(saved.returncode, 0, saved.stderr)
                self.assertEqual(
                    json.loads(saved.stdout)["asset_revision"], revision + 1
                )

    def test_bare_example_prints_module_and_mentions_candidate_gap(self) -> None:
        run = self.run_cli("asset-save", "--example")
        self.assertEqual(run.returncode, 0, run.stderr)
        self.assertEqual(json.loads(run.stdout)["kind"], "module")
        self.assertIn("candidate", run.stderr)

    def test_use_example_targets_active_asset_and_records(self) -> None:
        payload = self.root / "active.json"
        payload.write_text(
            json.dumps(self.make_active("module")), encoding="utf-8"
        )
        saved = self.save(payload, 0)
        self.assertEqual(saved.returncode, 0, saved.stderr)
        run = self.run_cli("asset-use", "--example")
        self.assertEqual(run.returncode, 0, run.stderr)
        usage = json.loads(run.stdout)
        self.assertEqual(usage["used_asset_ids"], ["example-module"])
        self.assertEqual(usage["retrieved_asset_ids"], ["example-module"])
        self.assertEqual(usage["project_id"], "example-product")
        payload.write_text(json.dumps(usage), encoding="utf-8")
        recorded = self.run_cli(
            "asset-use",
            "--input", str(payload),
            "--expected-revision", "1",
        )
        self.assertEqual(recorded.returncode, 0, recorded.stderr)
        catalog = json.loads((self.root / "data/capabilities.json").read_text())
        self.assertEqual(len(catalog["uses"]), 1)

    def test_use_example_without_active_asset_says_what_is_missing(self) -> None:
        payload = self.root / "candidate.json"
        payload.write_text(
            json.dumps(json.loads(self.run_cli("asset-save", "--example").stdout)),
            encoding="utf-8",
        )
        self.assertEqual(self.save(payload, 0).returncode, 0)
        run = self.run_cli("asset-use", "--example")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("active", run.stderr)
        self.assertIn("intent asset-save --example", run.stderr)

    def test_missing_input_points_at_the_example(self) -> None:
        for command in ("asset-save", "asset-use"):
            with self.subTest(command=command):
                run = self.run_cli(command)
                self.assertNotEqual(run.returncode, 0)
                self.assertNotIn("usage: intent", run.stderr)
                self.assertIn("--expected-revision", run.stderr)
                self.assertIn(f"intent {command} --example", run.stderr)

    def test_unknown_kind_is_named_not_silently_defaulted(self) -> None:
        run = self.run_cli("asset-save", "--example", "rubbish")
        self.assertNotEqual(run.returncode, 0)
        self.assertIn("module / pitfall / workflow", run.stderr)


if __name__ == "__main__":
    unittest.main()
