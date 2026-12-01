---
name: agy-collaborator
description: Collaborate with the local Antigravity CLI (`agy`) as a sub-agent while Claude acts as the lead architect. Use when the user wants to consult `agy` for ideas/second opinions, run broad codebase research, perform independent code reviews, or delegate large-scale refactors to `agy` and have Claude synthesize and verify the results.
---

# Antigravity (`agy`) Sub-Agent Collaboration

## 角色分工

- **Claude（主控 / 架构师）**：负责需求拆解、架构拍板、综合评估 `agy` 的建议，并对所有代码改动做最终验收。
- **Antigravity / `agy`（子代理）**：负责大范围调研、提供独立视角与替代方案、对抗式 Code Review，以及边界清晰的大规模重构。

## 调用硬规则（必须遵守）

1. **一律后台执行**：无论单任务还是多实例并行，Claude 通过 Bash 工具调用 `agy` 时**一律设置 `run_in_background: true`**，避免阻塞主会话或触发 Bash 默认短超时。多实例并行时拆成多条独立的后台 Bash 调用。
2. **参数顺序硬规则**：`-p` 会把紧跟其后的参数当作 prompt，因此**必须把 `-p "<prompt>"` 放在所有其他参数之后**（否则 `--mode` 等参数会被误当成 prompt 报错）。
3. **统一规范前缀与 JSON 输出**：三种模式默认都在调用前执行 `cd "$(pwd -P)"`（消除符号链接路径问题），并带上 `--output-format json`，以便统一解析 `conversation_id`、`response` 与 `denied_actions`。
4. **Headless 权限策略（宽放行 + 隔离兜底）**：`agy` 在非交互（`-p`）模式下无法弹窗审批，默认会自动拒绝（auto-deny）所有需要审批的操作。为避免用窄白名单限制 `agy` 的自主能力，统一采用**宽放行 + 关键黑名单（`Deny > Ask > Allow`）+ `--sandbox` / `git worktree` 隔离**：
   - **调研 / Code Review**：放开 `read_file(*)` 和 `command(*)`，搭配 `--sandbox` 并用 `deny` 拦住 `write_file(*)` 与 `git push` / `git reset` / `git clean` 等破坏性操作；
   - **大范围重构**：在独立 `git worktree`（或干净分支）中放开自主改文件与跑测试/构建权限，拦住 `git push` 等不可逆操作；在隔离 worktree 内允许直接使用 `--dangerously-skip-permissions`（如需联网或绕过沙箱限制时可去掉 `--sandbox`），最终由 Claude 通过 `git diff` 和测试做验收把关。
5. **跨目录访问提前声明 `--add-dir`**：任务需要读取当前工作区之外的文件或目录（如其他仓库、历史记录目录）时，**必须在首次调用时加上 `--add-dir <目录绝对路径>`**（可多次重复），避免触发 `read_file` auto-deny 后再补救重跑。

## 三种调用模式

### 1. 调研 & 架构思路 / Second Opinion（只读，高自主）

**适用场景**：陌生代码库扫荡、技术方案选型、写代码前听取独立思路和潜在风险。

```bash
cd "$(pwd -P)" && agy --mode plan --sandbox --effort high --output-format json --print-timeout 5m \
  --settings '{"permissions":{"allow":["read_file(*)","command(*)"],"deny":["write_file(*)","command(git push)","command(git reset)","command(git clean)"]}}' \
  -p "<自包含的任务说明：背景、相关文件路径、需要回答的问题，请给出 2-3 种可行思路、各自利弊和潜在风险>"
```

> 如需读取工作区之外的目录，在 `-p` 之前追加 `--add-dir /abs/path/to/dir`（可重复多次）。若调研需要访问网络（如查外部文档或 `gh`），去掉 `--sandbox`。

### 2. 独立 Code Review（只读，对抗审查）

**适用场景**：核心改动完成后、重构验收前，让 `agy` 挑刺找逻辑漏洞与设计隐患。

```bash
cd "$(pwd -P)" && agy --mode plan --sandbox --effort high --output-format json --print-timeout 5m \
  --settings '{"permissions":{"allow":["read_file(*)","command(*)"],"deny":["write_file(*)","command(git push)","command(git reset)","command(git clean)"]}}' \
  -p "请审查当前仓库的 git diff（或指定文件 <paths>），从边界条件、并发/状态安全、性能、可维护性角度做严格 Code Review，按严重程度分级列出问题并给出具体修改建议。"
```

### 3. 大范围重构 / 批量实现（允许改文件与自主跑测试）

**适用场景**：方案已由 Claude 拍板确认，涉及多文件迁移、大范围重构或机械性批量改造（建议在独立 `git worktree` 中执行）。

```bash
cd "$(pwd -P)" && agy --mode auto --sandbox --output-format json --print-timeout 10m \
  --settings '{"permissions":{"allow":["read_file(*)","write_file(*)","command(*)"],"deny":["command(git push)","command(git reset --hard)","command(git clean)"]}}' \
  -p "<明确的重构目标、允许修改的文件范围、必须遵守的约束与验证要求；完成后列出所有修改的文件、核心改动及测试结果>"
```

> - 在隔离的 `git worktree` 内，如遇复杂工具链/MCP/环境命令仍触发权限拦截，可直接使用 `--dangerously-skip-permissions` 替代 `--settings`（必要时去掉 `--sandbox`），由 Claude 在合并前通过 `git diff` 和测试兜底验收；
> - 若只想让 `agy` 改文件、不跑任何命令，改为 `--mode accept-edits`。

## 失败处理、派活与续接规范

