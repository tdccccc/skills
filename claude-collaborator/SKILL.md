---
name: claude-collaborator
description: Collaborate with the local Claude Code CLI (`claude`) as a sub-agent while Antigravity acts as the lead architect. Use when the user wants to consult Claude Code for ideas/second opinions, run broad codebase research, perform independent code reviews, or delegate large-scale refactors to `claude` and have Antigravity synthesize and verify the results.
---

# Claude Code (`claude`) Sub-Agent Collaboration

<!-- 镜像维护提示：修改通用协作、重试、并行 Worktree、多轮交锋或验收策略时，请同步检查 agy-collaborator/SKILL.md 与 tests/test_collaborator_contract.py -->

## 角色分工

- **Antigravity（主控 / 架构师）**：负责需求拆解、与 Claude Code 来回交锋打磨共识方案、向用户确认最终方案与执行分工，并对所有代码改动做最终验收。
- **Claude Code / `claude`（协作者 / 子代理）**：负责大范围调研、提供独立视角与替代方案、参与多轮方案辩论与对抗式 Code Review，以及在方案确认后执行边界清晰的大规模重构。

## 配置文件选择规范（强制前提）

**每次调用 `claude`（含首次执行、失败重试、`-r` / `--continue` 续接以及多实例并行）都必须显式加上 `--settings ~/agent-configs/cc/<config>.json`**，严禁省略 `--settings` 直接裸跑 `claude`。

1. **用户已指定配置**：若用户在请求中已提及配置名（如“用 bnu 跑”、“用 anyrouter 配置”），直接映射到 `~/agent-configs/cc/<name>.json`（自动补齐 `.json` 后缀并确认文件存在）；若同时指定了模型（如“模型用 deepseek-flash”），在 `--` 之前追加 `--model <model>`。
2. **用户未指定配置**：调用前先列出 `~/agent-configs/cc/*.json` 获取当前可用配置清单（注意：`~/agent-configs/cc/` 位于工作区外，若默认沙箱拦截 `ls`，仅对该 `ls` 命令使用 `BypassSandbox: true`），通过 `ask_question` 向用户展示选项，待用户选定后再执行。
3. **同任务沿用**：同一任务内的并行实例和后续 `-r` 续接默认沿用用户本次选定的配置文件，除非用户明确要求切换。
4. **严禁读取配置内容**：`~/agent-configs/cc/*.json` 可能包含 API Key 等敏感信息，只需列出文件名并传给 `--settings`，禁止查看或打印文件内容。
5. **波浪号展开与同名参数区分**：
   - 传 `--settings ~/agent-configs/cc/<config>.json` 时**不要用引号包裹 `~`**（否则 shell 不会展开 `~`），或直接传入展开后的绝对路径（如 `/Users/<user>/agent-configs/cc/<config>.json`）；
   - 注意区分：`claude` 的 `--settings` 是渠道/模型配置文件路径，与 `agy-collaborator` 中表示内联权限 JSON 的 `--settings` 语义不同，切勿混用模板。

## 调用硬规则（必须遵守）

1. **一律后台异步执行（不阻塞、不轮询）**：
   - Antigravity 通过 `run_command` 调用 `claude` 时**一律设置 `WaitMsBeforeAsync: 500`**，并配置 `NotificationTimeoutSeconds`（只读调研 / Review 建议 `300`，慢速推理模型或大范围重构建议 `600`），避免阻塞主会话；
   - 发起后台调用后直接结束当前回合等待系统回调通知，**禁止循环轮询或使用 `sleep`**；多实例并行时拆成多条独立的 `run_command` 后台调用；
   - **最小化提权范围**：`claude` 本身（及前置 `ls ~/agent-configs/cc/`）访问网络或工作区外路径时如被沙箱拦截，仅对单条对应命令使用 `BypassSandbox: true`；`git worktree` 创建、`git diff` 审查、跑测试等本地步骤必须拆分为独立命令留在默认沙箱内执行，不要与 `claude` 串在一条命令里一并提权。
