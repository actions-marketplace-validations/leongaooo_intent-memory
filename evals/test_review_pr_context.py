"""撞上判断时要把「为什么定」和「原文」一起贴出来，不能只给结论和例外。

`review_pr.py` 头一句就写着：这个工具回答的是「原文、为什么定、什么情况除外，
一起贴出来」。候选走 `rule_card()`，卡片里只有 id/kind/scope/statement/
conditions/exclusions，于是 `render()` 里 `hit.get("reason")` 与
`hit.get("source", {}).get("reference")` 两个分支从来没被走到过——跑出来的评论
永远只有结论加例外。这组用例钉住这两行必须出现。
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "scripts"))

import intent  # noqa: E402


def load():
    spec = importlib.util.spec_from_file_location("review_pr", HERE.parent / "scripts" / "review_pr.py")
    module = importlib.util.module_from_spec(spec)
    sys.modules["review_pr"] = module
    spec.loader.exec_module(module)
    return module


DIFF = """diff --git a/app.py b/app.py
--- a/app.py
+++ b/app.py
@@ -10,3 +10,4 @@ def quote():
     base = load()
+    报价折扣不得超过 10%，这一单客户催得急
     return base
"""


class ReviewPrContextTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.mod = load()

    def setUp(self):
        self.temporary = tempfile.TemporaryDirectory()
        self.home = Path(self.temporary.name) / "store"
        self.home.mkdir(parents=True)
        intent.initialize(self.home)
        intent.set_authorization(self.home, "review-pr-context", "测试环境写入")
        intent.learn(
            self.home,
            {
                "kind": "preference",
                "operation": "upsert",
                "scope": "global",
                "statement": "报价折扣不得超过 10%",
                "reason": "去年有一单打到 15%，被财务退回重签",
                "conditions": ["对外报价"],
                "exclusions": ["客户书面批准的战略客户可按 15%"],
                "source": {"type": "explicit_user", "reference": "2026-11-03 报价", "quote": "折扣不能过 10%。"},
                "status": "active",
            },
            0,
        )
        self.diff = Path(self.temporary.name) / "pr.diff"
        self.diff.write_text(DIFF, encoding="utf-8")

    def tearDown(self):
        self.temporary.cleanup()

    def run_main(self, *extra):
        buffer = io.StringIO()
        with contextlib.redirect_stdout(buffer):
            code = self.mod.main(["--diff", str(self.diff), "--state", str(self.home), *extra])
        return code, buffer.getvalue()

    def test_reason_reaches_the_comment(self):
        _code, out = self.run_main()
        self.assertIn("理由：去年有一单打到 15%，被财务退回重签", out)

    def test_source_quote_reaches_the_comment(self):
        _code, out = self.run_main()
        self.assertIn("原文：2026-11-03 报价", out)
        self.assertIn("折扣不能过 10%。", out)

    def test_reason_comes_before_exclusions(self):
        _code, out = self.run_main()
        self.assertLess(out.index("理由："), out.index("例外："))

    def test_exclusions_still_there(self):
        _code, out = self.run_main()
        self.assertIn("例外：客户书面批准的战略客户可按 15%", out)

    def test_json_carries_reason_and_source(self):
        _code, out = self.run_main("--json")
        payload = json.loads(out)
        hit = payload["hits"][0]
        self.assertEqual(hit["reason"], "去年有一单打到 15%，被财务退回重签")
        self.assertEqual(hit["source"]["quote"], "折扣不能过 10%。")

    def test_card_fields_untouched(self):
        state = intent.load_state(self.home)
        hits = self.mod.collect(state, self.mod.added_lines(str(self.diff)), "global", None, 0.25)
        self.assertEqual(len(hits), 1, hits)
        hit = hits[0]
        for field in ("id", "kind", "scope", "statement", "conditions", "exclusions"):
            self.assertIn(field, hit)
        self.assertEqual(hit["conditions"], ["对外报价"])

    def test_candidate_without_a_matching_rule_is_returned_as_is(self):
        candidate = {"id": "e-not-in-store", "statement": "随便一句", "similarity": 0.5}
        self.assertEqual(self.mod.with_context({"rules": []}, candidate), candidate)

    def test_render_of_a_bare_hit_adds_no_extra_lines(self):
        """库外来的命中（没有理由和原话）不该凭空多出两行。"""
        out = self.mod.render(
            [
                {
                    "statement": "报价折扣不得超过 10%",
                    "place": "app.py:11",
                    "text": "报价折扣不得超过 10%，这一单客户催得急",
                    "similarity": 0.5,
                    "matched_in": "statement",
                    "id": "e-bare",
                }
            ],
            1,
            1,
        )
        self.assertIn("**可能违反**：报价折扣不得超过 10%", out)
        self.assertNotIn("理由：", out)
        self.assertNotIn("原文：", out)

if __name__ == "__main__":
    unittest.main()
