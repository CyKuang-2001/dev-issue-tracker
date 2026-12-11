---
name: dev-issue-tracker
description: "记录开发过程中的问题与修复方案。在开发/调试中只要识别到问题或 bug（报错、异常、功能缺陷、行为不符预期、测试失败等）就自动触发记录——只改代码、不部署，累积后一次性部署，输出 HTML 文档供用户手动验证，再逐项销项；未修复的问题重新排查并作为新一轮记录。Track dev issues and fixes: auto-triggers whenever a problem or bug is identified during development (errors, exceptions, defects, failing tests) — log it without deploying, then batch-deploy once, output an HTML page for manual verification, resolve items one by one or flow unresolved ones into a new round. Use whenever a problem or bug is spotted while coding, when the user reports or describes an issue or a fix, when a deploy instruction is given, or when verification feedback arrives (resolved / flowed)."
---

# 开发问题记录与批量部署验证

## 目的

解决"改一个问题 → 重新部署 docker+k3s 环境（耗时且阻塞）→ 才能验证"的低效循环。本技能把流程改成：**记录问题（只改代码，不部署）→ 累积 → 一次性部署 → 输出文档交给用户手动验证 → 逐项销项 / 流转到下一轮**。每轮可包含多个问题，测试反馈后通过的销项、未通过的流转到新一轮。

## 何时使用（自动触发）

**首要触发条件：开发过程中只要识别到问题或 bug，就自动记录，无需用户主动要求。** 这里的问题包括但不限于：

- 代码报错、异常、构建/测试失败。
- 功能缺陷、行为与预期不符、界面异常。
- 用户报告或描述的现象（哪怕只是"这里好像不对"）。
- 排查后确认是问题、并给出了修复方案的场景。

也就是说，只要你判断"这是一个需要修的问题"，就进入本技能的记录流程（阶段 B），而不是等用户说"帮我记一下"或"攒够了再部署"。

**其它触发条件（流程推进类）：**

- 用户给出部署指令（"部署吧""可以部署了"）→ 进入阶段 C。
- 用户反馈验证结果（哪些已修复、哪些未修复）→ 进入阶段 D，销项或流转。
- 用户提到问题记录、开发问题文档、逐项销项、批量部署验证等 → 直接进入相应阶段。

> 注意：本技能的价值在于"避免每改一个问题就重部署一次"，但**触发不以此为前提**。即使部署很快、用户没抱怨过，只要开发中有问题被识别，就应记录。

## 核心原则（不可违背）

1. **默认不部署**：用户未明确给出部署指令前，只修改代码、只记录问题，绝不执行任何部署命令。
2. **状态由用户确认**：Agent 不得自行宣称 bug 已修复。只有用户明确反馈"已修复/验证通过"，才可销项。
3. **五态依次推进，不可跳级**：每个问题严格按 `📝 方案已出未执行(proposed)` → `⏳ 方案已执行待部署(fixed)` → `🚀 已部署待验证(deployed)` → `✅ 已解决(verified)` 或 `↪️ 流转下一轮(flowed)` 流转。`add` 记录后是 proposed；**代码改完必须 `execute` 标为 fixed，才能 `deploy`**；`deploy` 只处理 fixed（含旧 pending），proposed 会被跳过并提示。
4. **只有部署验证后才能进入下一轮**：进入下一轮的唯一条件是——本轮已部署、且用户已给出验证反馈。部署前发现新问题、用户让"再改改"，都属于本轮内的继续修改：**追加到当前未部署轮次（`add --round N`），绝不建新轮、绝不销项/流转**。脚本会在 `next`/`flow` 时硬校验，若目标轮仍含 proposed/fixed（未部署）问题会直接拒绝。
5. **流转留痕**：未修复的问题不覆盖旧记录——原问题标记 `flowed`（流转下一轮），并作为**新轮次**置顶记录（带来源与新方案）。此规则同样只在部署验证后生效。
6. **文档单一、物理隔离**：每个项目根目录下用 `.dev-issues/<作用域>/` 存放状态（文档、HTML、归档、配图、配置全在内）。`project_dir` 隔离项目，作用域（默认当前会话 ID）隔离会话，互不串记录。详见"对话间隔离"。
7. **简洁明了**：每个问题一段话描述现象 + 原因，多问题拆分，配图附在对应问题下。
8. **HTML 交付**：用户查看的是生成的 `DEV_ISSUES.html`（排版清晰、状态可视化、秒级时间、配图点击放大、多图左右滑动卡片），MD 是机器管理真源。每次记录/执行/部署/销项后都要重新生成 HTML。
9. **时间精确到秒（轮次 + 每个问题）**：轮次锚点带 `time:`；每个问题锚点带 `time:`（创建）和 `done:`（状态处理时间）。HTML 按轮次时间从近到远排列，并逐条显示每个问题的创建/处理时间。
10. **存档防卡顿**：主文档只保留最近 N 轮（默认 20，可在 `.dev-issues.json` 配置 `keep`），更早轮次自动移入 `archive/DEV_ISSUES_ARCHIVE.md`。

