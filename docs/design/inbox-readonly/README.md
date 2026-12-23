# 收件箱 WhatsApp 会话只读的视觉稿

> 状态：**已确认**（Kelvin 2026-12-24，原话「确认，合并」，PR kelvinpang90/acuven_crm_demo#362）。给 CRM-TASK-114 用；去掉哪些、留下哪些以 [chatbot-workbench.md](../../chatbot-workbench.md) 第六节与第十八节第 3 条为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `whatsapp-desktop`、`whatsapp-desktop-en`、`whatsapp-phone`、`whatsapp-phone-en` | WhatsApp 会话：底部的回复框换成一行提示加「去回复」；头部没有认领、交还，列表没有「正在处理」小标 |
| `no-button-desktop`、`no-button-phone` | 「去回复」不显示时（工作台没配置）：头部与底部都没有按钮，提示照样在 |
| `opening-desktop` | 点了「去回复」、还在取链接：两个按钮一起变灰 |

## 照着做时的规则

- 颜色、圆角与按钮都是项目现有的（`tailwind.config.js`、`index.css`）；`inbox-readonly.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 底部一行：左边提示，右边按钮，放不下时按钮换到下一行；上边线与内边距同现在的回复框。按钮与头部那个样式相同（`btn-primary text-xs`）。
- 历史客服消息没有确认的，只显示「未确认送出」，没有「重试」。
- 侧栏、底部导航、筛选、消息气泡、会话简报、转派与手机上的「返回」都照现状；邮件会话不变，所以没有画。
- 画板里的姓名与内容都是编的；按钮点了没有反应。

## 文案

| 位置 | 中文 | 英文 |
|---|---|---|
| 底部提示（新增） | 回复请到工作台 | Reply to WhatsApp messages in the workbench |
| 按钮（现有的 `workbenchReply`） | 去回复 | Reply in workbench |
