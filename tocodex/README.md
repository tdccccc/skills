# ToCodex

[English](README.en.md)

在 Claude Code 中把任务交给 Codex CLI 执行，然后总结结果。

## 安装

让 Claude Code 直接安装：

```text
请把 https://github.com/tdccccc/skills 中的 tocodex 安装到 ~/.claude/skills/tocodex。
```

或手动复制（本地开发可用 `ln -sfn` 软链）：

```bash
git clone https://github.com/tdccccc/skills.git
mkdir -p ~/.claude/skills
cp -R skills/tocodex ~/.claude/skills/tocodex
```

## 使用

一句话就能用：

```
你：搜索 arxiv astro-ph.CO 今天关于引力波的新文章
你：把这个函数改成异步版本
你：给登录页面加一个密码强度指示器
```

Claude 会自动：
1. 判断任务复杂度，生成合适的 task.md
2. 通过 Agent 在后台调用 `codex exec`
3. 完成后读取报告并总结

查看进度：在 Claude Code 界面按 **↓ 方向键**查看 Agent 实时输出。

## 任务复杂度判断

| 简单（极简模板） | 复杂（完整模板） |
|---|---|
| 只读/搜索/画图 | 多文件改动 |
| 单文件 ≤ 50 行 | 单文件 > 50 行 |
| 不涉及测试/配置/依赖/安全 | 涉及测试/配置/依赖/安全 |
| 一次性脚本 | 需要验证步骤 |

这个表只决定委托说明写多详细，不代表小改动可以跳过测试。代码改动仍要返回实际验证结果。

## 任务文件结构

```
<project>/
  docs/
    tocodex/
      YYYY-MM-DD-slug/
        task.md
        report.md
        stdout.log
        stderr.log
```

## 后续改进

Codex 执行完成后，可以要求 Claude 继续完善或修复——Claude 会新建一个 task.md 和 Agent 再次调用 Codex。
