import re
import unittest
from pathlib import Path

REPO_ROOT = Path(__file__).resolve().parents[1]

COLLABORATOR_SPECS = {
    "claude-collaborator": {
        "sibling": "agy-collaborator",
        "lead": "Antigravity",
        "cli": "claude",
        "session_flag": "-r <session_id>",
        "required_bash_flags": (
            "--settings",
            "--output-format json",
            "--permission-prompts none",
        ),
        "forbidden_bash_tokens": (
            "agy ",
            "run_in_background",
            "dangerouslyDisableSandbox",
        ),
        "forbidden_doc_tokens": (
            "dangerouslyDisableSandbox",
            "conversation_id",
            "denied_actions",
            "finished_reason",
            "AGY_ERROR",
        ),
        "class_b_tokens": {
            "最小化提权范围": ("BypassSandbox: true",),
            "后台异步执行": ("WaitMsBeforeAsync: 500",),
            "超时保护": ("NotificationTimeoutSeconds",),
            "Prompt 安全传递": ("</dev/null", "stdin 重定向"),
            "完整失败判定": (
                "session_id",
                "is_error",
                "subtype",
                "terminal_reason",
                "permission_denials",
                "result",
            ),
            "续接重传 per-process 参数": ("-r <session_id>", "--settings"),
        },
    },
    "agy-collaborator": {
        "sibling": "claude-collaborator",
        "lead": "Claude",
        "cli": "agy",
        "session_flag": "-r <conversation_id>",
        "required_bash_flags": (
            "--output-format json",
            "--print-timeout",
        ),
        "forbidden_bash_tokens": (
            "claude -p",
            "BypassSandbox",
            "agent-configs/cc",
        ),
        "forbidden_doc_tokens": (
            "BypassSandbox",
            "permission_denials",
            "terminal_reason",
            "agent-configs/cc",
            "WaitMsBeforeAsync",
        ),
        "class_b_tokens": {
            "最小化提权范围": ("dangerouslyDisableSandbox: true",),
            "后台异步执行": ("run_in_background: true",),
            "超时保护": ("--print-timeout", "exit `3`"),
            "Prompt 安全传递": ("heredoc",),
            "完整失败判定": (
                "conversation_id",
                "status",
                "response",
                "denied_actions",
                "finished_reason",
            ),
            "续接重传 per-process 参数": ("-r <conversation_id>", "--settings"),
        },
    },
}

SHARED_CLASS_A_INVARIANTS = (
    # 多轮交锋与去模板化汇报
    "幕后多轮交锋 → 收敛共识 → 确认后再执行",
    "第 1 轮（独立发散，去锚定）",
    "第 2~N 轮（针对性交锋）",
    "收敛终止条件",
    "常规建议 **2~3 轮**，复杂架构最多 **4 轮**",
    "不要原样转发大段原文，也不要强行套用“A 观点 / B 评审 / 汇总”的固定三段式",
    "先定方案再执行",
    # 失败处理、重试与自包含
    "一次性补齐",
    "禁止逐条试错反复重跑",
    "最多自动重试 **1~2 次**",
    "git reset --hard && git clean -fd",
    "Prompt 必须自包含",
    # 多实例并行与 Git Worktree 生命周期
    "建议并发数 **2~4 个**",
    "禁止用 `--continue`",
    "不要把 worktree 放在 `/tmp` 下",
    "BASE=$(git rev-parse HEAD)",
    "git worktree add",
    "git worktree remove",
    "git branch -d",
    # 不盲信验收与改动核验三件套
    "绝不盲信子代理的口头“已完成”",
    "git status --porcelain=v1",
    'git diff "$BASE"',
    "git ls-files --others --exclude-standard",
    "git status --porcelain",
)

SHARED_CLASS_B_CONCEPTS = (
    "最小化提权范围",
    "含特殊字符或多行 Prompt 安全传递",
    "切勿混用模板",
    "完全相反",
    "--output-format json",
    "完整失败判定",
    "续接必须重传 per-process 参数",
    "续接边界",
    "跨目录访问提前声明 `--add-dir`",
    "写模式下 `--add-dir` 会同步扩大可写面",
    "--dangerously-skip-permissions",
    "git push",
    "git reset --hard",
    "git clean",
)

