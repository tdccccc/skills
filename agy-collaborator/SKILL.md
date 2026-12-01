---
name: agy-collaborator
description: Collaborate with the local Antigravity CLI (`agy`) as a sub-agent while Claude acts as the lead architect. Use when the user wants to consult `agy` for ideas/second opinions, run broad codebase research, perform independent code reviews, or delegate large-scale refactors to `agy` and have Claude synthesize and verify the results.
---

# Antigravity (`agy`) Sub-Agent Collaboration

## 角色分工

- **Claude（主控 / 架构师）**：负责需求拆解、架构拍板、综合评估 `agy` 的建议，并对所有代码改动做最终验收。
- **Antigravity / `agy`（子代理）**：负责大范围调研、提供独立视角与替代方案、对抗式 Code Review，以及边界清晰的大规模重构。

## 三种调用模式

本机 `agy` 已支持原生非交互模式（`-p` / `--print`），直接通过 Bash 工具调用即可。长任务建议放到后台执行，便于用户在下方任务栏随时查看进度。

> **⚠️ 参数顺序硬规则**：`-p` 会把紧跟其后的参数当作 prompt，因此**必须把 `-p "<prompt>"` 放在所有其他参数之后**（否则 `--mode` 等参数会被误当成 prompt 报错）。

### 1. 调研 & 架构思路 / Second Opinion（只读，不改文件）

**适用场景**：陌生代码库扫荡、技术方案选型、写代码前听取独立思路和潜在风险。

```bash
agy --mode plan --effort high --print-timeout 5m -p "<自包含的任务说明：背景、相关文件路径、需要回答的问题，请给出 2-3 种可行思路、各自利弊和潜在风险>"
```

### 2. 独立 Code Review（只读，对抗审查）

**适用场景**：核心改动完成后、重构验收前，让 `agy` 挑刺找逻辑漏洞与设计隐患。

```bash
agy --mode plan --effort high --print-timeout 5m -p "请审查当前仓库的 git diff（或指定文件 <paths>），从边界条件、并发/状态安全、性能、可维护性角度做严格 Code Review，按严重程度分级列出问题并给出具体修改建议。"
```

### 3. 大范围重构 / 批量实现（允许改文件）

**适用场景**：方案已由 Claude 拍板确认，涉及多文件迁移、大范围重构或机械性批量改造。

```bash
cd "$(pwd -P)" && agy --mode accept-edits --output-format json --print-timeout 10m -p "<明确的重构目标、允许修改的文件范围、必须遵守的约束与接口兼容性要求；完成后列出所有修改的文件及核心改动>"
```

> 仅在明确需要 `agy` 端到端自行跑命令验证且任务边界可控时，才使用 `--mode auto`；默认优先使用 `--mode plan`（只读）或 `--mode accept-edits`（仅改文件，由 Claude 来跑测试验收）。

## 派活与续接规范

1. **Prompt 必须自包含**：`agy` 非交互模式默认启动独立会话，不会看到 Claude 的聊天历史。下发任务时务必写清目标、关键文件路径、约束条件和期望输出格式。
2. **多轮追问（两种方式）**：
   - **快捷续接最近一次会话**：直接加 `--continue`，例如 `agy --mode plan --continue -p "<追问内容>"`；
   - **精确续接指定会话（多任务并行时推荐）**：首轮调用加 `--output-format json` 获取会话 ID，后续用 `agy --mode plan -r <conversation_id> -p "<追问内容>"`。
3. **超时保护**：重型任务务必带上 `--print-timeout`（如 `5m` / `10m`），避免卡死主流程。

## 多 `agy` 并行协作规范

遇到可拆分的调研、多视角 Review 或多模块重构时，Claude 可以同时发起多个后台 Bash 任务并行调用多个 `agy`（建议并发数 **2~4 个**，避免触发 API 限流）。

### 1. 并行只读（多视角调研 / 多维度 Review）