2. **参数顺序、`--` 防吞参、Prompt 安全传递与关闭 stdin**：
   - `claude` 的 `--add-dir`、`--allowedTools`、`--disallowedTools`、`--tools` 均为可变参数（variadic），直接紧跟位置参数 `<prompt>` 会将其误吞；
   - 统一把 `-p` 放在最前，把 `-- "<prompt>"` 放在**所有选项之后**，并在命令末尾加上 `</dev/null`（关闭 stdin，防止非交互模式挂起）。注意此顺序与 `agy`（`-p "<prompt>"` 放末尾）完全相反，切勿套错模板；
   - **含特殊字符或多行 Prompt 安全传递**：若动态 prompt 包含双引号 `"`、`$()`、反引号或换行，禁止直接拼进双引号，也避免用 `"$(cat ...)"`（会破坏命令前缀自动审批）；改为先将 prompt 写入临时文件，再通过 stdin 重定向传入（`claude -p ... < /abs/path/to/prompt.txt`，此时省略位置参数与 `</dev/null`），或改用单引号字面量；
   - 在主工作区执行时，`run_command` 已位于工作区根目录，建议直接以 `claude -p ...` 开头；在独立 `git worktree` 中执行时，先解析物理真实路径（`pwd -P`）再 `cd` 进入后调用 `claude`。
3. **统一 JSON 输出与静默缓冲注意**：
   - 所有模式默认带上 `--output-format json`，以便统一解析 `session_id`、`result`、`is_error`、`subtype`、`terminal_reason` 与 `permission_denials`（注意：`claude` 可能在 stderr 打印诊断告警并与 stdout 混排，解析时提取 JSON 对象，且不能只看退出码或 `subtype: "success"`，必须同时检查 `is_error` 与 JSON 可解析性）；
   - **`--output-format json` 静默缓冲特性**：该格式仅在整轮会话结束后一次性输出 stdout，运行期间（尤其是 `--effort high` 或慢速推理模型）可能数分钟无新增日志。收到超时通知时切勿仅凭“无 stdout”就判定挂起并误杀；排障或需观察实时进展时可临时改用 `--output-format stream-json --verbose`（注意日志体积可能达数十 MB，常规任务仍默认用 `json`）。
4. **Headless 权限策略（宽放行 + 关键黑名单 + Worktree 隔离）**：`claude -p` 非交互模式无法弹窗审批，统一加上 `--permission-prompts none`（未放行操作自动拒绝并写入 `permission_denials`，避免挂起）；**避免依赖 `--permission-mode auto`**（其安全分类器在第三方/中转网关上会产生额外计费且即将停止兼容回退）：
   - **重要认知（`--allowedTools` 非排他白名单）**：`--allowedTools` 仅表示预批准规则，**不会禁用**用户/项目级 settings、hooks、MCP Server 或其他内置工具（例如 `WebSearch` 仍可能被触发）。如需更严格隔离，可按需追加 `--strict-mcp-config`、`--tools` 或 `--safe-mode`（不要默认加 `--bare`，否则会跳过 `CLAUDE.md` 自动发现并禁读 OAuth 凭据）；
   - **调研 / Code Review**：使用 `--permission-mode plan` + `--allowedTools "Read,Glob,Grep,Bash"`，并用 `--disallowedTools` 拦住 `Edit`、`Write`、`NotebookEdit` 及 `git push` / `git reset` / `git clean` 等破坏性命令（注意 `Bash` 放行是高自主权衡，并非强制只读沙箱，运行后需做 `git status --porcelain` 核验）；
   - **大范围重构**：在独立 `git worktree`（或干净分支）中使用 `--permission-mode dontAsk` + `--allowedTools "Read,Glob,Grep,Edit,Write,NotebookEdit,Bash"` 放开改文件与跑测试/构建权限，并用 `--disallowedTools` 拦住 `git push` / `git reset --hard` / `git clean` 等不可逆操作；在隔离 worktree 内如遇复杂工具链/MCP 权限拦截，允许改用 `--dangerously-skip-permissions`，但**必须保留完整破坏性 git 黑名单**（`--disallowedTools "Bash(git push*),Bash(git reset --hard*),Bash(git clean*)"`，bypass 下 deny 规则仍生效），最终由 Antigravity 通过 `git diff` 和测试验收把关。