1. **`denied_actions` 检查与一次性重试**：
   - 无论哪种模式，只要 JSON 返回中 `denied_actions` 非空或 `response` 为空，即视为**执行未完成**（不要仅看退出码或 `status: SUCCESS`）。
   - Claude 必须先检查 `denied_actions` 里的具体 action，**一次性补齐**所有缺失的 `--add-dir`、放宽沙箱/权限参数（或修正符号链接路径为 `pwd -P`）后再重试，**禁止逐条试错反复重跑**。
2. **Prompt 必须自包含**：`agy` 非交互模式默认启动独立会话，不会看到 Claude 的聊天历史。下发任务时务必写清目标、关键文件路径、约束条件和期望输出格式。
3. **多轮追问与 `-r` 续接边界**：
   - **快捷续接最近一次会话**：加 `--continue`（仅限单任务串行场景）；
   - **精确续接指定会话（推荐）**：用首轮 JSON 返回的 `conversation_id`，通过 `-r <conversation_id>` 续接；
   - **续接边界**：`-r` / `--resume` **仅适用于续接同项目下由本机 `agy` CLI 创建的会话**。如果找不到目标会话（如跨项目或非 CLI 交互式会话），**不要反复重试 `-r`**，应直接开新会话，将必要背景摘要或记录文件路径（配合 `--add-dir`）写入自包含的 prompt。
4. **超时保护**：重型任务务必带上 `--print-timeout`（如 `5m` / `10m`），避免无限挂起。

## 多 `agy` 并行协作规范

遇到可拆分的调研、多视角 Review 或多模块重构时，Claude 应同时发起多条独立的后台 Bash 调用（`run_in_background: true`）并行执行多个 `agy`（建议并发数 **2~4 个**，避免触发 API 限流）。

### 1. 并行只读（多视角调研 / 多维度 Review）

- 直接在当前目录并行启动多个带只读宽放行模板的 `agy --mode plan --sandbox`（例如：实例 A 审架构设计、实例 B 查边界 Bug 与性能、实例 C 调研外部模块）。
- **精准续接**：多实例并行时，**禁止用 `--continue`**（容易串到最后结束的会话）；必须记录各实例 JSON 返回的 `conversation_id`，后续用 `-r <conversation_id>` 分别追问。

### 2. 并行改代码（Git Worktree 彻底隔离）

多个 `agy` 同时修改代码时，**默认使用 `git worktree` 做目录与分支隔离**，防止互相覆盖文件：

1. **创建隔离工作区**：为每个子任务建独立 worktree 和临时分支。**不要把 worktree 放在 `/tmp` 下**（macOS 上 `/tmp` 是指向 `/private/tmp` 的符号链接，从含符号链接的路径启动 `agy` 会导致写文件被静默拒绝），优先放在仓库同级真实目录下：
   ```bash
   git worktree add ../wt-agy-1 -b agy/task-1
   git worktree add ../wt-agy-2 -b agy/task-2
   ```
2. **并行派发执行**：先解析为物理真实路径（`pwd -P`）再启动 `agy`，并在 Prompt 中明确各自负责的范围。拆成多条独立的 Bash 工具调用，每条均设置 `run_in_background: true`：
   ```bash
   # 作为两条独立的后台 Bash 调用（均设置 run_in_background: true）
   cd "$(cd ../wt-agy-1 && pwd -P)" && agy --mode auto --sandbox --output-format json --print-timeout 10m --dangerously-skip-permissions -p "<任务 1 描述与约束>"
   cd "$(cd ../wt-agy-2 && pwd -P)" && agy --mode auto --sandbox --output-format json --print-timeout 10m --dangerously-skip-permissions -p "<任务 2 描述与约束>"
   ```
3. **逐个验收与合并**：
   - 每个 `agy` 完成后，Claude 先检查 JSON 输出的 `denied_actions` / `response`，再分别在对应 worktree 里检查 `git diff` 并运行相关测试；
   - 验收通过后，由 Claude 在主工作区按顺序 `git merge`（或 `cherry-pick`）各分支并处理潜在冲突，再跑一遍整体测试。
4. **清理现场**：合并验收无误后，清理临时 worktree 和分支：
   ```bash
   git worktree remove ../wt-agy-1 && git branch -d agy/task-1
   git worktree remove ../wt-agy-2 && git branch -d agy/task-2
   ```

## Claude 的综合与验收规范（必须遵守）

### 当 `agy` 提供思路、调研或 Review 时
先确认 JSON 返回中 `denied_actions` 为空且 `response` 非空；不要原样转发 `agy` 的大段原文，结合自身判断按以下结构向用户汇报：
1. **`agy` 核心观点**：提炼其有价值的思路、发现或质疑；
2. **Claude 评审意见**：明确指出哪些建议认同并采纳、哪些有偏差或过度设计并说明理由；
3. **综合落地建议**：给出融合双方视角后的最终行动方案，供用户确认。

### 当 `agy` 执行了代码修改时
绝不盲信子代理的口头“已完成”或仅看退出码 / `status: SUCCESS`。`agy` 返回后，Claude 必须亲自完成以下验收步骤再向用户汇报：
1. **检查执行结果有效性**：检查 JSON 返回是否存在非空的 `denied_actions` 或 `response` 为空；任意一项命中即视为执行未完成（按失败处理规则一次性补齐 `--add-dir`、放宽权限或修正 `pwd -P` 真实路径后重试）；
2. 运行 `git status` 和 `git diff` 检查实际改动是否符合预期、有无越界修改；
3. 运行对应的测试、类型检查或构建命令验证结果；
4. 如有问题，由 Claude 直接修正或带具体反馈再次派发 `agy` 修复。
