---
name: agy-collaborator
description: Collaborate with the local Antigravity CLI (`agy`) as a sub-agent while Claude acts as the lead architect. Use when the user wants to consult `agy` for ideas/second opinions, run broad codebase research, perform independent code reviews, or delegate large-scale refactors to `agy` and have Claude synthesize and verify the results.
---

# Antigravity (`agy`) Sub-Agent Collaboration

<!-- 镜像维护提示：修改通用协作、重试、并行 Worktree、多轮交锋或验收策略时，请同步检查 claude-collaborator/SKILL.md 与 tests/test_collaborator_contract.py -->

## 角色分工

- **Claude（主控 / 架构师）**：负责需求拆解、与 `agy` 来回交锋打磨共识方案、向用户确认最终方案与执行分工，并对所有代码改动做最终验收。
- **Antigravity / `agy`（协作者 / 子代理）**：负责大范围调研、提供独立视角与替代方案、参与多轮方案辩论与对抗式 Code Review，以及在方案确认后执行边界清晰的大规模重构。

## 调用硬规则（必须遵守）

1. **一律后台执行、最小化提权与超时对齐**：
   - 无论单任务还是多实例并行，Claude 通过 Bash 工具调用 `agy` 时**一律设置 `run_in_background: true`**，避免阻塞主会话或触发默认短超时；多实例并行时拆成多条独立的后台 Bash 调用；
   - **最小化提权范围**：`agy` 需要访问网络、本地端口及 `~/.gemini/` 等路径；若宿主 Bash 沙箱拦截 `agy`，仅对 `agy` 调用本身启用 `dangerouslyDisableSandbox: true`，`git worktree` 创建、`git diff` 审查、跑测试等本地步骤留在默认沙箱内拆分执行；
   - **宿主超时对齐**：确保宿主 Bash `timeout` 大于 `agy` 的 `--print-timeout` 并留出余量（例如宿主上限为 10m 时，`--print-timeout` 设为 `8m`），保证超时由 `agy` 干净退出（exit code `3`）而非被宿主强杀截断 JSON。
2. **参数顺序硬规则、同名参数区分与 Prompt 安全传递**：
   - `-p` 会把紧跟其后的参数当作 prompt，因此**必须把 `-p "<prompt>"` 放在所有其他参数之后**（否则 `--mode` 等参数会被误当成 prompt 报错）。注意此顺序与 `claude`（`-p` 在最前、prompt 放 `--` 之后）完全相反；同时 `agy` 的 `--settings` 是内联权限 JSON，与 `claude` 的渠道配置文件路径语义不同，切勿混用模板；
   - **含特殊字符或多行 Prompt 安全传递**：若动态 prompt 包含双引号 `"`、`$()`、反引号或换行，禁止直接拼进双引号，应先用单引号 heredoc（`cat > "$PROMPT_FILE" <<'EOF'`）写入临时文件，再通过 `-p "$(cat "$PROMPT_FILE")"` 传入。
3. **统一规范前缀与 JSON 输出**：
   - 三种模式默认都在调用前执行 `cd "$(pwd -P)"`（消除符号链接路径问题），并带上 `--output-format json`，以便统一解析 `conversation_id`、`status`、`response`、`denied_actions` 与 `finished_reason`（超时退出码为 `3`，stderr 可能含 `AGY_ERROR`）。
4. **Headless 权限策略（宽放行 + 隔离兜底）**：`agy` 在非交互（`-p`）模式下无法弹窗审批，默认会自动拒绝（auto-deny）所有需要审批的操作。为避免用窄白名单限制 `agy` 的自主能力，统一采用**宽放行 + 关键黑名单（`Deny > Ask > Allow`）+ `--sandbox` / `git worktree` 隔离**：
   - **调研 / Code Review**：放开 `read_file(*)` 和 `command(*)`，搭配 `--sandbox` 并用 `deny` 拦住 `write_file(*)` 与 `git push` / `git reset` / `git clean` 等破坏性操作（注意 `command(*)` 放行是高自主权衡，并非绝对只读沙箱，运行后需执行 `git status --porcelain` 核验）；
   - **大范围重构**：在独立 `git worktree`（或干净分支）中放开自主改文件与跑测试/构建权限，拦住 `git push` / `git reset --hard` / `git clean` 等不可逆操作；在隔离 worktree 内如遇复杂工具链/MCP 权限拦截，允许作为逃生舱改用 `--dangerously-skip-permissions`（如需联网或绕过沙箱限制时可去掉 `--sandbox`），最终由 Claude 通过 `git diff` 和测试做验收把关；
   - **版本兼容性提示**：首次在新环境使用时，建议先运行 `agy --version` 与 `agy --help` 确认目标版本对 `--settings` 内联 JSON、`--mode auto` 及 `command(git push)` 参数匹配语法的实际支持情况（若 `command(git push)` 不拦带参数子命令，需按该版本语法改为通配/正则规则）。