## 工具：issue_tracker.py

所有文档写操作通过 `scripts/issue_tracker.py` 完成（幂等、状态可靠）。脚本位于**本技能目录**下，记为 `$TRACKER`：

```
<技能目录>/scripts/issue_tracker.py
```

`<技能目录>` 是你安装本技能的位置，例如 `~/.claude/skills/dev-issue-tracker/`、`.agents/skills/dev-issue-tracker/`、`~/.workbuddy/skills/dev-issue-tracker/` 等（见 `references/installation.md`）。为方便调用，可先设好变量：

```bash
TRACKER="<技能目录>/scripts/issue_tracker.py"
```

用 `python3 "$TRACKER" <子命令> <项目目录> [--scope <作用域>] [参数]` 调用。所有命令都输出 JSON（`ok` 表示成功）。**本技能只依赖 Python 3 标准库，无需安装任何第三方包。**

## 对话间隔离（避免串记录）

所有状态文件不再直接放在项目根，而是统一放到物理隔离目录：

```
<项目根>/.dev-issues/<作用域>/
  ├── DEV_ISSUES.md        记录真源
  ├── DEV_ISSUES.html      展示页
  ├── archive/DEV_ISSUES_ARCHIVE.md
  ├── assets/dev-issues/   配图
  └── .dev-issues.json     存档配置（可选）
```

- **项目隔离**：靠 `project_dir` 参数，不同项目的目录天然不同。
- **会话隔离**：靠 `--scope` 作用域。默认取当前会话 ID（依次探测 `CODEBUDDY_SESSION_ID`、`CLAUDE_SESSION_ID`、`CURSOR_SESSION_ID`、`GEMINI_SESSION_ID`、`CODEX_SESSION_ID`、`WORKBUDDY_SESSION_ID` 等环境变量），同一会话内稳定、不同会话不同，因此不同对话不会串记录。若当前 harness 未提供会话 ID 环境变量，可显式传 `--scope myfeature` 手动分组。详见 `references/installation.md` 的会话隔离一节。
- 每个 `init`/`add`/`html` 的 JSON 输出都带 `scope` 与 `state_root`，便于核对当前操作落在哪个隔离目录。
- 迁移：旧版直接放在项目根的 `DEV_ISSUES.md` 不再被读取；如需沿用，可手动把旧文件复制到 `.dev-issues/<对应作用域>/DEV_ISSUES.md`。

| 子命令 | 用途 | 关键参数 |
|--------|------|----------|
| `init` | 初始化隔离目录内的 `DEV_ISSUES.md`（已存在则不动） | — |
| `add` | 追加一轮问题记录（新轮次置顶），初始状态 `proposed` 方案已出未执行 | `--issues '<JSON数组>'`，可选 `--title`、`--round` |
| `list` | 列出轮次与问题状态（JSON） | — |
| `execute` | 代码改完后，将问题从 `proposed` 标记为 `fixed`（方案已执行待部署） | `--round N --issues '1,3'` |
| `deploy` | 部署前将指定轮次标记为 deployed（只处理 fixed，跳过 proposed） | `--round N` |
| `next` | **进入下一轮（推荐主命令）**：当前轮**已部署**且所有问题都有反馈后，一步完成销项/流转 + 开启新轮次；未部署轮次会被拒绝 | 见下方"next 命令" |
| `resolve` | 兼容旧命令：仅将问题标记为 verified（建议改用 `next`） | `--round N --issues '1,3'` |
| `flow` | 兼容旧命令：仅流转单个问题并建轮（建议改用 `next`，避免重复建轮） | `--round N --issues '2'`，可选 `--title`、`--new-issues` |
| `rework` | 兼容旧命令：仅标记 flowed，不生成新轮次 | `--round N --issues '2'` |
| `image` | 保存配图并返回相对路径（可多次调用，一个问题可配多张图） | `--source <原图路径>`，可选 `--name` |
| `html` | 由 MD 生成 `DEV_ISSUES.html` 展示页 | 可选 `--project <项目名>` |