- 直接在当前目录并行启动多个 `agy --mode plan`（例如：实例 A 审架构设计、实例 B 查边界 Bug 与性能、实例 C 调研外部模块）。
- **精准续接**：多实例并行时，**禁止用 `--continue`**（容易串到最后结束的会话）。若预计需要单独追问，首轮必须加 `--output-format json` 记下各自的会话 ID，后续用 `agy --mode plan -r <conversation_id> -p "<追问>"`。

### 2. 并行改代码（Git Worktree 彻底隔离）

多个 `agy` 同时修改代码时，**默认使用 `git worktree` 做目录与分支隔离**，防止互相覆盖文件：

1. **创建隔离工作区**：为每个子任务建独立 worktree 和临时分支。**不要把 worktree 放在 `/tmp` 下**（macOS 上 `/tmp` 是指向 `/private/tmp` 的符号链接，从含符号链接的路径启动 `agy --mode accept-edits` 会导致写文件被静默拒绝），优先放在仓库同级真实目录下：
   ```bash
   git worktree add ../wt-agy-1 -b agy/task-1
   git worktree add ../wt-agy-2 -b agy/task-2
   ```
2. **并行派发执行**：先解析为物理真实路径（`pwd -P` 或 `realpath`）再启动 `agy`，并在 Prompt 中明确各自负责的范围（只需确保工作目录为真实路径，**不需要**使用 `--dangerously-skip-permissions`）。**注意必须真正并行执行**：优先拆成多条独立的 Bash 工具调用并设置 `run_in_background: true`（方便用户在下方任务栏分别查看各实例进度）；若必须在同一条 shell 命令中启动，则用 `( ... ) &` 配合 `wait`：
   ```bash
   # 方式 A（推荐）：作为两条独立的 Bash 调用，分别设置 run_in_background: true
   cd "$(cd ../wt-agy-1 && pwd -P)" && agy --mode accept-edits --output-format json --print-timeout 10m -p "<任务 1 描述与约束>"
   cd "$(cd ../wt-agy-2 && pwd -P)" && agy --mode accept-edits --output-format json --print-timeout 10m -p "<任务 2 描述与约束>"
   ```
3. **逐个验收与合并**：
   - 每个 `agy` 完成后，Claude 分别在对应 worktree 里检查 `git diff` 并运行相关测试；
   - 验收通过后，由 Claude 在主工作区按顺序 `git merge`（或 `cherry-pick`）各分支并处理潜在冲突，再跑一遍整体测试。
4. **清理现场**：合并验收无误后，清理临时 worktree 和分支：
   ```bash
   git worktree remove ../wt-agy-1 && git branch -d agy/task-1
   git worktree remove ../wt-agy-2 && git branch -d agy/task-2
   ```

## Claude 的综合与验收规范（必须遵守）

### 当 `agy` 提供思路、调研或 Review 时
不要原样转发 `agy` 的大段原文。Claude 必须结合自身判断进行综合，按以下结构向用户汇报：
1. **`agy` 核心观点**：提炼其有价值的思路、发现或质疑；
2. **Claude 评审意见**：明确指出哪些建议认同并采纳、哪些有偏差或过度设计并说明理由；
3. **综合落地建议**：给出融合双方视角后的最终行动方案，供用户确认。

### 当 `agy` 执行了代码修改时
绝不盲信子代理的口头“已完成”或仅看退出码/`status: SUCCESS`。`agy` 返回后，Claude 必须亲自完成以下验收步骤再向用户汇报：
1. **检查执行结果有效性**：若使用了 `--output-format json`，检查是否存在非空的 `denied_actions` 或 `response` 为空；任意一项命中即视为执行失败（常见原因是启动目录包含符号链接，改用 `pwd -P` 真实路径重试，**无需**加 `--dangerously-skip-permissions`）；
2. 运行 `git status` 和 `git diff` 检查实际改动是否符合预期、有无越界修改；
3. 运行对应的测试、类型检查或构建命令验证结果；
4. 如有问题，由 Claude 直接修正或带具体反馈再次派发 `agy` 修复。
