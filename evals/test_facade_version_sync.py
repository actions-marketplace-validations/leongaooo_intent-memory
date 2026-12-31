"""门面上写死的版本号，必须跟仓库走的那一版一致。

`pyproject.toml` 的 `version` 是唯一真源：`test_action_manifest` 用它卡
`server.json`、`docs/llms.txt` 与文档里的 `@vX.Y.Z` 钉法，`test_site_links`
卡 `llms.txt` 的 `- Version:` 行。剩下两处没有守卫——

- `docs/facts.json` 的 `version` 与 action 那条 `pin`（给机器读的事实卡）
- `docs/index.html` 的 `softwareVersion` 与页脚那句 `· vX.Y.Z`

它们不会被任何测试读到，只能靠人记得手改；一漏，站上就长期挂着一个
过期的版本号，比 README 里写错更难发现。这里把这两处也钉到同一个真源上，
发版时少一个「记得改」。
"""

import json
import re
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
DOCS = ROOT / "docs"


def current_version():
    text = (ROOT / "pyproject.toml").read_text(encoding="utf-8")
    found = re.search(r'^version = "([^"]+)"', text, re.M)
    return found.group(1)


class FacadeVersionTest(unittest.TestCase):
    def setUp(self):
        self.version = current_version()

    def test_facts_json_version_matches_pyproject(self):
        facts = json.loads((DOCS / "facts.json").read_text(encoding="utf-8"))
        self.assertEqual(
            facts["version"],
            self.version,
            f"docs/facts.json 写着 {facts['version']}，仓库是 {self.version}",
        )

    def test_facts_json_pin_matches_pyproject(self):
        facts = json.loads((DOCS / "facts.json").read_text(encoding="utf-8"))
        pin = facts["github_action"]["pin"]
        found = re.search(r"@v(\d+\.\d+\.\d+)", pin)
        self.assertIsNotNone(found, f"facts.json 的 github_action.pin 里没找到 @vX.Y.Z：{pin}")
        self.assertEqual(
            found.group(1),
            self.version,
            f"facts.json 让人钉 @v{found.group(1)}，仓库是 {self.version}",
        )

    def test_index_html_declares_the_current_version(self):
        html = (DOCS / "index.html").read_text(encoding="utf-8")
        declared = re.search(r'"softwareVersion":\s*"([^"]+)"', html)
        self.assertIsNotNone(declared, "docs/index.html 缺少 softwareVersion")
        self.assertEqual(
            declared.group(1),
            self.version,
            f"index.html 的 softwareVersion 是 {declared.group(1)}，仓库是 {self.version}",
        )
        self.assertIn(
            f"· v{self.version}",
            html,
            f"index.html 页脚没写 v{self.version}（发版时漏改页脚）",
        )


if __name__ == "__main__":
    unittest.main()