5. **跨目录访问提前声明 `--add-dir`**：任务需要读取当前工作区之外的文件或目录（如其他仓库、历史记录目录）时，**必须在首次调用时加上 `--add-dir <目录绝对路径>`**（路径含空格需加引号，可多次重复），避免触发 `read_file` auto-deny 后再补救重跑。注意在写模式下 `--add-dir` 会同步扩大可写面，慎用。

## 三种调用模式

### 1. 调研 & 架构思路 / Second Opinion（只读，高自主）

**适用场景**：陌生代码库扫荡、技术方案选型、写代码前听取独立思路和潜在风险。

```bash
cd "$(pwd -P)" && agy --mode plan --sandbox --effort high --output-format json --print-timeout 5m \
  --settings '{"permissions":{"allow":["read_file(*)","command(*)"],"deny":["write_file(*)","command(git push)","command(git reset)","command(git clean)"]}}' \
  -p "<自包含的任务说明：背景、相关文件路径、需要回答的问题，请给出 2-3 种可行思路、各自利弊和潜在风险>"
```

> 如需读取工作区之外的目录，在 `-p` 之前追加 `--add-dir /abs/path/to/dir`（可重复多次）。若调研需要访问网络（如查外部文档或 `gh`），去掉 `--sandbox`（注意同时失去终端沙箱约束，完成后务必核验工作区状态）。

### 2. 独立 Code Review（只读，对抗审查）

**适用场景**：核心改动完成后、重构验收前，让 `agy` 挑刺找逻辑漏洞与设计隐患。

```bash
cd "$(pwd -P)" && agy --mode plan --sandbox --effort high --output-format json --print-timeout 5m \
  --settings '{"permissions":{"allow":["read_file(*)","command(*)"],"deny":["write_file(*)","command(git push)","command(git reset)","command(git clean)"]}}' \
  -p "请审查当前仓库的 git diff HEAD 与未跟踪文件（git status --porcelain），或指定文件 <paths>，从边界条件、并发/状态安全、性能、可维护性角度做严格 Code Review，按严重程度分级列出问题（附具体文件与行号证据）并给出修改建议。"
```

### 3. 大范围重构 / 批量实现（允许改文件与自主跑测试）

**适用场景**：方案已由 Claude 拍板确认，涉及多文件迁移、大范围重构或机械性批量改造（建议在独立 `git worktree` 中执行）。

```bash
cd "$(pwd -P)" && agy --mode auto --sandbox --output-format json --print-timeout 8m \
  --settings '{"permissions":{"allow":["read_file(*)","write_file(*)","command(*)"],"deny":["command(git push)","command(git reset --hard)","command(git clean)"]}}' \
  -p "<明确的重构目标、允许修改的文件范围、必须遵守的约束与验证要求；不要自行 commit（或明确要求提交到当前临时分支）；完成后列出所有修改的文件、核心改动及测试结果>"
```

> - 在隔离的 `git worktree` 内，如遇复杂工具链/MCP/环境命令仍触发权限拦截，可作为逃生舱改用 `--dangerously-skip-permissions` 替代 `--settings`（必要时去掉 `--sandbox`），由 Claude 在合并前通过 `git diff` 和测试兜底验收；
> - 若只想让 `agy` 改文件、不跑任何命令，改为 `--mode accept-edits`，并在 `--settings` 中移除 `command(*)`、将 `command(*)` 加入 `deny`。

## 失败处理、派活与续接规范

1. **完整失败判定、一次性补齐与重试上限**：
   - 无论哪种模式，只要出现 **非零退出码（exit `3` 表示 `--print-timeout` 超时） / 输出无法解析为合法 JSON / `status` 非 `"SUCCESS"` / `denied_actions` 非空 / `response` 为空 / `finished_reason` 非空（如 `print_timeout`、`interrupted`、`error`）**，即视为**执行未完成**（不要仅看退出码或 `status: SUCCESS`）。
   - Claude 必须先检查 `denied_actions`、`finished_reason` 与 stderr 中的 `AGY_ERROR`，**一次性补齐**所有缺失的 `--add-dir`、放宽沙箱/权限参数（或修正符号链接路径为 `pwd -P`）后再重试，**禁止逐条试错反复重跑**。
   - **重试上限与现场重置**：同一任务最多自动重试 **1~2 次**，仍失败则停止并向用户汇报原因（保留 `conversation_id` 便于排查）；代码修改类任务重试前，先在对应 worktree 中执行 `git reset --hard && git clean -fd` 清理半成品，避免脏改动叠加。