5. **跨目录访问提前声明 `--add-dir`**：任务需要读取当前工作区之外的文件或目录（如其他仓库、文档目录）时，**必须在首次调用时加上 `--add-dir /abs/path/to/dir`**（放在 `--` 之前，路径含空格需加引号，可多次重复），避免触发 `permission_denials` 后再补救重跑。注意在写模式下 `--add-dir` 会同步扩大可写面，慎用。

## 三种调用模式

### 1. 调研 & 架构思路 / Second Opinion（只读，高自主）

**适用场景**：陌生代码库扫荡、技术方案选型、写代码前听取独立思路和潜在风险。

```bash
claude -p \
  --settings ~/agent-configs/cc/<config>.json \
  --permission-mode plan \
  --permission-prompts none \
  --effort high \
  --output-format json \
  --allowedTools "Read,Glob,Grep,Bash" \
  --disallowedTools "Edit,Write,NotebookEdit,Bash(git push*),Bash(git reset*),Bash(git clean*)" \
  -- "<自包含的任务说明：背景、相关文件路径、需要回答的问题，请给出 2-3 种可行思路、各自利弊和潜在风险>" </dev/null
```

> - 如需读取工作区之外的目录，在 `--` 之前追加 `--add-dir /abs/path/to/dir`（可重复多次）。
> - 若调研需要访问网络（如查外部文档），在 `--allowedTools` 中追加 `WebFetch,WebSearch`。
> - 常规调研或慢速/高价模型可按需将 `--effort` 降为 `medium`，或追加 `--max-budget-usd <金额>` 控制成本与耗时。

### 2. 独立 Code Review（只读，对抗审查）

**适用场景**：核心改动完成后、重构验收前，让 `claude` 挑刺找逻辑漏洞与设计隐患。

```bash
claude -p \
  --settings ~/agent-configs/cc/<config>.json \
  --permission-mode plan \
  --permission-prompts none \
  --effort high \
  --output-format json \
  --allowedTools "Read,Glob,Grep,Bash" \
  --disallowedTools "Edit,Write,NotebookEdit,Bash(git push*),Bash(git reset*),Bash(git clean*)" \
  -- "请审查当前仓库的 git diff HEAD 与未跟踪文件（git status --porcelain），或指定文件 <paths>，从边界条件、并发/状态安全、性能、可维护性角度做严格 Code Review，按严重程度分级列出问题（附具体文件与行号证据）并给出修改建议。" </dev/null
```

> - 对轻量/常规 Review 可按需调整 `--effort medium` 或加上 `--max-budget-usd <金额>`，避免推理模型在简单审查上耗时过长或费用失控。

### 3. 大范围重构 / 批量实现（允许改文件与自主跑测试）

**适用场景**：方案已由 Antigravity 拍板确认，涉及多文件迁移、大范围重构或机械性批量改造（建议在独立 `git worktree` 中执行）。

```bash
claude -p \
  --settings ~/agent-configs/cc/<config>.json \
  --permission-mode dontAsk \
  --permission-prompts none \
  --output-format json \
  --allowedTools "Read,Glob,Grep,Edit,Write,NotebookEdit,Bash" \
  --disallowedTools "Bash(git push*),Bash(git reset --hard*),Bash(git clean*)" \
  -- "<明确的重构目标、允许修改的文件范围、必须遵守的约束与验证要求；不要自行 commit（或明确要求提交到当前临时分支）；完成后列出所有修改的文件、核心改动及测试结果>" </dev/null
```