**所有子命令都接受可选 `--scope <作用域>`**：默认当前会话 ID，用于会话间物理隔离；多个会话/多个功能分支可各用各的作用域，绝不串记录。

### next 命令（进入下一轮）

**这是流程主命令**：用户给出测试反馈、且当前轮所有问题都有反馈时，必须执行 `next` 开启新一轮，不能停在原地。它一步完成：已修复问题销项、未修复问题流转到新轮次（带来源与新方案）、新发现的问题一起并入新轮次。

> **前置校验（硬性）**：目标轮次必须已部署（`deployed` 或含流转），且不含 `pending` 问题。若把未部署轮次传给 `next`（典型场景：部署前发现问题让再改），命令会直接拒绝。此时应回到阶段 B，用 `add --round N` 把修改追加到当前 pending 轮次，等部署验证后再走 `next`。

```bash
python3 "$TRACKER" next <项目目录> \
  --resolved '1' \
  --issues '2,3' \
  --new-issues '[{"title":"...","desc":"...","solution":"新方案"}, ...]' \
  --append-issues '[{"title":"开发中新问题","desc":"...","solution":"..."}]' \
  --title '第 N 轮'
```

- `--resolved`：本轮判定为**已修复**的问题序号（逗号分隔），执行销项，不进新轮次。
- `--issues`：本轮**未修复**的问题序号（逗号分隔），流转进入新轮次（必须给新方案）。
- **两者合起来必须覆盖当前轮全部问题**，否则命令拒绝执行并列出未反馈的问题——这正是"当前轮次问题都有反馈才进入下一轮"的保证。
- `--new-issues`：与 `--issues` 一一对应的 JSON 数组，每项含 `title/desc/solution/image/images`；省略时自动复制旧问题内容、方案留占位符。
- `--append-issues`：新轮次中同时登记的开发中新发现问题，与流转问题一起作为下一轮循环。
- `--title`：新轮次标题，可省略。
- `--round`：当前轮次，省略则自动选最新的已部署/含流转轮次。
- **即使全部修复、没有未修复问题**，也会创建一个空的新轮次承接后续新问题——保证"反馈 → 下一轮"必然发生。
- 之前已用兼容命令 `resolve`/`flow` 单独处理过的问题，其状态会被 `next` 自动沿用归类；但仍建议整个流程只用 `next`，不要混用，以免重复建轮。

`html` 命令在每次 `add`/`deploy`/`next` 之后都要执行，确保展示页与状态同步。生成后把 `DEV_ISSUES.html` 展示给用户查看（在工作区中打开该文件，或用当前 harness 提供的文件展示/预览能力；若没有此类能力，直接告知用户文件路径）。

`--issues` 的 JSON 数组元素格式（`solution` **必填**，记录问题时必须同步给出修复方案；脚本会校验，缺失则拒绝写入）：
```json
[
  {
    "title": "问题简短标题",
    "desc": ["步骤1：如何定位到问题", "步骤2：分析根因", "步骤3：确认修复方向"],
    "solution": ["改了哪个文件/做了什么事一", "改了哪个文件/做了什么事二"],
    "images": ["assets/dev-issues/1.png", "assets/dev-issues/2.png"]
  },
  {"title": "另一个问题", "desc": "单段文字描述", "solution": "单段方案文字", "image": "assets/dev-issues/3.png"}
]
```
> **分点排版**：`desc`（思考过程）与 `solution`（方案）都支持两种写法——单个字符串（旧格式，原样显示一段话）或**字符串数组（推荐，按 1、2、3 分点渲染）**。`desc` 数组在 HTML 里显示为「思考过程」分步列表；`solution` 数组显示为「方案 · 做了哪些事」列表。多步骤思考、多事项方案请优先用数组分点，便于用户逐条核对。
> **方案必填**：每个问题都必须带非空的 `solution` 字段。排查出问题后先把方案写进 `solution`，再调用 `add`；不要把方案混进 `desc`，否则 HTML 配图下方的方案区会空白。旧记录/漏记方案时，HTML 会在方案区显示醒目的「⚠️ 未记录修复方案」占位，提示补齐。
图片字段二选一：`image`（单图，字符串）或 `images`（多图，字符串数组）。两者可同时给，会合并去重。**多图时 HTML 自动渲染成可左右滑动的卡片**（按钮 / 触摸滑动 / 圆点指示），点击任意图进入灯箱后还可用 ←/→ 或按钮切换、滚轮缩放、拖动平移。无图则省略这两个字段。

