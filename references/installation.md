# 跨 harness 安装与适配

本技能遵循开放的 **Agent Skills** 结构：一个目录，内含 `SKILL.md`（YAML frontmatter 提供 `name` 与 `description`）、`scripts/`、`references/`、`assets/`。这份契约很薄，绝大多数 harness 都能识别。核心脚本只依赖 Python 3 标准库，无第三方依赖、无网络请求、无平台专属 API。

## 一、各 harness 的技能目录

把整个 `dev-issue-tracker/` 目录放到对应位置即可。下表是常见 harness 的默认扫描目录（项目级放项目根、用户级放家目录）：

| Harness | 项目级目录 | 用户级目录 | 自动触发 |
|---------|-----------|-----------|---------|
| Claude Code | `.claude/skills/` | `~/.claude/skills/` | 是（按 description 匹配） |
| OpenAI Codex CLI | `.agents/skills/` | `~/.agents/skills/`、`/etc/codex/skills` | 是（按 description 匹配） |
| Cursor | `.agents/skills/`、`.cursor/skills/` | `~/.agents/skills/`、`~/.cursor/skills/` | 部分支持 |
| GitHub Copilot | `.agents/skills/`、`.github/skills/` | `~/.copilot/skills/`、`~/.agents/skills/` | 部分支持 |
| Gemini CLI | `.agents/skills/`、`.gemini/skills/` | `~/.agents/skills/`、`~/.gemini/skills/` | 部分支持 |
| DeepSeek Harness (dsh) | `.dsh/skills/`、`.agents/skills/` | `~/.dsh/skills/`、`~/.agents/skills/` | 是（按 description 匹配） |
| WorkBuddy | `.workbuddy/skills/` | `~/.workbuddy/skills/` | 是（按 description 匹配） |

> 目录名与扫描规则会随版本变化。上表是 2026 年的常见约定，安装前可查阅所用 harness 的最新文档。

> **DeepSeek Harness (dsh) 的发现优先级**（同名 skill 取优先级高者）：项目 `.dsh/skills`（rank 100）> 项目 `.agents/skills`（200）> 自定义 `customSkillDirs`（300）> 用户 `~/.dsh/skills`（400）> 用户 `~/.agents/skills`（500）> 内置（600）。想让本技能随项目仓库共享给团队，用项目级 `.dsh/skills/`；只想本机自用，用 `~/.dsh/skills/`。其 frontmatter 只需 `name`（小写字母/数字/连字符，与目录名一致）与 `description`，本技能已满足。

## 二、推荐做法：单一源码 + 软链

为避免在多处维护副本，把技能放在一个 canonical 目录，再给各 harness 目录建软链（符号链接）：

```bash
# 1) 克隆到统一目录
git clone https://github.com/CyKuang-2001/dev-issue-tracker.git \
  "$HOME/.agents/skills/dev-issue-tracker"

# 2) 给各 harness 建软链（按你实际使用的工具选择）
ln -s "$HOME/.agents/skills/dev-issue-tracker" "$HOME/.claude/skills/dev-issue-tracker"
ln -s "$HOME/.agents/skills/dev-issue-tracker" "$HOME/.workbuddy/skills/dev-issue-tracker"
mkdir -p "$HOME/.dsh/skills"
ln -s "$HOME/.agents/skills/dev-issue-tracker" "$HOME/.dsh/skills/dev-issue-tracker"
# 项目级同理：在项目根 mkdir -p .claude/skills && ln -s <canonical> .claude/skills/dev-issue-tracker
```

若所在环境不支持软链（如部分 Windows 文件系统），退化为复制目录：

```bash
cp -r "$HOME/.agents/skills/dev-issue-tracker" "$HOME/.claude/skills/dev-issue-tracker"
```

也可使用社区的中立安装器（如 `skills` CLI）自动探测已安装 harness 并写入对应目录，同时维护 `skills-lock.json` 便于升级。

## 三、没有自动触发时如何显式引用

多数 harness 会在任务匹配 `description` 时自动加载技能；但部分工具（Cursor、Codex、Copilot、Gemini CLI 的某些版本）没有 skill 调度器，或只把它当普通上下文文件。此时用以下任一方式显式引用：

1. **对话中直接点名**：让用户说「用 dev-issue-tracker 技能记录这个问题」，并在提示中附上本技能目录路径。
2. **写成项目指令文件**：在项目根 `AGENTS.md`（或 `CLAUDE.md` / `.cursor/rules/*.mdc` / `GEMINI.md` / `.github/copilot-instructions.md`）中加一段触发规则，把 `SKILL.md` 正文的关键流程写进去，或指向技能路径要求 agent 读取：
   ```markdown
   ## 开发问题记录
   开发/调试中只要识别到问题或 bug（报错、异常、功能缺陷、行为不符预期、测试失败），
   就先读取 `<技能目录>/SKILL.md` 并按其流程自动记录（只改代码、不部署）。
   用户给出部署指令或验证反馈时，同样按该技能推进到对应阶段。
   ```
3. **作为提示词模板**：把 `SKILL.md` 正文直接粘贴进对话，适合一次性使用、不想落盘的场景。

> 注意：跨 harness 通用的是「薄契约」（目录结构 + `name`/`description`），不是各家的高级特性（如 hooks、`context: fork`、插件市场）。本技能不依赖这些特性，因此在所有 harness 上行为一致。

## 四、调用脚本

无论哪个 harness，调用方式一致（相对技能目录）：

```bash
TRACKER="<技能目录>/scripts/issue_tracker.py"
python3 "$TRACKER" init  <项目目录>
python3 "$TRACKER" add   <项目目录> --issues '[...]'
python3 "$TRACKER" list  <项目目录>
python3 "$TRACKER" html  <项目目录> --project "项目名"
```

所有命令输出 JSON，便于 agent 解析。详细子命令见 `SKILL.md`。

## 五、会话隔离（避免串记录）

状态文件按 `<项目根>/.dev-issues/<作用域>/` 物理隔离：项目间靠 `project_dir`，会话间靠 `--scope`。

脚本会自动探测当前 harness 的会话 ID 环境变量（依次尝试 `CODEBUDDY_SESSION_ID`、`WORKBUDDY_SESSION_ID`、`CLAUDE_SESSION_ID`、`CURSOR_SESSION_ID`、`GEMINI_SESSION_ID`、`CODEX_SESSION_ID`、`DSH_SESSION_ID`、`DEEPSEEK_SESSION_ID`、`AGENT_SESSION_ID`、`SESSION_ID`）：

- **探测到**：同一会话内稳定、不同会话不同，天然不串记录。
- **探测不到**（该 harness 不注入此类变量）：回退到 `default` 作用域。此时若需要隔离多个会话/功能分支，必须显式传 `--scope <自定义名>`，例如 `--scope feature-login`。

建议：在同一个 harness 里为不同功能分支约定固定的 `--scope` 值，比依赖会话 ID 更可控。每个命令的 JSON 输出都带 `scope` 与 `state_root`，便于核对记录落在哪个目录。

## 六、展示 HTML

`html` 子命令生成 `DEV_ISSUES.html`。把该文件展示给用户即可：

- 有文件预览能力的 harness（如 WorkBuddy 的预览面板、Claude Code 的本地文件展示）：直接打开该文件。
- 没有该能力：直接告知用户文件路径 `<项目根>/.dev-issues/<scope>/DEV_ISSUES.html`。

HTML 是自包含的单文件（配图以相对路径引用），可直接用浏览器打开。