> - 在隔离的 `git worktree` 内，如遇复杂工具链/MCP/环境命令仍触发权限拦截，可改用 `--dangerously-skip-permissions`，但**保留完整 `--disallowedTools "Bash(git push*),Bash(git reset --hard*),Bash(git clean*)"`**，由 Antigravity 在合并前通过 `git diff` 和测试兜底验收；
> - 若只想让 `claude` 改文件、不跑任何命令，改为 `--permission-mode acceptEdits` 并将 `Bash` 加入 `--disallowedTools`。

## 失败处理、派活与续接规范

1. **完整失败判定、一次性补齐与重试上限**：
   - 无论哪种模式，只要出现 **非零退出码 / 输出无法解析为合法 JSON / `is_error` 为 `true` / `subtype` 非 `"success"`（如预算耗尽） / `permission_denials` 非空 / `result` 为空**，即视为**执行未完成**（不要仅看退出码或 `subtype`）。
   - Antigravity 必须先检查 `permission_denials` 与 `terminal_reason`，**一次性补齐**所有缺失的 `--add-dir`、`--allowedTools` 或调整权限模式后再重试，**禁止逐条试错反复重跑**。
   - **重试上限与现场重置**：同一任务最多自动重试 **1~2 次**，仍失败则停止并向用户汇报原因；代码修改类任务重试前，先在对应 worktree 中执行 `git reset --hard && git clean -fd` 清理半成品，避免脏改动叠加。
   - 若出现认证失败、模型不可用或渠道限流（注意：`-p` 模式下校验失败的 settings 文件会被静默忽略），先核对 `--settings ~/agent-configs/cc/<config>.json` 路径无误，必要时通过 `ask_question` 询问用户切换其他配置。
2. **Prompt 必须自包含**：`claude -p` 默认启动独立会话，不会看到 Antigravity 的聊天历史。下发任务时务必写清目标、关键文件路径、约束条件和期望输出格式。
3. **多轮追问与 `-r` 续接边界**：
   - **快捷续接最近一次会话**：加 `--continue`（仅限单任务串行场景，且须重传完整参数）；
   - **精确续接指定会话（推荐）**：用首轮 JSON 返回的 `session_id`，通过 `-r <session_id>` 续接；
   - **续接必须重传 per-process 参数**：无论 `--continue` 还是 `-r`，都必须重新带上 `--settings ~/agent-configs/cc/<config>.json` 以及本轮所需的 `--permission-mode`、`--permission-prompts none`、`--allowedTools`、`--disallowedTools`、`--add-dir`（`--add-dir` 等参数不会自动跨进程继承）；
   - **续接边界**：`-r` / `--resume` **仅适用于续接同项目目录下由本机 `claude` CLI 创建的会话**。如果找不到目标会话（如跨项目、路径不一致或使用了 `--no-session-persistence`），或第三方兼容网关在回放历史会话消息块时返回 4xx（如 `is_error: true` / `api_error_status: 422`），**不要反复重试 `-r`**，应直接开新会话，将上轮结论或文件路径（配合 `--add-dir`）写入自包含的 prompt。
4. **超时与预算保护**：
   - 通过 `run_command` 的 `NotificationTimeoutSeconds`（如 `300` / `600`）监控长任务，收到通知后先用 `manage_task` 检查状态；注意 `--output-format json` 结束前无 stdout 输出，对 `--effort high` 或慢速推理模型切勿仅因静默即误杀，必要时适当等待或改用 `--output-format stream-json --verbose` 诊断；
   - 高开销或高 effort 任务建议显式追加 `--max-budget-usd <金额>` 控制单次调用成本上限。

## 多 `claude` 并行协作规范