`flow` 的 `--issues` 是原轮次中要流转的问题序号（如 `'2'` 或 `'1,3'`）；`--new-issues` 是与之一一对应的 JSON 数组，每项含 `title/desc/solution/image/images`，可附 `source` 覆盖默认来源文本。省略 `--new-issues` 时，脚本自动从原问题复制标题/描述/全部配图，方案留占位符「（待补充新方案）」由 Agent 补齐后写回。**实际使用中应先排查出新方案，再带 `--new-issues` 执行 flow**，确保一次到位。

## 工作流程

### 阶段 A：首次使用（初始化）

1. 确认当前项目根目录（默认是工作区，若用户指定其他目录以其为准）。
2. 执行 `python3 $TRACKER init <项目目录>`（默认按当前会话 ID 建隔离目录）。
3. 存档轮次默认 20。若用户希望调整，在隔离目录 `<项目根>/.dev-issues/<scope>/` 下写 `.dev-issues.json`，内容如 `{"keep": 30}`。
4. 若项目尚无可识别的部署方式，可记在心里，等部署阶段再查找。

### 阶段 B：开发/修 bug（高频，默认不部署）

每次用户报告一个问题，或部署前用户要求"再改改"：

1. 排查并给出修复方案，**直接修改项目代码**。方案必须写进该问题的 `solution` 字段，与 `desc` 描述分开——不要把方案混进描述里（脚本会校验 `solution` 非空，缺失则拒绝记录）。
2. 用 `add` 追加记录，状态为 `proposed`（方案已出未执行）。若当前存在未部署轮次（`list` 中轮次状态为 `proposed`/`fixed`），**必须追加到该轮次**（传 `--round N`），不要新建轮次；否则新建轮次。
3. 用户发来截图时：先确定图片在对话中的本地路径，执行 `image --source <路径>` 存入项目，拿到相对路径后填入该问题的 `images` 数组（多张图就调用多次、依次填入）。图片较多时 HTML 会渲染成可左右滑动的卡片。
4. **代码改完后执行 `execute --round N --issues '序号'`，把问题标记为 `fixed`（方案已执行待部署）**；只有 fixed 的问题才能在阶段 C 被部署。若问题还没真正改完，保持 proposed，不要 execute。
5. **不部署、不建新轮、不销项**：即使问题改了多遍、用户反复要求修改，只要还没部署验证，就一直留在当前未部署轮次里补充记录。向用户简要确认"已记录并改好代码，未部署"。
6. **绝不因为"又发现/又改了问题"而调用 `next`/`flow` 建新轮**——那是部署验证反馈后才做的事（阶段 D）。脚本对未部署轮次的 `next`/`flow` 会直接报错拒绝，若报错说明流程走错，应回到本阶段用 `add --round N` 处理。

### 阶段 C：用户下达部署指令

用户明确说"部署""可以部署了""部署吧"等：

1. **先确认本轮所有问题都已 `execute`（状态 fixed）**。若有 `proposed`（方案未执行）的问题，`deploy` 会跳过它们并给出提示——应先回阶段 B 改完代码并执行 `execute`，或明确知道这些问题本次不部署。
2. 在项目内查找部署脚本：依次检查 `deploy.sh`、`Makefile`、`docker-compose.yml`、`Dockerfile`、k3s/kubectl 相关 `.yaml`、README 的部署章节等。
3. 确认部署命令。**找不到或不确定时，先向用户询问确切命令**，不要猜测执行。
4. 执行部署命令，等待完成。
5. 部署成功后执行 `deploy --round N` 更新状态（只把 fixed 问题标为 deployed）。
6. 执行 `html --project <项目名>` 生成展示页。
7. **把 `DEV_ISSUES.html` 展示给用户**，请其手动测试（页面含秒级时间、状态徽章、配图、统计卡片）。用当前 harness 提供的文件展示/预览能力打开；若没有此类能力，直接告知用户文件路径（位于 `<项目根>/.dev-issues/<scope>/DEV_ISSUES.html`）。

### 阶段 D：用户验证反馈 → 进入下一轮（必经）

**前提：本轮已部署（阶段 C 已执行 `deploy`），且用户已给出验证反馈。** 未部署的轮次绝不进入本阶段——部署前发现/修改的问题属于阶段 B，留在本轮。