2. **Prompt 必须自包含**：`agy` 非交互模式默认启动独立会话，不会看到 Claude 的聊天历史。下发任务时务必写清目标、关键文件路径、约束条件和期望输出格式。
3. **多轮追问与 `-r` 续接边界**：
   - **快捷续接最近一次会话**：加 `--continue`（仅限单任务串行场景，且须重传完整参数）；
   - **精确续接指定会话（推荐）**：用首轮 JSON 返回的 `conversation_id`，通过 `-r <conversation_id>` 续接；
   - **续接必须重传 per-process 参数**：无论 `--continue` 还是 `-r`，都应重新带上本轮所需的 `--mode`、`--settings`、`--sandbox`、`--add-dir`、`--print-timeout` 与 `--output-format json`（`agy` 续接可能不会自动恢复模式或跨目录权限）；
   - **续接边界**：`-r` / `--resume` **仅适用于续接同项目下由本机 `agy` CLI 创建的会话**。如果找不到目标会话（如跨项目或非 CLI 交互式会话），**不要反复重试 `-r`**，应直接开新会话，将必要背景摘要或记录文件路径（配合 `--add-dir`）写入自包含的 prompt。
4. **超时保护**：重型任务务必带上 `--print-timeout`（如 `5m` / `8m`），且保证小于宿主 Bash `timeout`（留出余量），避免被宿主强杀截断输出；若返回 exit `3` 或 `finished_reason: "print_timeout"`，可拆分任务或调大超时后重试。

## 多 `agy` 并行协作规范

遇到可拆分的调研、多视角 Review 或多模块重构时，Claude 应同时发起多条独立的后台 Bash 调用（`run_in_background: true`）并行执行多个 `agy`（建议并发数 **2~4 个**，避免触发 API 限流）。

### 1. 并行只读（多视角调研 / 多维度 Review）

- 直接在当前目录并行启动多个带只读宽放行模板的 `agy --mode plan --sandbox`（例如：实例 A 审架构设计、实例 B 查边界 Bug 与性能、实例 C 调研外部模块）。
- **精准续接**：多实例并行时，**禁止用 `--continue`**（容易串到最后结束的会话）；必须记录各实例 JSON 返回的 `conversation_id`，后续用 `-r <conversation_id>` 分别追问。

### 2. 并行改代码（Git Worktree 工作树与分支隔离）

多个 `agy` 同时修改代码时，**默认使用 `git worktree` 做工作树与分支隔离**，防止互相覆盖文件（注意：`git worktree` 共享 `.git` 目录，属于文件与分支隔离，而非安全沙箱）：

1. **检查基线并创建隔离工作区（沙箱内执行）**：
   - 先运行 `git status --porcelain` 确认主工作区干净；若存在未提交改动，先 commit 或 stash（`git worktree add` 默认基于 `HEAD`，不会包含主工作区未提交内容）；
   - 记录基线提交 `BASE=$(git rev-parse HEAD)`，为每个子任务建独立 worktree 和临时分支。**不要把 worktree 放在 `/tmp` 下**（macOS 上 `/tmp` 是指向 `/private/tmp` 的符号链接，从含符号链接的路径启动 `agy` 会导致写文件被静默拒绝），优先放在仓库同级真实目录下，并记录各自的物理绝对路径（`pwd -P`）：
   ```bash
   BASE=$(git rev-parse HEAD)
   git worktree add ../wt-agy-1 -b agy/task-1 "$BASE"
   git worktree add ../wt-agy-2 -b agy/task-2 "$BASE"
   ```
2. **并行派发执行**：分别切入对应 worktree 的物理绝对路径后启动 `agy`（默认沿用 `--mode auto --sandbox --settings ...` 权限模板，仅在工具链/MCP 拦截时按逃生舱流程开启 `--dangerously-skip-permissions`），并在 Prompt 中明确各自负责的范围及是否允许 commit（建议默认不 commit，由主控验收后统一提交）。拆成多条独立的 Bash 工具调用，每条均设置 `run_in_background: true`：
   ```bash
   # 作为两条独立的后台 Bash 调用（均设置 run_in_background: true）
   cd /abs/path/to/wt-agy-1 && agy --mode auto --sandbox --output-format json --print-timeout 8m --settings '{"permissions":{"allow":["read_file(*)","write_file(*)","command(*)"],"deny":["command(git push)","command(git reset --hard)","command(git clean)"]}}' -p "<任务 1 描述与约束>"
   cd /abs/path/to/wt-agy-2 && agy --mode auto --sandbox --output-format json --print-timeout 8m --settings '{"permissions":{"allow":["read_file(*)","write_file(*)","command(*)"],"deny":["command(git push)","command(git reset --hard)","command(git clean)"]}}' -p "<任务 2 描述与约束>"
   ```
