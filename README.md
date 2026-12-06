# Personal Skills

一组面向日常开发的个人 skills，覆盖长期任务推进、技术文档、任务委托、领域建模和配置安全检查。

## 安装

### 方式一：让 Agent 安装（推荐）

直接把下面这段话发给你的 Agent（Claude Code、ZCode、Codex 等）：

```text
请把 https://github.com/tdccccc/skills 中的 skills 安装到当前客户端的用户级 skills 目录（可安装全部，或只安装我指定的几个）。如果目标目录已有同名 skill，先和我确认再覆盖。
```

### 方式二：手动复制或软链

先克隆仓库到本地：

```bash
git clone https://github.com/tdccccc/skills.git
```

再把需要的 skill 目录复制到对应客户端的 skills 目录（本地开发可使用 `ln -sfn` 软链）：

```bash
# 示例：复制到 Claude Code
mkdir -p ~/.claude/skills
cp -R /path/to/skills/helm ~/.claude/skills/helm

# 示例：软链到 ZCode
mkdir -p ~/.agents/skills
ln -sfn /path/to/skills/helm ~/.agents/skills/helm
```

常见客户端的用户级 skills 目录：

| 客户端 | 默认目录 |
|---|---|
| Claude Code | `~/.claude/skills/` |
| Antigravity | `~/.gemini/config/skills/` |
| ZCode | `~/.agents/skills/` 或 `~/.zcode/skills/`（任选其一） |

安装或更新后重启客户端或新开会话。

## 有哪些 skills

- [helm](helm/README.md)：先定目标、一次规划一个阶段，并在执行中按证据调整方向。
- [handoff](handoff/SKILL.md)：把当前工作整理成可核验的跨会话交接文档，或在新会话中核验并恢复任务锚点。
- [architecture-map](architecture-map/SKILL.md)：基于代码和可执行配置创建、更新或审计当前实现的交互式架构地图报告。
- [tocodex](tocodex/README.md)：把明确任务委托给 Codex CLI，并读取结果。
- [agy-collaborator](agy-collaborator/SKILL.md)：调用本机 Antigravity CLI（`agy`）作为子代理，协作完成大范围调研、对抗式 Code Review 或大规模重构。
- [claude-collaborator](claude-collaborator/SKILL.md)：在 Antigravity 中调用本机 Claude Code CLI（`claude`）作为子代理，配合 `~/agent-configs/cc/` 配置文件协作完成大范围调研、对抗式 Code Review 或大规模重构。
- [deep-swarm](deep-swarm/SKILL.md)：台账驱动的深度优先多代理编排协议，内置两级独立验证（Repeat-Audit 与对抗式 Sceptic）、盲评锁、全局 Scout 侦察与持久化 Backlog/Handover 记忆。
- [grill-me](grill-me/SKILL.md)：通过持续追问帮助梳理和检验设计。
- [grill-with-docs](grill-with-docs/SKILL.md)：在设计访谈过程中同步形成领域术语和 ADR。
- [domain-modeling](domain-modeling/SKILL.md)：维护领域语言、术语和架构决策。
- [security-audit](security-audit/README.md)：检查 Claude Code 配置中的可疑 hooks、MCP servers 和命令。
- [unjargon](unjargon/SKILL.md)：把上一条回答重写成不看代码、不查资料也能读懂的说法。

## 怎么用

安装后直接描述需求，相关 skill 会按场景启用。也可以显式指定：

```text
修复空端口被解析成 0 的 Bug
用 Helm 做这个支付回调重构
更新当前项目的架构地图报告
把这个任务交给 Codex
```

跨会话或方向不确定的多步骤工作由 Helm 管理目标、阶段、测试策略和验收。

## 更新与卸载

通过软链安装时，在本地仓库执行 `git pull` 即可更新；通过复制安装时，重新复制对应目录或让 Agent 更新即可。卸载时删除对应的 skill 目录，然后重启客户端或新开会话：

```bash
rm -rf ~/.claude/skills/<skill-name>
```

本仓库中的每个 skill 都是独立目录，具体行为和规则见各自的 `SKILL.md`。
