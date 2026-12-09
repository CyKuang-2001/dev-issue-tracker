# dev-issue-tracker

一个**标准 Agent Skill**（非某个工具专属）：把「改一个问题就重新部署一次耗时开发环境」的低效循环，改成「记录问题 → 批量部署 → 手动验证 → 逐项销项 / 流转」的高效闭环。遵循开放的 Agent Skills 结构（`SKILL.md` + `scripts/` + `references/` + `assets/`），可被 Claude Code、Codex CLI、Cursor、GitHub Copilot、Gemini CLI、DeepSeek Harness (dsh)、WorkBuddy 等多种 harness 使用。核心脚本只依赖 Python 3 标准库，无第三方依赖。

开发中遇到 bug 时**只改代码、只记录问题，不部署**；等积累到一批后统一部署，输出一份排版清晰的 HTML 页面供你逐项手动验证。验证通过的销项，未通过的重新排查并作为新一轮记录（保留旧记录、标注来源与新方案）。

## 功能

- **不擅自部署**：没有你的明确指令，绝不执行部署命令。
- **批量验证**：一轮可记录多个问题；部署后你逐项确认，通过的销项、未通过的流转到下一轮。
- **反馈即进入下一轮**：本轮所有问题都有反馈后，用 `next` 一步完成销项/流转并开启新轮次；未解决的问题与开发中新发现的问题一起作为新一轮循环，全修复也会建空轮次承接。
- **流转留痕**：未修复的问题标记 `flowed`（已流转到下一轮），并作为新轮次置顶记录，带来源标注与新方案，不覆盖旧记录。
- **秒级时间**：每个轮次和每个问题都带创建/处理时间，精确到秒；HTML 按轮次时间由近及远排列。
- **HTML 交付**：`DEV_ISSUES.html` 作为展示页，含统计卡片、状态徽章、进度条、配图与逐条时间；配图支持点击放大、滚轮缩放、拖动平移、双击复位；Markdown 是机器管理真源。
- **自动存档**：主文档只保留最近 N 轮（默认 20，可配置），更早轮次自动移入 `archive/DEV_ISSUES_ARCHIVE.md`，避免 HTML 过大卡顿。
- **对话间隔离**：状态文件放在 `.dev-issues/<作用域>/`，项目间靠 `project_dir`、会话间靠作用域（默认当前会话 ID）物理隔离，绝不串记录。

## 安装

把整个仓库放到所用 harness 的技能目录即可（项目级放项目根、用户级放家目录）。常见默认目录：

| Harness | 项目级 | 用户级 |
|---------|-------|-------|
| Claude Code | `.claude/skills/` | `~/.claude/skills/` |
| Codex CLI | `.agents/skills/` | `~/.agents/skills/` |
| Cursor | `.agents/skills/` / `.cursor/skills/` | `~/.agents/skills/` |
| GitHub Copilot | `.agents/skills/` / `.github/skills/` | `~/.copilot/skills/` |
| Gemini CLI | `.agents/skills/` / `.gemini/skills/` | `~/.agents/skills/` |
| DeepSeek Harness (dsh) | `.dsh/skills/` / `.agents/skills/` | `~/.dsh/skills/` / `~/.agents/skills/` |
| WorkBuddy | `.workbuddy/skills/` | `~/.workbuddy/skills/` |

```bash
# 示例：克隆到统一 canonical 目录
git clone https://github.com/CyKuang-2001/dev-issue-tracker.git \
  "$HOME/.agents/skills/dev-issue-tracker"

# 需要时给其它 harness 建软链（单一源码、多端同步）
ln -s "$HOME/.agents/skills/dev-issue-tracker" "$HOME/.claude/skills/dev-issue-tracker"
```

部分 harness 没有自动触发能力，需在对话中显式点名技能，或在 `AGENTS.md` / `CLAUDE.md` / `.cursor/rules/*.mdc` 等指令文件中写明触发规则。**完整安装矩阵、软链方案、无自动触发时的引用方式，见 `references/installation.md`。**

## 目录结构

```
SKILL.md                      技能主说明（触发条件、流程、命令表）
scripts/issue_tracker.py      核心 CLI：初始化/记录/部署/销项/流转/配图/生成 HTML
scripts/render_html.py        Markdown → HTML 渲染器
references/doc-format.md      问题记录文档格式规范
references/installation.md    跨 harness 安装与适配（目录矩阵、软链、显式引用、会话隔离）
assets/round-template.md      轮次模板
dev-issues-sample.html        展示样例（多轮、多问题、销项、流转、配图、逐任务时间）
```

## 对话间隔离

所有状态文件都放在项目根下的 `.dev-issues/<作用域>/`，互不干扰：

```
<项目根>/.dev-issues/<作用域>/
  ├── DEV_ISSUES.md        记录真源
  ├── DEV_ISSUES.html      展示页
  ├── archive/DEV_ISSUES_ARCHIVE.md
  ├── assets/dev-issues/   配图
  └── .dev-issues.json     存档配置（可选）
```

- **项目隔离**：靠 `project_dir` 参数，不同项目目录天然不同。
- **会话隔离**：靠 `--scope`（默认探测当前 harness 的会话 ID 环境变量，如 `CODEBUDDY_SESSION_ID` / `CLAUDE_SESSION_ID` / `CURSOR_SESSION_ID` 等；取不到则回退 `default`），也可显式传 `--scope myfeature` 手动分组。详见 `references/installation.md`。
- 每个命令的 JSON 输出都带 `scope` 和 `state_root`，方便核对落在哪个隔离目录。

## 典型用法

```bash
TRACKER="<技能目录>/scripts/issue_tracker.py"   # 如 ~/.agents/skills/dev-issue-tracker/scripts/issue_tracker.py
PROJECT="/path/to/your/project"   # 你的项目根目录

# 初始化（默认按当前会话 ID 建隔离目录，可用 --scope 指定）
python3 "$TRACKER" init "$PROJECT"

# 记录问题（可多个），只改代码不部署
python3 "$TRACKER" add "$PROJECT" --title "登录问题" --issues '[{"title":"跳转失效","desc":"扫码登录后停留登录页","solution":"清旧 token"}]'

# 收到部署指令后统一部署，再生成 HTML 交给你验证
python3 "$TRACKER" deploy "$PROJECT" --round 1
python3 "$TRACKER" html "$PROJECT" --project "我的项目"

# 验证反馈后 → 一步进入下一轮：已修复的销项，未修复的带新方案流转，新发现的问题一起并入
# --resolved = 已修复序号；--issues = 未修复序号；二者需覆盖本轮全部问题
python3 "$TRACKER" next "$PROJECT" --round 1 --resolved 1 --issues 2 \
  --new-issues '[{"title":"头像不显示","desc":"仍 404","solution":"部署 ingress 证书"}]' \
  --append-issues '[{"title":"新问题","desc":"开发中发现","solution":"新方案"}]' \
  --title "第二轮"
python3 "$TRACKER" html "$PROJECT" --project "我的项目"
```

## 存档配置

默认保留最近 20 轮。在隔离目录 `.dev-issues/<scope>/` 下新建 `.dev-issues.json` 可调整：

```json
{"keep": 30}
```

N=20 的评估依据：静态 HTML 卡顿阈值约 5000 DOM 节点 / 1MB；每轮约 75 节点 / 5KB（配图外部引用），按 1/3 余量取 1500 节点，约 20 轮（实测 20 轮 HTML 约 20KB）。

## 许可

MIT
