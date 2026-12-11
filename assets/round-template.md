<!-- 记录问题必须同步给出方案：每个问题的 - 方案：不可省略，且不要把方案混进标题描述里。
     写入端 add 会校验 solution 非空；漏记时 HTML 方案区显示「⚠️ 未记录修复方案」占位。 -->

## <时间/主题 · YYYY-MM-DD HH:MM:SS> · 第 N 轮

<!-- round:N status:proposed time:YYYY-MM-DD HH:MM:SS -->

1. <!-- issue:N-1 status:proposed time:YYYY-MM-DD HH:MM:SS --> **<问题标题>**
   - 思考：步骤1：如何定位到问题
   - 思考：步骤2：分析根因
   - 思考：步骤3：确认修复方向
   - 配图：![问题标题](assets/dev-issues/<文件名>.png)
   - 配图：![问题标题 2](assets/dev-issues/<文件名2>.png)   <!-- 一个问题可多行配图；HTML 多图渲染为左右滑动卡片 -->
   - 方案：改了哪个文件 / 做了什么事一
   - 方案：改了哪个文件 / 做了什么事二   <!-- 多行 - 思考：/- 方案：= 按 1、2、3 分点渲染；单行则显示一段话 -->

2. <!-- issue:N-2 status:fixed time:YYYY-MM-DD HH:MM:SS done:YYYY-MM-DD HH:MM:SS --> **<问题标题>** — <一段话描述现象与原因>
   - 方案：<简洁的修复方案>   <!-- 状态 fixed = 已 execute、方案已执行待部署 -->

---

<!-- 从上一轮流转来的问题示例：原问题在原轮次标记为 status:flowed 且带 done: -->
## <流转主题 · YYYY-MM-DD HH:MM:SS> · 第 N+1 轮

<!-- round:N+1 status:proposed time:YYYY-MM-DD HH:MM:SS -->

1. <!-- issue:(N+1)-1 status:proposed time:YYYY-MM-DD HH:MM:SS --> **<问题标题>** — <一段话描述现象与原因>
   - 来源：由第 N 轮 N-2 流转（原方案：<旧方案>，无效原因：<说明>）
   - 配图：![问题标题](assets/dev-issues/<文件名>.png)
   - 方案：<新的修复方案>

---

<!-- 五态流转：proposed(方案已出未执行) --execute--> fixed(方案已执行待部署) --deploy-->
     deployed(已部署待验证) --验证通过--> verified(已解决) / --未通过--> flowed(流转下一轮) -->