遇到可拆分的调研、多视角 Review 或多模块重构时，Antigravity 应在同一回合发起多条独立的 `run_command` 后台调用（每条设置 `WaitMsBeforeAsync: 500`）并行执行多个 `claude`（建议并发数 **2~4 个**，避免触发所选渠道 API 限流），每条均必须显式带上 `--settings ~/agent-configs/cc/<config>.json`。

### 1. 并行只读（多视角调研 / 多维度 Review）

- 直接在当前目录并行启动多个只读模板的 `claude -p --permission-mode plan`（例如：实例 A 审架构设计、实例 B 查边界 Bug 与性能、实例 C 调研外部模块）。
- **精准续接**：多实例并行时，**禁止用 `--continue`**（容易串到最后结束的会话）；必须记录各实例 JSON 返回的 `session_id`，后续用 `-r <session_id>` 分别追问。

### 2. 并行改代码（Git Worktree 工作树与分支隔离）

多个 `claude` 同时修改代码时，**默认使用 `git worktree` 做工作树与分支隔离**，防止互相覆盖文件（注意：`git worktree` 共享 `.git` 目录，属于文件与分支隔离，而非安全沙箱）：

1. **检查基线并创建隔离工作区（沙箱内执行）**：
   - 先运行 `git status --porcelain` 确认主工作区干净；若存在未提交改动，先 commit 或 stash（`git worktree add` 默认基于 `HEAD`，不会包含主工作区未提交内容）；
   - 记录基线提交 `BASE=$(git rev-parse HEAD)`，为每个子任务建独立 worktree 和临时分支。**不要把 worktree 放在 `/tmp` 下**（避免 macOS `/tmp` -> `/private/tmp` 符号链接导致会话项目路径不一致），优先放在仓库同级真实目录下，并记录各自的物理绝对路径（`pwd -P`）：
   ```bash
   BASE=$(git rev-parse HEAD)
   git worktree add ../wt-cc-1 -b cc/task-1 "$BASE"
   git worktree add ../wt-cc-2 -b cc/task-2 "$BASE"
   ```
2. **并行派发执行**：拆成多条独立的 `run_command` 后台调用（每条设置 `WaitMsBeforeAsync: 500`、`NotificationTimeoutSeconds: 600`），分别切入对应 worktree 的物理绝对路径后启动 `claude`，并在 Prompt 中明确各自负责的范围及是否允许 commit（建议默认不 commit，由主控验收后统一提交）：
   ```bash
   # 作为两条独立的后台 run_command 调用
   cd /abs/path/to/wt-cc-1 && claude -p --settings ~/agent-configs/cc/<config>.json --permission-mode dontAsk --permission-prompts none --output-format json --allowedTools "Read,Glob,Grep,Edit,Write,NotebookEdit,Bash" --disallowedTools "Bash(git push*),Bash(git reset --hard*),Bash(git clean*)" -- "<任务 1 描述与约束>" </dev/null
   cd /abs/path/to/wt-cc-2 && claude -p --settings ~/agent-configs/cc/<config>.json --permission-mode dontAsk --permission-prompts none --output-format json --allowedTools "Read,Glob,Grep,Edit,Write,NotebookEdit,Bash" --disallowedTools "Bash(git push*),Bash(git reset --hard*),Bash(git clean*)" -- "<任务 2 描述与约束>" </dev/null
   ```
3. **逐个验收、提交与合并（沙箱内执行）**：
   - 每个 `claude` 完成后，Antigravity 先检查 JSON 输出的合法性、`is_error` / `subtype` / `permission_denials` / `result`；
   - 在对应 worktree 中统一用 `git status --porcelain=v1`、`git diff "$BASE"` 与 `git ls-files --others --exclude-standard` 审查全部改动（无论子代理是否 commit 都能完整覆盖），并运行相关测试；
   - 验收通过后，若 worktree 内改动尚未提交，先在该 worktree 内 `git add -A && git commit -m "cc: <task>"`，再由 Antigravity 在主工作区按顺序 `git merge`（或 `cherry-pick`）各分支并处理潜在冲突，最后跑一遍整体测试。
