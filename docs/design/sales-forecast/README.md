# 成交预测的视觉稿

> 状态：**已确认**（Kelvin 2026-12-27，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#426）。流程、接口与规则以 [sales-forecast.md](../../sales-forecast.md) 为准，这里只管外观与文案。

![桌面](reference/desktop.png)

![手机](reference/phone.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `dashboard-desktop`、`dashboard-desktop-en`、`dashboard-phone`、`dashboard-phone-en` | 经理的看板，多一张「成交预测」；管理员的相同，只是范围不同 |
| `dashboard-sales-desktop` | 销售的看板：本月已超过目标 |
| `dashboard-first-day-desktop`、`dashboard-first-day-phone` | 刚上线，旧商机都没有日期 |
| `dashboard-failed-desktop`、`dashboard-failed-phone` | 只有预测没有载入成功 |
| `edit-desktop`、`edit-invalid-desktop`、`edit-phone` | 商机弹窗多一项「预计成交日」；日期只填了一半（年份不对时位置与颜色相同，只换文字） |
| `contact-desktop`、`contact-phone` | 客户详情：「新建商机」多一项，商机列表写日期 |
| `pipeline-desktop` | 漏斗：卡片写日期，过期的红字；筛选多一个下拉 |
| `pipeline-overdue-desktop`、`pipeline-overdue-phone` | 从看板点「已过期」过来的漏斗 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）。新用到的只有 Tailwind 自带的 `emerald-600`（已成交的条）与 `red-700`（已过期的字）。`sales-forecast.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 横条用普通的 `div` 画，不用图表库。三个月用同一个刻度，最长的一条（合计或目标，取最大的）是整宽；全是 0 时只画灰底。两段颜色之间留 2px；目标是 2px 的深色竖线，上下各超出 4px。横条对读屏隐藏，下面的文字已经写全。
- 大数字后面写它是什么：本月有已成交的写「已成交加预计」，其余写「预计」。
- 明细只列有单的行，顺序是已成交、谈判中、跟进中、潜在客户。一行都没有就写「还没有预计在这个月成交的单」。
- 三个月在 1280px 以上并排，更窄就上下排。手机上能点的都至少 44px 高。
- 载入时用现有的占位条，只占这一张卡片。载入失败用 `role="alert"`。
- 月份名用 `Intl.DateTimeFormat` 按界面语言写，不写进文案。
- 日期框用浏览器自带的 `type="date"`，画板里写成文字只是示意；各浏览器的样子不同。
- 漏斗筛选行：桌面四个下拉都是 168px，放不下时换行；手机上每行两个，销售没有负责人下拉，第三个独占一行。
- 侧栏、底部导航、看板其他部分都不改，画板里只画了轮廓。画板里的姓名、公司与数字都是编的；按钮点了没有反应。

## 文案

看板的放在 `dashboard.json` 的 `forecast` 里。日期相关的放在 `common.json`：弹窗、卡片与客户详情用新的对象 `dealCloseDate`，筛选用已有的 `pipelineFilter`。英文分单复数的用 `_one`、`_other`，照 `dashboard.json` 的 `lostReasonsSummary`。阶段名用现有的 `statusLabels`。

| 位置 | 中文 | 英文 |
|---|---|---|
| 卡片标题 | 成交预测 | Sales forecast |
| 说明（三个比例取自接口） | 预计按阶段打折：谈判中 {{negotiating}}%、跟进中 {{following}}%、潜在客户 {{lead}}%，是定的比例，不是统计出来的 | Expected amounts are weighted by stage: Negotiating {{negotiating}}%, Following {{following}}%, Lead {{lead}}%. Set rates, not measured ones |
| 图例 | 已成交 / 预计 / 目标 | Won / Expected / Target |
| 月份 | 本月 / 下个月 / 再下个月 | This month / Next month / Month after next |
| 大数字后面 | 已成交加预计 / 预计 | won plus expected / expected |
| 目标 | 目标 {{amount}} / 没设目标 | Target {{amount}} / No target set |
| 差多少 | 离目标还差 {{amount}} / 超出目标 {{amount}} / 刚好到目标 | Short of target by {{amount}} / Over target by {{amount}} / Right on target |
| 明细 | {{count}} 单 | {{count}} deal / {{count}} deals |
| 没有单 | 还没有预计在这个月成交的单 | No deals expected to close this month |
| 去漏斗 | 看这 {{count}} 单 › | View this deal › / View these {{count}} deals › |
| 下面一行 | 没有算进上面的预测： | Not counted above: |
| 已过期 | 已过期 {{count}} 单，{{amount}} › | {{count}} overdue, {{amount}} › |
| 没填日期 | 没填日期 {{count}} 单，{{amount}} › | {{count}} without a date, {{amount}} › |
| 更晚 | 更晚 {{count}} 单，{{amount}} › | {{count}} later, {{amount}} › |
| 载入失败 | 没有载入成功，请再试一次　[重试] | Couldn't load. Please try again.　[Retry] |
| 弹窗 | 预计成交日 | Expected close date |
| 客户详情的新建商机 | 预计成交日（可以不填） | Expected close date (optional) |
| 日期只填了一半 | 日期没有填完整 | Enter the full date |
| 年份不对 | 年份要在 2000 到 2099 之间 | The year must be between 2000 and 2099 |
| 客户详情新建失败 | 没有保存成功，请再试一次（现有的 `lostReason.saveFailed`） | Not saved. Please try again. |
| 卡片与列表 | 预计成交 {{date}} / 已过预计成交日 {{date}} | Expected {{date}} / Overdue since {{date}} |
| 漏斗筛选，读屏名称 | 预计成交日 | Expected close date |
| 漏斗筛选的选项 | 全部日期 / 已过期 / 本月 / 下个月 / 再下个月 / 更晚 / 没填日期 | All dates / Overdue / This month / Next month / Month after next / Later / No date |