REQUIRED_MODE_HEADINGS = (
    "### 1. 调研 & 架构思路 / Second Opinion（只读，高自主）",
    "### 2. 独立 Code Review（只读，对抗审查）",
    "### 3. 大范围重构 / 批量实现（允许改文件与自主跑测试）",
)

REQUIRED_WORKTREE_STEPS = (
    "1. **检查基线并创建隔离工作区（沙箱内执行）**",
    "2. **并行派发执行**",
    "3. **逐个验收、提交与合并（沙箱内执行）**",
    "4. **清理现场（沙箱内执行）**",
)


def read(path):
    return path.read_text(encoding="utf-8")


def parse_frontmatter(text):
    match = re.match(r"^---\n([\s\S]*?)\n---\n", text)
    if match is None:
        raise AssertionError("missing YAML frontmatter")
    return match.group(1)


def bash_blocks(text):
    return re.findall(r"```bash\n([\s\S]*?)```", text)


def section(text, heading):
    level = len(heading) - len(heading.lstrip("#"))
    match = re.search(
        rf"^{re.escape(heading)}[^\n]*\n(?P<body>[\s\S]*?)(?=^#{{1,{level}}} |\Z)",
        text,
        flags=re.MULTILINE,
    )
    if match is None:
        raise AssertionError(f"missing section: {heading}")
    return match.group("body")


class CollaboratorSkillContractTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.skills = {
            name: read(REPO_ROOT / name / "SKILL.md")
            for name in COLLABORATOR_SPECS
        }
        cls.readme = read(REPO_ROOT / "README.md")

    def _sync_hint(self, name, detail):
        sibling = COLLABORATOR_SPECS[name]["sibling"]
        return (
            f"{name}/SKILL.md 缺少 {detail}。"
            f"如果这是有意的宿主差异，请更新 tests/test_collaborator_contract.py；"
            f"否则请与 {sibling}/SKILL.md 保持同步。"
        )

    def test_frontmatter_and_mirror_reminder(self):
        for name, spec in COLLABORATOR_SPECS.items():
            text = self.skills[name]
            fm = parse_frontmatter(text)
            with self.subTest(skill=name):
                self.assertRegex(
                    fm,
                    re.compile(rf"^name:\s*{re.escape(name)}\s*$", re.MULTILINE),
                    "frontmatter name 必须与目录名一致",
                )
                self.assertIn(spec["cli"], fm, "frontmatter description 应提及本宿主调用的 CLI")
                self.assertIn(spec["lead"], fm, "frontmatter description 应提及主控角色")
                self.assertIn(
                    f"{spec['sibling']}/SKILL.md",
                    text,
                    "应保留指向镜像 skill 的维护提示注释",
                )
                self.assertIn(
                    "tests/test_collaborator_contract.py",
                    text,
                    "应保留指向契约测试的维护提示注释",
                )

    def test_section_and_runbook_structure_parity(self):
        for name, spec in COLLABORATOR_SPECS.items():
            text = self.skills[name]
            cli = spec["cli"]
            lead = spec["lead"]
            with self.subTest(skill=name):
                expected_h2 = (
                    "## 角色分工",
                    "## 调用硬规则（必须遵守）",
                    "## 三种调用模式",
                    "## 失败处理、派活与续接规范",
                    f"## 多 `{cli}` 并行协作规范",
                    f"## {lead} 的综合与验收规范（必须遵守）",
                )
                for heading in expected_h2:
                    section(text, heading)

                modes_body = section(text, "## 三种调用模式")
                for heading in REQUIRED_MODE_HEADINGS:
                    self.assertIn(heading, modes_body, self._sync_hint(name, f"调用模式小节 {heading!r}"))

                parallel_body = section(text, f"## 多 `{cli}` 并行协作规范")
                self.assertIn(
                    "### 1. 并行只读（多视角调研 / 多维度 Review）",
                    parallel_body,
                    self._sync_hint(name, "并行只读小节"),
                )
                self.assertIn(
                    "### 2. 并行改代码（Git Worktree 工作树与分支隔离）",
                    parallel_body,
                    self._sync_hint(name, "并行改代码小节"),
                )
                for step in REQUIRED_WORKTREE_STEPS:
                    self.assertIn(step, parallel_body, self._sync_hint(name, f"Worktree 步骤 {step!r}"))

                verify_body = section(text, f"## {lead} 的综合与验收规范（必须遵守）")
                self.assertIn(
                    f"### 当 `{cli}` 参与调研、方案设计、头脑风暴或 Review 时（多轮交锋收敛）",
                    verify_body,
                    self._sync_hint(name, "多轮交锋收敛小节"),
                )
                self.assertIn(
                    f"### 当 `{cli}` 执行了代码修改时",
                    verify_body,
                    self._sync_hint(name, "代码修改验收小节"),
                )

    def test_shared_class_a_policy_invariants(self):
        for name in COLLABORATOR_SPECS:
            text = self.skills[name]
            for phrase in SHARED_CLASS_A_INVARIANTS:
                with self.subTest(skill=name, phrase=phrase):
                    self.assertIn(
                        phrase,
                        text,
                        self._sync_hint(name, f"共享 A 类不变量 {phrase!r}"),
                    )

    def test_class_b_concept_parity(self):
        for name, spec in COLLABORATOR_SPECS.items():
            text = self.skills[name]
            for concept in SHARED_CLASS_B_CONCEPTS:
                with self.subTest(skill=name, concept=concept):
                    self.assertIn(
                        concept,
                        text,
                        self._sync_hint(name, f"共享 B 类概念 {concept!r}"),
                    )
            for concept, tokens in spec["class_b_tokens"].items():
                for token in tokens:
                    with self.subTest(skill=name, concept=concept, token=token):
                        self.assertIn(
                            token,
                            text,
                            f"{name}/SKILL.md 在 {concept} 规范中缺少宿主特定标记 {token!r}",
                        )

    def test_host_command_templates_do_not_leak(self):
        for name, spec in COLLABORATOR_SPECS.items():
            text = self.skills[name]
            cli = spec["cli"]
            blocks = bash_blocks(text)
            cli_blocks = [
                block for block in blocks
                if re.search(rf"(?:^|\s|&&\s*){re.escape(cli)}\s", block, re.MULTILINE)
            ]
            with self.subTest(skill=name):
                self.assertGreaterEqual(
                    len(cli_blocks),
                    4,
                    f"{name}/SKILL.md 应至少包含 3 个调用模式 + 1 个并行派发 bash 模板",
                )
                for block in blocks:
                    for forbidden in spec["forbidden_bash_tokens"]:
                        self.assertNotIn(
                            forbidden,
                            block,
                            f"{name}/SKILL.md 的 bash 模板串入了另一宿主的标记 {forbidden!r}",
                        )
                for block in cli_blocks:
                    for flag in spec["required_bash_flags"]:
                        self.assertIn(
                            flag,
                            block,
                            f"{name}/SKILL.md 的 `{cli}` 命令模板缺少必带参数 {flag!r}",
                        )
                for forbidden in spec["forbidden_doc_tokens"]:
                    self.assertNotIn(
                        forbidden,
                        text,
                        f"{name}/SKILL.md 正文串入了另一宿主的专有字段/参数 {forbidden!r}",
                    )

    def test_instructions_stay_bounded(self):
        for name, text in self.skills.items():
            with self.subTest(skill=name):
                self.assertLessEqual(
                    len(text),
                    18000,
                    f"{name}/SKILL.md 超过 18k 字符预算，请精简或重新评估拆分边界",
                )

    def test_readme_lists_all_skills_and_links_exist(self):
        skills_section = section(self.readme, "## 有哪些 skills")
        listed_links = re.findall(r"\[([^\]]+)\]\(([^)]+)\)", skills_section)
        listed_names = {label for label, _ in listed_links}
        disk_skills = {path.parent.name for path in REPO_ROOT.glob("*/SKILL.md")}

        self.assertEqual(
            listed_names,
            disk_skills,
            "README.md 的“有哪些 skills”列表与仓库中的 */SKILL.md 目录不一致",
        )
        for label, rel_target in listed_links:
            target_path = REPO_ROOT / rel_target
            with self.subTest(skill=label, target=rel_target):
                self.assertTrue(
                    target_path.is_file(),
                    f"README.md 中 {label} 的链接目标不存在：{rel_target}",
                )


if __name__ == "__main__":
    unittest.main()