4. **清理现场（沙箱内执行）**：合并验收无误且确认所有后台任务已结束后，清理临时 worktree 和分支（若使用了 `cherry-pick` 而非 `merge`，删除分支改用 `git branch -D`；仅在确认无需保留改动后对脏 worktree 使用 `--force`）：
   ```bash
   git worktree remove ../wt-cc-1 && git branch -d cc/task-1
   git worktree remove ../wt-cc-2 && git branch -d cc/task-2
   ```

## Antigravity 的综合与验收规范（必须遵守）

### 当 `claude` 参与调研、方案设计、头脑风暴或 Review 时（多轮交锋收敛）
先确认每轮 JSON 输出合法且 `is_error` 为 `false`、`subtype` 为 `"success"`、`permission_denials` 为空、`result` 非空，并在结束后顺手执行 `git status --porcelain` 确认只读任务未通过 `Bash` 产生意外改动。

不要把这类协作做成“一问一答后机械套固定三段式”的流水账，而应遵循**幕后多轮交锋 → 收敛共识 → 确认后再执行**的闭环：
1. **幕后多轮讨论（交锋收敛）**：
   - **第 1 轮（独立发散，去锚定）**：只给背景、目标与约束，不塞入主控预设答案，让 `claude` 给出独立思路、方案或盲区质疑；
   - **第 2~N 轮（针对性交锋）**：Antigravity 审视首轮回复后，若发现漏洞、分歧、过度设计或未厘清的边界，**不要直接甩回给用户**，而是带着具体反例、反驳意见或替代设计，通过 `-r <session_id>`（遇续接失败如 422 则携带精简共识摘要开新会话）继续与 `claude` 来回辩论、互相修正；
   - **收敛终止条件**（满足任一即结束讨论，避免死循环与费用失控）：
     - 双方对最终方案与关键边界达成实质共识（若首轮已高度一致且无盲区，直接收敛，不硬凑轮次）；
     - 技术事实已充分辩明，剩余分歧属于产品偏好或业务取舍，需交由用户拍板；
     - 达到轮数/预算上限（常规建议 **2~3 轮**，复杂架构最多 **4 轮**；追问轮次可按需降为 `--effort medium` 并配合 `--max-budget-usd` 控成本）。
2. **自然、结论优先的共识汇报（去模板化）**：
   - **不要原样转发大段原文，也不要强行套用“A 观点 / B 评审 / 汇总”的固定三段式**；
   - 以自然语言直接呈现双方打磨收敛后的**最终共识方案**与核心理由，精简交代讨论中**推翻了哪些初始假设、解决了什么关键分歧**；仅在确实存在需用户权衡的取舍时，列出清晰选项供拍板；
   - **先定方案再执行**：待用户确认最终共识方案及执行分工后，再由 Antigravity 亲自实现或派发 `claude`（模式 3 / Worktree）落地。

### 当 `claude` 执行了代码修改时
绝不盲信子代理的口头“已完成”或仅看退出码 / `subtype: "success"`。`claude` 返回后，Antigravity 必须亲自完成以下验收步骤再向用户汇报：
1. **检查执行结果有效性**：检查输出是否为合法 JSON，且无 `is_error: true`、非 `"success"` 的 `subtype`、非空的 `permission_denials` 或空的 `result`；任意一项命中即视为执行未完成（按失败处理规则在重试上限内清理脏现场并一次性补齐参数后重试）；
2. 运行 `git status --porcelain=v1`、`git diff HEAD`（worktree 场景用 `git diff "$BASE"`）及 `git ls-files --others --exclude-standard` 检查全部改动（含 staged 与 untracked）是否符合预期、有无越界修改；
3. 运行对应的测试、类型检查或构建命令验证结果；
4. 如有问题，由 Antigravity 直接修正或带具体反馈再次派发 `claude` 修复。