3. **逐个验收、提交与合并（沙箱内执行）**：
   - 每个 `agy` 完成后，Claude 先检查 JSON 输出的合法性、`status` / `denied_actions` / `response` / `finished_reason`；
   - 在对应 worktree 中统一用 `git status --porcelain=v1`、`git diff "$BASE"` 与 `git ls-files --others --exclude-standard` 审查全部改动（无论子代理是否 commit 都能完整覆盖），并运行相关测试；
   - 验收通过后，若 worktree 内改动尚未提交，先在该 worktree 内 `git add -A && git commit -m "agy: <task>"`，再由 Claude 在主工作区按顺序 `git merge`（或 `cherry-pick`）各分支并处理潜在冲突，最后跑一遍整体测试。
4. **清理现场（沙箱内执行）**：合并验收无误且确认所有后台任务已结束后，清理临时 worktree 和分支（若使用了 `cherry-pick` 而非 `merge`，删除分支改用 `git branch -D`；仅在确认无需保留改动后对脏 worktree 使用 `--force`）：
   ```bash
   git worktree remove ../wt-agy-1 && git branch -d agy/task-1
   git worktree remove ../wt-agy-2 && git branch -d agy/task-2
   ```

## Claude 的综合与验收规范（必须遵守）

### 当 `agy` 参与调研、方案设计、头脑风暴或 Review 时（多轮交锋收敛）
先确认每轮 JSON 输出合法且 `status` 为 `"SUCCESS"`、`denied_actions` 为空、`response` 非空、`finished_reason` 为空，并在结束后顺手执行 `git status --porcelain` 确认只读任务未通过 `command(*)` 产生意外改动。

不要把这类协作做成“一问一答后机械套固定三段式”的流水账，而应遵循**幕后多轮交锋 → 收敛共识 → 确认后再执行**的闭环：
1. **幕后多轮讨论（交锋收敛）**：
   - **第 1 轮（独立发散，去锚定）**：只给背景、目标与约束，不塞入主控预设答案，让 `agy` 给出独立思路、方案或盲区质疑；
   - **第 2~N 轮（针对性交锋）**：Claude 审视首轮回复后，若发现漏洞、分歧、过度设计或未厘清的边界，**不要直接甩回给用户**，而是带着具体反例、反驳意见或替代设计，通过 `-r <conversation_id>`（重传所需权限与参数；遇会话不可续则携带精简共识摘要开新会话）继续与 `agy` 来回辩论、互相修正；
   - **收敛终止条件**（满足任一即结束讨论，避免死循环与配额浪费）：
     - 双方对最终方案与关键边界达成实质共识（若首轮已高度一致且无盲区，直接收敛，不硬凑轮次）；
     - 技术事实已充分辩明，剩余分歧属于产品偏好或业务取舍，需交由用户拍板；
     - 达到轮数上限（常规建议 **2~3 轮**，复杂架构最多 **4 轮**；追问轮次可按需降为 `--effort medium` 控耗时与配额）。
2. **自然、结论优先的共识汇报（去模板化）**：
   - **不要原样转发大段原文，也不要强行套用“A 观点 / B 评审 / 汇总”的固定三段式**；
   - 以自然语言直接呈现双方打磨收敛后的**最终共识方案**与核心理由，精简交代讨论中**推翻了哪些初始假设、解决了什么关键分歧**；仅在确实存在需用户权衡的取舍时，列出清晰选项供拍板；
   - **先定方案再执行**：待用户确认最终共识方案及执行分工后，再由 Claude 亲自实现或派发 `agy`（模式 3 / Worktree）落地。

### 当 `agy` 执行了代码修改时
绝不盲信子代理的口头“已完成”或仅看退出码 / `status: SUCCESS`。`agy` 返回后，Claude 必须亲自完成以下验收步骤再向用户汇报：
1. **检查执行结果有效性**：检查输出是否为合法 JSON、退出码是否为 `0`（非 `3`），且 `status` 为 `"SUCCESS"`、`denied_actions` 为空、`response` 非空、`finished_reason` 为空；任意一项不满足即视为执行未完成（按失败处理规则在重试上限内清理脏现场并一次性补齐参数后重试）；
2. 运行 `git status --porcelain=v1`、`git diff HEAD`（worktree 场景用 `git diff "$BASE"`）及 `git ls-files --others --exclude-standard` 检查全部改动（含 staged 与 untracked）是否符合预期、有无越界修改；
3. 运行对应的测试、类型检查或构建命令验证结果；
4. 如有问题，由 Claude 直接修正或带具体反馈再次派发 `agy` 修复。
