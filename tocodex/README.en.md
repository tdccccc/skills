# ToCodex

[中文文档](README.md)

Delegate tasks to Codex CLI from Claude Code, then summarize the results.

## Install

Ask Claude Code to install it:

```text
Install the `tocodex` skill from https://github.com/tdccccc/skills into ~/.claude/skills/tocodex.
```

Or copy it manually (use `ln -sfn` for local development):

```bash
git clone https://github.com/tdccccc/skills.git
mkdir -p ~/.claude/skills
cp -R skills/tocodex ~/.claude/skills/tocodex
```

## Usage

Just one sentence:

```
You: Search arxiv astro-ph.CO for today's papers about gravitational waves
You: Convert this function to async
You: Add a password strength indicator to the login page
```

Claude will automatically:
1. Judge task complexity and generate an appropriate task.md
2. Call `codex exec` via Agent in the background
3. Read the report and summarize when done

Check progress: press **↓ arrow key** in Claude Code to view Agent live output.

## Task complexity

| Simple (minimal template) | Complex (full template) |
|---|---|
| Read-only / search / diagrams | Multi-file changes |
| Single file ≤ 50 lines | Single file > 50 lines |
| No tests/config/deps/security | Involves tests/config/deps/security |
| One-shot script | Needs verification steps |

This table only controls how detailed the delegation is; small changes do not skip testing. Code changes still return observed verification results.

## Task file structure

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
