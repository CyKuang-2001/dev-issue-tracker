# dev-issue-tracker

一个 WorkBuddy 技能：把「改一个问题就重新部署一次 docker+k3s 环境」的低效循环，改成「记录问题 → 批量部署 → 手动验证 → 逐项销项 / 流转」的高效闭环。

开发中遇到 bug 时**只改代码、只记录问题，不部署**；等积累到一批后统一部署，输出一份排版清晰的 HTML 页面供你逐项手动验证。验证通过的销项，未通过的重新排查并作为新一轮记录（保留旧记录、标注来源与新方案）。

## 功能

- **不擅自部署**：没有你的明确指令，绝不执行部署命令。
- **批量验证**：一轮可记录多个问题；部署后你逐项确认，通过的销项、未通过的流转到下一轮。
- **流转留痕**：未修复的问题标记 `flowed`（已流转到下一轮），并作为新轮次置顶记录，带来源标注与新方案，不覆盖旧记录。
- **秒级时间**：每个轮次和每个问题都带创建/处理时间，精确到秒；HTML 按轮次时间由近及远排列。
- **HTML 交付**：`DEV_ISSUES.html` 作为展示页，含统计卡片、状态徽章、进度条、配图与逐条时间；配图支持点击放大、滚轮缩放、拖动平移、双击复位；Markdown 是机器管理真源。
- **自动存档**：主文档只保留最近 N 轮（默认 20，可配置），更早轮次自动移入 `archive/DEV_ISSUES_ARCHIVE.md`，避免 HTML 过大卡顿。
- **对话间隔离**：状态文件放在 `.dev-issues/<作用域>/`，项目间靠 `project_dir`、会话间靠作用域（默认当前会话 ID）物理隔离，绝不串记录。

## 安装

把本仓库放到 WorkBuddy 的用户技能目录：

```bash
git clone https://github.com/CyKuang-2001/dev-issue-tracker.git ~/.workbuddy/skills/dev-issue-tracker
```

或在 WorkBuddy 中直接安装该技能。

## 目录结构

```
SKILL.md                      技能主说明（触发条件、流程、命令表）
scripts/issue_tracker.py      核心 CLI：初始化/记录/部署/销项/流转/配图/生成 HTML
scripts/render_html.py        Markdown → HTML 渲染器
references/doc-format.md      问题记录文档格式规范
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
- **会话隔离**：靠 `--scope`（默认当前会话 ID，环境变量 `CODEBUDDY_SESSION_ID`），同一会话稳定、不同会话不同；也可显式传 `--scope myfeature` 手动分组。
- 每个命令的 JSON 输出都带 `scope` 和 `state_root`，方便核对落在哪个隔离目录。

## 典型用法

```bash
TRACKER="$HOME/.workbuddy/skills/dev-issue-tracker/scripts/issue_tracker.py"
PROJECT="/path/to/your/project"   # 你的项目根目录

# 初始化（默认按当前会话 ID 建隔离目录，可用 --scope 指定）
python3 "$TRACKER" init "$PROJECT"

# 记录问题（可多个），只改代码不部署
python3 "$TRACKER" add "$PROJECT" --title "登录问题" --issues '[{"title":"跳转失效","desc":"扫码登录后停留登录页","solution":"清旧 token"}]'

# 收到部署指令后统一部署，再生成 HTML 交给你验证
python3 "$TRACKER" deploy "$PROJECT" --round 1
python3 "$TRACKER" html "$PROJECT" --project "我的项目"

# 验证通过 → 销项（--issues 为逗号分隔的问题序号，如 1,3）；未通过 → 流转到下一轮（带新方案）
python3 "$TRACKER" resolve "$PROJECT" --round 1 --issues 1
python3 "$TRACKER" flow "$PROJECT" --round 1 --issues 2 --new-issues '[{"title":"头像不显示","desc":"仍 404","solution":"部署 ingress 证书"}]' --title "头像修复"
```

## 存档配置

默认保留最近 20 轮。在隔离目录 `.dev-issues/<scope>/` 下新建 `.dev-issues.json` 可调整：

```json
{"keep": 30}
```

N=20 的评估依据：静态 HTML 卡顿阈值约 5000 DOM 节点 / 1MB；每轮约 75 节点 / 5KB（配图外部引用），按 1/3 余量取 1500 节点，约 20 轮（实测 20 轮 HTML 约 20KB）。

## 许可

MIT
