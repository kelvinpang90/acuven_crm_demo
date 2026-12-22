# 丢单原因的视觉稿

> 状态：**已确认**（Kelvin 2026-12-22，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#340）。流程、接口与规则以 [deal-lost-reason.md](../../deal-lost-reason.md) 为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `pipeline-desktop`、`pipeline-phone` | 漏斗：「已流失」一栏的卡片多一行原因，没填的是灰字 |
| `dialog-desktop`、`dialog-desktop-en`、`dialog-phone`、`dialog-phone-en` | 拖到「已流失」后弹出的框；手机是从底部升起的那种；卡片还留在原来那一栏，变淡 |
| `dialog-no-reason` | 没选原因就确认 |
| `dialog-other-no-note`、`dialog-other-no-note-phone` | 选了「其他」却没写说明 |
| `dialog-failed` | 保存失败，填好的内容还在 |
| `edit-lost-desktop`、`edit-lost-phone` | 商机弹窗：状态是「已流失」时多出原因与说明；中间滚动，按钮固定。没选原因、没写说明与保存失败的提示和弹出框相同 |
| `contact-desktop`、`contact-phone` | 客户详情：商机列表显示原因与说明；新建商机的状态没有「已流失」 |
| `analytics-desktop`、`analytics-desktop-en`、`analytics-phone` | 数据分析页：「丢单原因」一张卡，以及改过的名称和「累计」说明 |
| `analytics-empty` | 所选天数内没有丢单 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）；`lost-reason.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 弹出框用现有的 `Modal`（手机自动变成底部升起）；商机弹窗保留自己现在的外框。原因与说明做成一个组件，两处共用。
- `Modal` 的桌面版不限高也不滚动，手机横屏时会用到它：弹出框的内容自己限高、中间滚动，按钮始终看得到。
- 商机弹窗的画板没画「AI 下一步建议」（已流失时本来就不显示）与经理、管理员才有的负责人下拉，两样都保留，放在中间滚动的那一段里。
- 原因是一组单选，用真正的单选框，键盘能选；错误提示与对应的框关联，读屏能读到。
- 横条只用一种蓝色，长度按单数、最长的一条撑满；「未填写」是灰色。名称、单数、占比、金额都直接写出来，不靠颜色区分，也不用悬停。手机上不显示占比。
- 侧栏、底部导航、转化趋势、渠道分布、销售排名与客户详情里略去的部分都照现状。
- 画板里的姓名、公司与数字都是编的；按钮点了没有反应。

## 文案

| 位置 | 中文 | 英文 |
|---|---|---|
| 弹出框标题 | 标记为已流失 | Mark as lost |
| 标题下一行 | 客户名 · 商机标题 · 金额（没有标题就省去） | 同左 |
| 原因 | 为什么丢了这一单 | Why was this deal lost? |
| 七种原因 | 价格太高／选了别家／没有预算／不需要了或暂缓／产品或服务不合适／联系不上／其他 | Price too high / Chose a competitor / No budget / No longer needed or on hold / Not the right fit / Can't reach them / Other |
| 说明 | 补充说明（选填）；选「其他」时为（必填） | Note (optional) / Note (required) |
| 按钮 | 取消／确认流失 | Cancel / Mark as lost |
| 没选原因 | 请选一个原因 | Choose a reason |
| 「其他」没写说明 | 选了“其他”，请写一句说明 | You chose Other. Add a short note. |
| 保存失败 | 没有保存成功，请再试一次 | Not saved. Please try again. |
| 卡片与商机列表，没有原因 | 未填写原因 | No reason given |
| 数据分析页，卡片标题 | 丢单原因 | Why deals were lost |
| 卡片右上 | 最近 {{days}} 天丢了 {{count}} 单，共 {{amount}} | {{count}} deals lost in the last {{days}} days, {{amount}} in total；一单时为 1 deal lost … |
| 横条后的单数 | {{count}} 单 | {{count}} |
| 没填的一行 | 未填写 | Not filled in |
| 六个汇总数字上方 | 累计，不随天数变化 | All time, not affected by the days selected |
| 原「总客户」「新增客户」 | 总商机／新增商机 | Total deals / New deals |