**核心规则：本轮所有问题都有反馈后，必须立即执行 `next` 开启新一轮。** 不要停在原地，也不要只销项不建轮——"部署 + 验证反馈 → 下一轮"是这个技能闭环的关键。

1. 收集当前轮每个问题的测试结果，判断"已修复"或"未修复"。若用户只反馈了一部分，**先追问剩余问题的结果**，凑齐后再进入下一步。
2. 对未修复的问题，重新排查，给出**与旧方案不同**的新方案（说明旧方案为何无效）。
3. 执行 `next`，一步完成本轮收尾和下一轮开启：
   ```bash
   python3 "$TRACKER" next <项目目录> \
     --resolved '已修复序号' \
     --issues '未修复序号' \
     --new-issues '[{"title":"...","desc":"...","solution":"新方案"}, ...]' \
     --append-issues '[{"title":"开发中新问题","desc":"...","solution":"..."}]' \
     --title '第 N 轮'
   ```
   `--resolved` 与 `--issues` 合起来必须覆盖本轮全部问题；若遗漏，命令会拒绝并提示未反馈的问题。即使全部修复也要执行 `next`（会建空轮次承接后续问题）。
4. 执行 `html` 生成展示页，把 `DEV_ISSUES.html` 展示给用户。
5. 回到阶段 B：在新轮次里只改代码、记录开发中新发现的问题（此时 `add` 会自动追加到这个 pending 轮次），等待下一次部署指令，回到阶段 C。

> 流转后原轮次里的问题保留为 `flowed`（状态徽章「↪️ 已流转到下一轮」），新轮次里的问题为 `pending`，两者通过来源文本互相印证。开发中新发现的问题与新轮次流转问题一起，作为下一轮循环。

> 全程用 `list` 随时核对状态，确保没有重复记录或漏销项。

## 文档格式细则

见 `references/doc-format.md`（状态锚点、轮次置顶、简洁要求、流转规则、配图规范）。模板见 `assets/round-template.md`。

## 跨 harness 适配

本技能遵循开放的 Agent Skills 结构（`SKILL.md` + `scripts/` + `references/` + `assets/`），可被 Claude Code、Codex CLI、Cursor、GitHub Copilot、Gemini CLI、DeepSeek Harness (dsh)、WorkBuddy 等多种 harness 使用。安装目录、软链统一方案、无自动触发时如何显式引用、会话隔离的处理，见 `references/installation.md`。

状态共五态：`proposed` 方案已出未执行 / `fixed` 方案已执行待部署 / `deployed` 已部署待验证 / `verified` 已解决 / `flowed` 流转下一轮。旧文档的 `pending` 自动归一为 `fixed`、`rework` 归一为 `flowed`。**轮次状态是整轮总览，与单个问题状态是两个层次**：全部问题同一状态时轮次取该状态（HTML 显示「全部未执行/全部待部署/全部待验证/全部已解决/全部已流转」）；多种状态并存时轮次为 `mixed`（HTML 显示「🔄 进行中」并附状态分布）。每个问题和轮次各自带状态徽章，互不冲突。轮次状态由脚本在 `add`/`execute`/`deploy`/`next` 后自动重算。

每个问题的时间节点由脚本自动写入锚点：`time:` 为创建时间（`add`/`flow`/`next` 时），`done:` 为处理时间（`deploy`/`resolve`/`flow`/`next`/`rework` 时）。HTML 逐条显示「🕐 创建 …」与「✅ 处理 …」，不要手改。

## 注意事项

- 不要擅自执行 `deploy`、`kubectl apply`、`docker compose up` 等部署动作，除非用户明确指令。
- 部署命令因项目而异，务必从项目实际脚本读取，无法确认时询问用户。
- 每轮内容保持简洁：一个问题描述尽量一段话；多个问题必须拆分编号；配图必须挂在对应问题项下。
- `round`/`issue` 状态标记是机器锚点，禁止手改或删除。
- 记录问题时保留用户原话中的关键现象，便于后续验证对照。
- 主文档超过 `keep` 轮时脚本自动归档最旧轮次到 `archive/DEV_ISSUES_ARCHIVE.md`，无需手动干预，也不要从归档里改动状态。
- 交付给用户看的永远是 HTML；MD 只作为脚本管理状态的真源，一般不直接展示。
- HTML 按轮次时间由近及远排列，秒级时间来自轮次锚点，不要手改时间。
