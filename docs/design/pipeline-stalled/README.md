# 漏斗停滞标记的视觉稿

> 状态：**已确认**（Kelvin 2027-01-01，选「都按建议，批准」）。流程、接口与规则以 [pipeline-stalled.md](../../pipeline-stalled.md) 为准，这里只管外观与文案。

![桌面](reference/desktop.png)

![手机](reference/phone.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `default-desktop`、`default-desktop-en`、`default-phone`、`default-phone-en` | 经理与管理员打开漏斗：停滞的卡片多一行天数，筛选行多一个开关 |
| `sales-desktop`、`sales-phone` | 销售看到的，没有负责人下拉 |
| `stalled-desktop`、`stalled-phone` | 打开「只看停滞」 |
| `loading-desktop`、`loading-phone` | 刚打开开关、新结果还没回来：原来的画面变淡 |
| `empty-desktop`、`empty-phone` | 没有停滞的单 |
| `failed-desktop`、`failed-phone` | 载入失败 |

## 照着做时的规则

- 颜色、圆角、按钮与下拉都是项目现有的。天数那一行用 Tailwind 自带的 `amber-700`，字号与粗细同「已过预计成交日」。`pipeline-stalled.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 天数那一行放在预计成交日下面；没有日期就直接在负责人下面。
- 开关是 `button`，用 `aria-pressed` 表示开没开；打开时的边框、文字与底色同选了值的下拉。
- 桌面：开关排在最后一个下拉右边，宽度随文字，高度同下拉；放不下时换行。
- 手机：下拉每行两个。经理与管理员的开关独占一行；销售的「预计成交日」不再独占一行，与开关并排。都至少 44px 高。
- 手机画板画的是往右滚到「跟进中」的样子，第一栏仍是「潜在客户」。
- 载入、没有符合条件的、载入失败三种状态沿用现有的样子，不另做。侧栏与底部导航照现状。
- 画板里的姓名、公司与数字都是编的；按钮点了没有反应。

## 文案

放在 `common.json`：开关是已有的 `pipelineFilter` 里的 `stalledOnly`，天数是新的对象 `dealIdle` 里的 `days`。

| 位置 | 中文 | 英文 |
|---|---|---|
| 开关 | 只看停滞 | Stalled only |
| 卡片 | 已 {{days}} 天没有进展 | No progress for {{days}} days |
