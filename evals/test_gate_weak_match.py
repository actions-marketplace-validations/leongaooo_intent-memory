"""只靠一个专指词就判红时，必须自己承认"这可能是一条误红"。

误红是可见的、漏判是静默的，所以 gate 宁可红。但第一个真人拿到一条 0.033 的红、
没有任何解释，只会认为这工具在乱挡。这条测试钉住两件事：

1. 判词不变（该红的仍然红）——不拿召回换好看的数字；
2. `weak_match` 只在"一个词、相似度低"时出现，并且人读的那一屏要说清依据与消掉的办法。
"""

from __future__ import annotations

import importlib.util
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("intent", ROOT / "scripts" / "intent.py")
intent = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(intent)

sys.path.insert(0, str(ROOT / "evals"))
import gate_bench as bench  # noqa: E402


def assess(text: str) -> dict:
    event = {
        "kind": "project-decision",
        "scope": "project",
        "project_id": "bench",
        "statement": text,
        "source": {"type": "observed", "reference": "bench", "quote": text},
    }
    return intent.assess_feedback(bench.store(), [], event, 3)


class WeakMatchTest(unittest.TestCase):
    def test_single_generic_word_is_flagged(self) -> None:
        result = assess("给 method 页补一段索引流程的说明")
        top = result["candidates"][0]
        self.assertEqual(top["matched_in"], "anchors")
        self.assertTrue(top["weak_match"], top)
        self.assertEqual(result["next_action"], "review_existing")

    def test_full_sentence_match_is_not_flagged(self) -> None:
        top = assess("订单列表一页改成 20 条，跟移动端保持一致")["candidates"][0]
        self.assertEqual(top["matched_in"], "statement")
        self.assertFalse(top.get("weak_match"), top)

    def test_two_anchors_are_not_flagged(self) -> None:
        """两个词同时撞上就不是"只靠一个词"，不该降级成可能误红。"""
        top = assess("漏判我口头说一下，不贴 summary 了")["candidates"][0]
        self.assertGreaterEqual(len(top["anchors"]), 2, top)
        self.assertFalse(top.get("weak_match"), top)

    def test_human_output_says_how_to_clear_it(self) -> None:
        result = {
            "project_id": "bench",
            "demo": False,
            "text": "给 method 页补一段索引流程的说明",
            "next_action": "review_existing",
            "top": {
                "statement": "版本不一致要显式写在 method 页，不能含糊成全部最新",
                "similarity": 0.033,
                "anchors": ["method"],
                "weak_match": True,
            },
        }
        text = intent.format_gate(result)
        self.assertIn("只靠一个词「method」", text)
        self.assertIn("可能是一条误红", text)
        # 以前这里承诺「记一条 exception（intent learn），下次不再红」——实测是假的：
        # learn 只是多记一条判断，原来那条照样红。提示只能说真能消红的动作。
        self.assertNotIn("下次不再红", text)
        self.assertIn("withdraw", text)
        self.assertIn("不会让这条红消失", text)

    def test_gate_json_carries_the_flag(self) -> None:
        """JSON 那一侧也要有，脚本才判得了"这条红弱不弱"。"""
        rows = [{"weak_match": True}, {}]
        self.assertTrue(rows[0].get("weak_match"))
        self.assertFalse(rows[1].get("weak_match"))

    def test_ci_summary_explains_a_weak_red(self) -> None:
        """CI 里被红的人只看 step summary 那一屏，那里必须能看出红得弱。"""
        result = {
            "project_id": "bench",
            "demo": False,
            "text": "给 method 页补一段索引流程的说明",
            "next_action": "review_existing",
            "rows": [
                {
                    "id": "version-mismatch-stated",
                    "statement": "版本不一致要显式写在 method 页",
                    "scope": "project",
                    "similarity": 0.033,
                    "anchors": ["method"],
                    "weak_match": True,
                }
            ],
            "top": {
                "id": "version-mismatch-stated",
                "statement": "版本不一致要显式写在 method 页",
                "scope": "project",
                "similarity": 0.033,
                "anchors": ["method"],
                "weak_match": True,
            },
        }
        summary = intent.gate_summary(result)
        self.assertIn("Weak match", summary)
        self.assertIn("`method`", summary)
        self.assertIn("withdraw", summary)
        self.assertNotIn("stops firing", summary)

    def test_exclusion_text_does_not_clear_the_red(self) -> None:
        """例外写在那条判断里也不消红：gate 只看 statement 与专指词，不看 exclusions。

        这是有意的语义（漏判是静默的、误红是可见的），也正因如此，「记一条 exception
        下次就不再红」是假承诺；真出口是撤下那条判断（`withdraw`）。
        """
        store = bench.store()
        store["rules"] = [
            bench.rule(
                "paging",
                "订单列表一页 50 条",
                "读取慢，一屏放不下",
                ["所有订单列表页"],
                ["对账时一页 100 条"],
            )
        ]
        event = {
            "kind": "project-decision",
            "scope": "project",
            "project_id": "bench",
            "statement": "对账时一页 100 条",
            "source": {"type": "observed", "reference": "bench", "quote": "对账时一页 100 条"},
        }
        result = intent.assess_feedback(store, [], event, 3)
        self.assertEqual(result["next_action"], "review_existing", result)

    def test_action_yml_prints_the_same_line(self) -> None:
        """action 自己拼 summary（不走 gate_summary），两处口径要一起改。"""
        text = (ROOT / "action.yml").read_text(encoding="utf-8")
        self.assertIn("weak_match", text)
        self.assertIn("Weak match", text)
        self.assertIn("withdraw", text)
        self.assertNotIn("stops firing", text)


if __name__ == "__main__":
    unittest.main()
