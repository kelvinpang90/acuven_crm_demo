# 第 4 阶段：收件箱只读、回复归工作台：CRM 侧设计

> 版本：0.2｜2026-12-10｜状态：**已批准**（Kelvin 2026-12-10 批准，原话「批准，都按建议」，PR kelvinpang90/acuven_crm_demo#288；第十三节 Q1 至 Q5 全部按建议）。本阶段任务的设计闸门引用 #288；设计一变，批准作废。
> 版本经过：0.1 写完后做了一次独立冷审，结论是修后可送：照原文实现会出错 6 处（负责人时刻按联系人算、Chatbot 却按访客取舍，同号码多个联系人时永久错位；部署间隙建的联系人没有设定时刻、应答永远不带负责人；两个删除任务互相依赖没写先后、文件清单不够；通知要用的签名函数会被删除任务一起删掉；新字段没定长度，超长时丢副本或堵队列；收件箱首页不在前端只读任务的清单里），与 LINK 对不上 5 处，没写死 8 处，小问题 5 处。0.2 全部按它改了，逐条处理记在 `tasks/todo.md`「第 4 阶段设计」。0.1 没有送批准。
> 起因：Kelvin 2026-12-09 定（`acuven_chatbot` 会话）：人工回复界面归顾客侧 Chatbot，自带工作台是**唯一**的回复界面（K-1）；
> CRM 收件箱不再回复，只保留对话正文的只读副本，由 Chatbot 推送，CRM 不改，删除跟着 Chatbot 走（K-2）。
> 上位设计：`acuven_chatbot` 仓库 `docs/product/DESIGN_CRM_LINK.md` 0.3（Kelvin 2026-12-10 批准，PR kelvinpang90/acuven_chatbot#41，`60f2ae1`；下称 **LINK**）。
> LINK 第 8 节列了 CRM 要做的五项，并要求 CRM 登记任务前先按它修订本仓库的对接设计。本文就是这次修订：把五项落到本仓库的表、接口、页面与任务上。
> LINK 已定的内容本文照抄要点、不重新讨论；本文自己定的（LINK 没写到、或要按本仓库现状落地的）编号为 M-1 起，需要 Kelvin 拍板的列在第十三节。
> 3.3 的 `workbench_reply` 字段形状 LINK 没写死，本文定下的就是两个仓库之间的契约：Chatbot 登记 L-T4 时引用它。
> 本文改了本仓库三份已批准的设计：[chatbot-events.md](chatbot-events.md)（第 1 阶段，事件）、[chatbot-replies.md](chatbot-replies.md)（第 2 阶段，发送与交还）、
> [chatbot-phase3.md](chatbot-phase3.md)（第 3 阶段，认领、模板、媒体）。各自哪些节被取代、何时取代，写在那三份文件新加的一节里（本文第十五节汇总）。
> 碰个人数据（销售凭 CRM 身份进工作台看顾客对话、CRM 副本新增工作台回复的正文、副本的删除规则、新增暂存顾客号码的通知队列）→ 走设计闸门：批准后才登记任务、写代码。
> 依据（2026-12-10 只读核对，**都没有运行**）：本仓库 master `0a9fbfb`；`acuven_chatbot` master `60f2ae1` 的 LINK、`DESIGN_WORKBENCH.md`。

---

## 一、做到什么

| # | 项（LINK 第 8 节） | 一句话 | 上线（LINK 第 9 节） |
|---|---|---|---|
| 1 | 收事件 | 认不出的事件类型回 200 `ignored`；消息存对话编号并给旧消息补；收工作台与手机 App 的回复进副本；收 `messages_purged` 按对话删 | 第 1 步，最先上线 |
| 2 | 负责人 | 联系人加毫秒级「负责人设定时刻」；改负责人只走一个函数；收事件的应答带负责人；负责人变了经可重试的队列通知 Chatbot | 第 3 步 |
| 3 | 进入工作台 | CRM 后端签 60 秒一次性令牌；「去回复」按钮在新标签页打开工作台、定位到这段对话 | 第 3 步（地址先留空，第 4 步填上） |
| 4 | 收件箱改只读 | WhatsApp 会话去掉回复框、模板、认领、交还、重试、24 小时窗口、AI 起草回复；保留看、接管与送达状态、简报、翻译、标签、转派 | 第 5 步（第 4 步真机验收通过之后） |
| 5 | 清理 | 认领两列与 `agent_reply` 的处理，在第 4 项之后另外的任务里删 | 第 5 步，Chatbot 删接口之前 |

**不做**：

- 邮件：收件箱的邮件会话照旧能回复（含邮件的 AI 起草与回复框翻译）。K-1 管的是经 Chatbot 收发的 WhatsApp 对话（M-1，Q1）。
- 媒体：第 3 阶段第 4 项的出站媒体随回复框一起作废；入站媒体在 CRM 显示从未登记，要做另写设计，并按 LINK 的副本与删除规则核对（第十五节）。
- CRM 自己的保留期：副本只跟着 Chatbot 删（LINK L-11）。
- CRM 停用用户时通知工作台（LINK L-9）；把工作台嵌进 CRM 页面（LINK L-6）。

## 二、已定的（照 LINK）与本文定的

LINK 里约束 CRM 的决定（不在本文讨论）：

| LINK | 对 CRM 的要求 |
|---|---|
| L-3 | 负责人以 CRM 为准：收事件的应答带回负责人；CRM 改负责人时调 Chatbot 的新接口通知；Chatbot 按 CRM 给的时刻只认不更旧的 |
| L-6、L-7 | 「去回复」在新标签页打开工作台，不用 iframe；CRM 后端签 60 秒、只能用一次的 HS256 令牌，放在网址 `#` 片段里 |
| L-8 | 令牌里的 CRM 用户在工作台必须有运营者绑定过的账号，否则进不去；CRM 不管开通 |
| L-10 | 关联渠道上每条消息都推给 CRM，含工作台回复（`workbench_reply`）与手机 App 回复（`phone_reply`）；事件都带对话编号；CRM 不再有任何写消息的接口 |
| L-11 | 删除跟 Chatbot：`messages_purged` 删副本里相应的消息与从消息算出的标签；跟进、商机、备注不删；CRM 不另算保留期 |
| L-12 | CRM 对认不出的事件类型回 200 并忽略，且要比 Chatbot 开始发新事件先上线 |
| L-13 | 收件箱只读：保留列表与详情、接手状态、送达状态、AI 简报、翻译顾客消息、打标签；删回复框、模板弹窗、认领、交还、重试、24 小时窗口判断、AI 起草回复 |
| L-14、第 9 节 | 切换五步；第 5 步「先 CRM、后 Chatbot」：CRM 的第 4、5 项都上线后 Chatbot 才删接口，免得 CRM 发送拿到 404 被当成「结果不明」 |

本文定的（批准本文即同意；不同意的指出编号）：

| # | 决定 | 另一种做法 |
|---|---|---|
| M-1 | 只读只针对 WhatsApp 会话；邮件会话的回复框、邮件的 AI 起草、回复框翻译都保留（Q1） | 邮件也一并改只读 |
| M-2 | 会话头部的「转派」（改负责人）保留：它改的是 CRM 负责人，正是 L-3 要同步给工作台的那个值（Q2） | 只读收件箱里也去掉转派，只在联系人页改 |
| M-3 | 给旧消息补对话编号、以及按访客删没有编号的消息，只动 Chatbot 推来的消息（`author_kind` 非空）；CRM 接 Chatbot 之前的 WhatsApp 消息不是副本，不补、不随 Chatbot 删（Q3） | 照 LINK 字面，按联系人补、删它所有没编号的 WhatsApp 消息 |
| M-4 | 负责人通知用 MySQL 里的发件箱表，与改负责人同一个事务写入，后台轮询发送 | Redis 队列（与改负责人不在同一个事务，提交后入队前崩溃就丢） |
| M-5 | 新建联系人不发通知：新建的时刻比这个访客之前的任何时刻都新，Chatbot 那边的对话一定还会来事件，应答里带着它（Q4） | 新建也发（表格导入一次会发几百条无用的通知） |
| M-6 | 通知失败按退避重试 24 小时，之后放弃并记 ERROR；下一个事件的应答会把负责人补上（Q4） | 一直重试 |
| M-7 | 「负责人设定时刻」对每个联系人严格递增：锁住这一行，取「现在」与「旧值加 1 毫秒」中较晚的一个 | 直接取现在（同一毫秒两次变更，Chatbot 按到达先后取舍，可能取到旧的） |
| M-8 | 「去回复」只在 WhatsApp 会话与有 WhatsApp 消息的联系人上显示，且三项配置都填了才显示 | 所有联系人都显示 |
| M-9 | 已有的「未确认送出」客服消息只读显示原标记，不能再重试（Q5） | 保留重试 |
| M-10 | **负责人按访客算**：Chatbot 按访客（号码或 BSUID）记负责人，CRM 一个号码可以有好几个联系人（号码冲突，第 1 阶段 P2）。所以「这个访客的负责人」= 按事件的找法落到的那个联系人的负责人；凡是改变了访客落到哪个联系人的写入，都给新落到的联系人推一次时刻并通知（4.3） | 按联系人发（冷审指出会永久错位，见 4.3） |
| M-11 | 新事件里 CRM 存不下、又不是这条消息必需的字段（对话编号、模板名与语言、回复人）不合规时当作没有、记 WARNING，不回 422；只有消息本身必需的字段不合规才 422 | 一律 422（会把一条顾客消息送进死信，副本丢消息） |
| M-12 | AI 功能读消息时，`workbench`、`phone` 两种来源记作客服（`agent`），提示词不改 | 提示词另加两种来源的解释 |

## 三、收事件（第 1 项）

### 3.1 认不出的类型

现状：请求模型里 `type` 是固定的几个值，别的值整体 422，Chatbot 把它进死信、不重试（[chatbot-events.md](chatbot-events.md) 第四节）。

改为，验签照旧，然后：

1. 请求体不是 JSON 对象，或没有字符串 `type`：422（照旧）。
2. `type` 不在本版认得的类型里：**200 `{"result": "ignored"}`**，不再校验其余字段、不改任何数据，记一条 INFO（`event_id` 与 `type`）。
3. 认得的类型按本节与 M-11 校验，不合法 422；多余的字段照旧忽略。

认得的类型：`customer_message`、`ai_reply`、`console_reply`、`agent_reply`（到第 5 项删掉）、`handover_changed`、`delivery_status`，以及新增的 `workbench_reply`、`phone_reply`、`messages_purged`。

### 3.2 对话编号

- 每个事件新增可选字段 `conversation_ref`（Chatbot 的 `customer_conversation.id`）：非空字符串或整数，CRM 一律存成字符串，最长 64。缺省或 `null` 视为没有（旧版 Chatbot）；类型不对、空串或超长也当作没有、记 WARNING（M-11）。
- 消息类事件（`customer_message`、`ai_reply`、`console_reply`、`workbench_reply`、`phone_reply`）新建的消息存进 `messages.conversation_ref`。
- `agent_reply` 若带编号（LINK 第 7 节没把它列进加编号的事件，带不带以 Chatbot 实现为准），确认那条 CRM 消息时它的编号为空就补上；不带的话，这类消息按 3.4 第 2 步按访客删。
- 联系人上记最近一次：消息类事件与 `handover_changed`，只要按访客找到（或建了）联系人且事件带合规的编号，就写进 `contacts.wa_conversation_ref`（`handover_changed` 因为更旧被忽略的也写，编号与接管状态无关）。
  事件按先后队列一条一条投，最后处理的就是最近的。重复的消息事件（`duplicate`）不改它。
- **补旧消息**：写入前这个联系人的 `wa_conversation_ref` 为空（第一次得到编号）时，同一事务里把这个联系人 `channel=whatsapp`、`author_kind` 非空、`conversation_ref` 为空的消息都补上这个编号（M-3）。
  之后编号变了（Chatbot 那边旧对话行被清理、同一顾客开了新的一行）不再补。

### 3.3 `workbench_reply` 与 `phone_reply`

LINK 只写了要带什么，没写字段放在哪。下面的形状就是两边的契约（与现有消息事件一致），Chatbot 实现 L-T4 时照它推：

```json
{
  "type": "workbench_reply",
  "occurred_at": "…", "visitor": {…}, "conversation_ref": "…",
  "message": {"wa_message_id": "wamid.…", "body": "正文；模板为填好参数后的正文"},
  "template": {"name": "crm_followup", "language": "en"},
  "crm_user_ref": "CRM 用户 id 或 null"
}
```

- **必需**：公共部分（照第 1 阶段）与 `message`（`wa_message_id` 1 至 200 字符、`body` 字符串）；不合规 422。
- **可选**（M-11，不合规当作没有、记 WARNING）：`template`（`name` 1 至 100 字符、`language` 1 至 20 字符，与列宽一致；缺一个就整个当作没有）；`crm_user_ref`（1 至 36 字符）。
  `phone_reply` 同形，带了 `template`、`crm_user_ref` 也照收。
- 照现有消息事件处理（找或建联系人、按 `wa_message_id` 去重、`assigned_to` 取联系人当前负责人、`created_at` 取 `occurred_at`），出站、已读：

| 事件 | `author_kind` | `sent_by` | 其他 |
|---|---|---|---|
| `workbench_reply` | 新值 `workbench` | `crm_user_ref` | 有模板时存 `template_name`、`template_language`；`template_params` 留空（事件不带参数） |
| `phone_reply` | 新值 `phone` | `crm_user_ref`（通常没有） | — |

- 收件箱显示：`workbench` 显示「工作台 · 名字」（名字按 `sent_by` 查用户，查不到或为空只显示「工作台」）；`phone` 显示「手机 App」。
- 不触发意图与紧急度标注（那只对顾客消息）。
- AI 功能（会话简报、客户摘要、信息提取、商机下一步、意图标注）把这两种来源记作 `agent`（M-12）。

### 3.4 `messages_purged`

LINK 6.5：Chatbot 删掉推过 CRM 的对话的消息之前，先推这条；CRM 拒收（422）时 Chatbot 不进死信，一直重试并告警，**后面所有事件都堵住**。所以 CRM 收得尽量宽，下面这些都满足就必须回 200：

| 字段 | 要求 |
|---|---|
| `type` | `messages_purged` |
| `conversation_ref` | 必须有这个键；值不合规（非字符串非整数、空串、超过 64）时当作对不上任何消息，第 1 步跳过 |
| `before` | 必须有这个键；`null`，或 ISO 8601 时刻（不带时区的按 UTC） |
| `visitor` | 可省或为 `null`；是对象时 `phone`、`bsuid` 都可省或为 `null`；`phone` 先规范化，规范化不了当作没有（**不**像别的事件那样 422） |
| `reason`、`occurred_at`、`event_id` | 可省；有也不校验取值、不存 |

处理（一个事务，任何数据库错误回 5xx，Chatbot 重试）：

1. 删 `conversation_ref` 等于它、且 `created_at` 早于 `before`（`before` 为 `null` 时不限时间）的消息。不看联系人是否已删除：已软删除联系人名下的副本也删。
2. 切换前的副本（没有编号）：再删 `conversation_ref` 为空、`channel=whatsapp`、`author_kind` 非空、时间条件同上，且访客一方（入站看 `sender_id`，出站看 `recipient_id`）等于规范化后的 `visitor.phone` 或 `visitor.bsuid` 的消息（M-3）。
   事件存消息时访客一方填的就是规范化号码（没有号码填 BSUID），所以按这两列找，不经联系人：号码冲突、联系人已删、号码改过都不影响。`visitor` 两项都没有就跳过这一步。
3. 第 1、2 步删到了消息的联系人，删掉它的 `conversation_triage`（意图与紧急度标签由最近 10 条消息算出，删了一部分就不再可信；顾客下一条消息会重新算）。
4. 不删联系人、商机、任务（含从聊天生成的跟进）、活动、备注、`ai_requests`（只有功能名与结果，不存正文，E-16）。
5. 删到了返回 `stored`，一条都没删到返回 `ignored`；重投同一条只会是 `ignored`。应答不带负责人（4.5）。

**时间精度**：`before` 向下取整到秒，「早于」是严格小于，与 `before` 同一秒的消息留到下一次清理（LINK 已接受）。
现有代码把带毫秒的 `occurred_at` 写进只到秒的列，MySQL 是四舍五入：11:59:59.7 存成 12:00:00，`before=12:00:00` 时留下，而 Chatbot 已经删了。
所以从 CR-2 起，事件建消息时 `created_at` 先截到秒再存；已经存下的旧消息最多晚一秒，同样留到下一次清理（与 LINK 接受的同一秒是同一种情况）。

**测试**：表驱动地覆盖上表每个字段的边界（整数编号、超长编号、`before` 为 `null`、不带时区的 `before`、`visitor` 缺省、为 `null`、空对象、号码无法规范化、未知的 `reason`、多余字段），都回 200。

## 四、负责人（第 2 项）

### 4.1 设定时刻

- `contacts` 加 `owner_set_at`：`DATETIME(3)`，UTC（本仓库时间列一律存不带时区的 UTC，这一列多到毫秒），可空。
- 迁移把**所有**联系人填成迁移那一刻（LINK 只要求有负责人的；没负责人的也填，免得应答里出现「负责人为空、时刻也为空」，Chatbot 那边没有对应的写法）。
- 部署先跑迁移、再换容器，迁移之后旧代码建的联系人、以及 CR-6 与 CR-7 之间建的联系人都是空值：4.5 遇到空值就地补上（不发通知），所以不另做补空值的迁移。

### 4.2 一个函数

新文件 `owner_service.py` 的 `set_owner(db, contact, owner_id, *, notify)` 是 `contacts.assigned_to` 与 `owner_set_at` 唯一的写入处：

1. `SELECT … FOR UPDATE` 锁住这一行，取「现在（在 Python 里截到毫秒）」与「旧值加 1 毫秒」中较晚的作新时刻（M-7），写两列，返回新时刻。
2. 每次调用都推时刻，所以只在真的换了人或 4.3、4.5 要求时调。
3. `notify` 为真时按 4.3 第 1 条与 4.4 写通知；为假时不写。各调用处传什么写死在下表与 4.3、4.5 里。

| 现在写 `assigned_to` 的地方 | 说明 | `notify` |
|---|---|---|
| `contact_service.create_contact` | 手工新建（含路由引擎指派） | 假（M-5） |
| `contact_service.import_contacts` | 表格导入新建（含自动指派） | 假 |
| `chatbot_event_service._find_or_create_contact` | 事件建联系人 | 假（应答带着） |
| `email_service` 入站建联系人 | | 假 |
| `autocount_service` 同步新建 | 没有负责人，也要记时刻 | 假 |
| `contact_service.update_contact` | 编辑联系人真的换了负责人；收件箱会话头部的转派走同一个接口 | 真 |

LINK 6.1 还提到「分派规则重新分派」「导入合并」：本仓库现在没有这两种操作（路由引擎只在新建时用；导入只新建或给已有联系人加商机，不改负责人）。以后加的话也走这个函数。

### 4.3 访客落到哪个联系人（M-10）

**落点**：号码 P 落到「号码为 P 的未删除联系人里最早建的」（第 1 阶段 P2，`_contact_by_phone`）；BSUID U 落到「`whatsapp_bsuid` 为 U 的未删除联系人」。事件按访客找联系人用的就是这两条。

Chatbot 对一个访客只认时刻更新的负责人。如果只看联系人自己的时刻，同号码多个联系人时会出错（冷审给的例子）：

- 联系人 B（事件建的，负责人 S1）与 A（后来手工建的同号码，负责人 S2，时刻是迁移那一刻 T0）。管理员删 B，通知 `null`（时刻 t1）；之后事件改落到 A，应答带 (S2, T0)，比 t1 旧，Chatbot 永远不认，这段对话从此只有主管看得到。
- 经理给 A 转派到 S3，若对这个号码发通知 S3，工作台按 S3 放行，CRM 收件箱里的负责人却是 B 的 S1。

所以：

1. **改负责人只为落点发通知**：`set_owner` 改了联系人 X，对 X 的每个身份（规范化号码、BSUID）看落点；落点是 X 的才写通知，不是 X 的不写（X 只是同号码里较晚的那个，它的负责人对 Chatbot 没有意义）。
2. **落点变了，给新落点推时刻**：凡是改变了某个身份落点的写入，事务里对这个身份重新求落点：落到联系人 Y，就锁住 Y（`SELECT … FOR UPDATE`）后**再核一次** Y 仍未删除、仍是落点（不是就重新求），然后 `set_owner(Y, Y 现在的负责人, notify=False)`（人不变，时刻推到现在），并为这个身份写一条 Y 的通知；落空了，写一条 `owner_ref: null` 的通知。这样的写入有：

| 写入 | 要重新求落点的身份 |
|---|---|
| `contact_service.soft_delete_contact` | 被删联系人 X 的号码与 BSUID。先 `set_owner(X, X 原负责人, notify=False)` 只为推 X 的时刻（`assigned_to` 不动，CRM 里留着原负责人；不发 X 的通知）；落空时 `null` 通知的时刻就是 X 新推的这个时刻，即 max(现在, X 旧时刻 + 1 毫秒)，一定比 Chatbot 手里 X 的时刻新 |
| `contact_service.update_contact` 改了号码或 BSUID | 旧号码、新号码（BSUID 同理） |
| `autocount_service` 同步更新分支改了号码（规范化后真的变了才算） | 旧号码、新号码 |
| `chatbot_event_service` 给联系人补 BSUID 或号码 | 补上的那个身份（同一事务，应答带的就是推过的时刻） |

3. 新建联系人不在表里：新建者时刻是「现在」，比这个身份之前的任何时刻都新，下一个事件的应答就带着它（M-5）。
4. 并发：同一号码的几个联系人被同时改动时，两个事务给两行加锁的先后不固定，可能死锁；结果只是其中一次操作失败（接口回 5xx、可以重试；事件回 5xx、Chatbot 重试），不另处理。
5. 同一访客既有号码又有 BSUID、两者落到不同联系人（第 1 阶段第八节第一条那种）：两个身份各按自己的落点通知；而事件同时带两者时按号码找，Chatbot 会把应答里的负责人写到两个身份的对话行上。只有这种罕见情况会在两个值之间来回，不另处理（第十四节）。

### 4.4 通知 Chatbot

- **什么时候写**：4.3 第 1、2 条说的时候，且这个身份有值（号码规范化不了、又没有 BSUID 就不写），且 `CHATBOT_SEND_URL`、`CHATBOT_SEND_SECRET` 都配了。
- **发件箱**：新表 `chatbot_owner_outbox`，与改负责人同一个事务写入（M-4）。一行一个身份，存发送时要的全部内容：`visitor`（规范化号码或 BSUID，只放一个）、`owner_ref`、`owner_set_at`。
- **发送**：新后台任务（沿用 `backend/app/tasks/` 的轮询器写法）每 10 秒取到期的行，按 id 先后，每次最多 50 行，逐行 `POST <CHATBOT_SEND_URL>/internal/crm/owner`：

  ```json
  {"type": "owner_changed", "visitor": {"phone": "60123456789", "bsuid": null}, "owner_ref": "CRM 用户 id 或 null", "owner_set_at": "2026-12-10T08:00:00.123Z"}
  ```

  签名与第 2 阶段发送相同（`CHATBOT_SEND_SECRET`，`<时间戳>.<原始请求体>` 的 HMAC-SHA256），单次总时限 10 秒。
  签名与发请求的代码现在在 `chatbot_send_service.py` 里，而第 4 项要整个删掉那个文件：CR-8 先把它们移到共用的 `utils/chatbot_signature.py`，发送服务与通知任务都从那里引用。
- **结果**：200 删行。422（请求体不对，重发也不会对）记 ERROR、删行。其余（401、404、503、其他 5xx、超时、连接失败）记 WARNING，`attempts` 加 1，下次时间 = 现在 + min(10 秒 × 2^attempts, 1 小时)；
  行创建已满 24 小时的，不再发，记 ERROR、删行（M-6）。
- 不合并同一身份的多行：Chatbot 按时刻只认不更旧的，先后无所谓；后台单进程，不会两个实例抢同一行（以后多实例要加行锁，注释写明）。

### 4.5 收事件的应答带负责人

- 按访客找到（或建了）未删除联系人的事件——消息类事件（`stored` 与 `duplicate` 都算）与 `handover_changed`（含因为更旧被忽略的）——应答加两个键：

  ```json
  {"result": "stored", "owner_ref": "CRM 用户 id 或 null", "owner_set_at": "2026-12-10T08:00:00.123Z"}
  ```

  值取这个事件处理完、提交前那个联系人上的 `assigned_to` 与 `owner_set_at`；时刻按 UTC、三位毫秒、以 `Z` 结尾输出。
- 那个联系人的 `owner_set_at` 为空（4.1 的部署间隙）：同一事务里 `set_owner(它, 它现在的负责人, notify=False)` 补上时刻，再应答。
- `duplicate` 现在在找联系人之前就返回；改为返回前再按访客找一次联系人（只找，不建、不补）。
- 不带这两个键：没找到联系人的 `ignored`、`delivery_status`、`agent_reply`、`messages_purged`、认不出的类型、所有错误应答。

## 五、进入工作台（第 3 项）

### 5.1 签令牌的接口

`POST /api/contacts/{contact_id}/workbench-link`，要登录，无请求体。

1. 三项配置（5.3）有任一为空：503 `NOT_CONFIGURED`。
2. `may_access_contact`（与读会话同一规则）不过、联系人不存在或已删除：403 `NOT_ASSIGNED`（不泄露存在与否）。
3. 签令牌：JWT，`alg` `HS256`，密钥 = `CHATBOT_LOGIN_SECRET` 字符串的 UTF-8 字节；头里 `kid` 固定 `current`（Chatbot 两把都试，`kid` 只用来排查）。声明：

   | 声明 | 值 |
   |---|---|
   | `iss` | `crm` |
   | `aud` | `acuven-workbench` |
   | `sub` | **当前登录用户**的 id，不从请求里取任何身份 |
   | `ten` | `WORKBENCH_TENANT` |
   | `conv` | 联系人的 `wa_conversation_ref`；为空就不放这个声明（工作台停在列表） |
   | `iat`、`exp` | 现在、现在 + 60 秒（整数秒） |
   | `jti` | 新的随机 UUID |

4. 返回 200 `{"url": "<WORKBENCH_URL>/workbench/#crm=<令牌>"}`（`WORKBENCH_URL` 去掉末尾斜杠），响应头 `Cache-Control: no-store`。令牌与网址不写日志。

管理员、经理也能签：`sub` 是他们自己；工作台里没有绑定账号就进不去（L-8），CRM 不预先判断。签 JWT 用已有依赖 `python-jose`。

### 5.2 「去回复」按钮

- 位置：收件箱 WhatsApp 会话头部（6.1 里回复框的位置也放一个）；联系人详情。
- 显示条件（M-8）：联系人**详情**接口（`GET /api/contacts/{id}`，收件箱会话也读它）新返回 `workbench_reply_available`：三项配置都填了、且这个联系人至少有一条 WhatsApp 消息（一次 EXISTS 查询）。列表接口不返回。
- 点击（LINK 6.2 第 1 步）：在点击处理函数里**同步**先 `window.open("", "_blank")` 开一个空白标签页（浏览器不会当弹窗拦下）；返回 `null`（仍被拦）就提示「浏览器拦下了新标签页」、不调接口。
  再调 5.1：成功后把那个标签页的 `opener` 置空，再把它导到返回的网址；失败就关掉那个标签页，按错误码提示（403 无权、503 未配置、其他「暂时无法打开工作台」）。
- 中英文案。

### 5.3 配置

| 项 | 说明 |
|---|---|
| `WORKBENCH_URL` | 工作台对浏览器的地址（只到域名与端口，`http` 或 `https` 开头）；格式不对按未配置处理，启动时记 ERROR |
| `WORKBENCH_TENANT` | 工作台的租户代号（阶段 3 前一个 Chatbot 实例只关联一套 CRM，所以只有一个，LINK L-2） |
| `CHATBOT_LOGIN_SECRET` | 与 Chatbot 的 `CRM_LOGIN_SECRET` 同值；必须与 `CHATBOT_EVENTS_SECRET`、`CHATBOT_SEND_SECRET`、CRM 自己签登录令牌的密钥都不同（Kelvin 生成时保证，代码不比较）。轮换：Chatbot 先把旧值放进 `CRM_LOGIN_SECRET_PREVIOUS`、新值放进 `CRM_LOGIN_SECRET`，再改 CRM |

`DEPLOY.md` 的环境变量清单补这三项（空值）。

## 六、收件箱改只读（第 4 项）

### 6.1 去掉的

后端：

| 去掉 | 现在在哪 |
|---|---|
| `POST /api/messages/whatsapp/send`、`GET /api/messages/whatsapp/templates`、`POST /api/messages/whatsapp/send-template`、`POST /api/messages/{id}/whatsapp/retry` | `routers/messages.py`；服务 `chatbot_send_service.py`、`chatbot_template_service.py` 整个删 |
| `POST /api/contacts/{id}/whatsapp/handback`、`POST` 与 `DELETE /api/contacts/{id}/claim` | `routers/contacts.py`；服务 `claim_service.py` 整个删（发送服务在模块级引用它，所以要等发送服务先删） |
| 联系人与会话列表返回的 `wa_reply_window_until`、`reply_claimed_by`、`reply_claimed_by_name`、`reply_claimed_until` | `contact_service.py`、`schemas/contact.py`；会话列表与认领冲突的拼装在 `routers/messages.py` |
| AI 起草回复的 WhatsApp 用法：`POST /api/ai/conversations/{id}/reply-draft` 只再接受 `channel=email`，`whatsapp` 回 422 | `schemas/ai.py`（`Channel`）、`routers/ai.py`、`ai_assist_service.py` |
| 上面这些的测试 | `backend/tests/` 下对应文件（登记时逐个列） |

前端：

| 去掉 | 现在在哪 |
|---|---|
| WhatsApp 会话的回复框（窗口提示、发送、发送中与 45 秒、AI 起草、回复框翻译、「发模板」） | `pages/Inbox/ReplyBox.tsx` 的 WhatsApp 分支；邮件分支不动（M-1） |
| 模板弹窗 | `pages/Inbox/TemplateDialog.tsx` 整个删 |
| 认领、释放、接手、「X 正在处理」、交还 AI、重试、「发送中」计时 | `pages/Inbox/ConversationView.tsx`、`pages/Inbox/MessageList.tsx`、`pages/Inbox/index.tsx`（为认领小标每 30 秒重算的时钟） |
| 对应的接口调用、类型、文案 | `services/messages.ts`、`services/contacts.ts`、`services/ai.ts`、`types/index.ts`、`locales/*/inbox.json` |

WhatsApp 会话里原来放回复框的位置换成一行提示：「回复请到工作台」加「去回复」按钮（按钮的显示条件同 5.2）。

### 6.2 留着的

会话列表与详情、新消息实时刷新（推送）、接管状态、送达状态与失败原因、消息来源（AI · 行业、控制台、客服 · 名字、工作台 · 名字、手机 App、模板 · 名字）、AI 会话简报、每条消息上的翻译、意图与紧急度标签、会话头部的转派（M-2）、邮件会话的全部功能。
其他不依赖回复框的 AI 功能（从聊天生成跟进、客户摘要、信息提取）照旧读副本。

历史上的客服消息（`author_kind=agent`）照旧显示；当时「未确认送出」的只显示原标记，没有重试按钮（M-9）。

### 6.3 先前端、后后端

第 4 项拆成前端与后端几个任务，前端先上线：后端先删的话，还开着的旧页面点发送拿到 404。前端上线后旧接口无人调用，再删后端；后端先删发送、重试、模板，再删认领与交还（6.1 表第二行的引用关系）。
第 4 步（演示号切到工作台）到第 4 项前端上线之间，CRM 回复框还在：Chatbot 对关联渠道的发送、发模板、交还一律回 422 `moved_to_workbench`；
CRM 现有的结果分类把 422 当「明确没发出」（删掉这条、提示发送失败），交还提示失败，都不会留下「结果不明」的消息。这段时间只该很短，不为它改代码。

## 七、清理（第 5 项）

照第 2 阶段删 `is_gateway` 的做法分两次部署（[chatbot-replies.md](chatbot-replies.md) 第十四节第 12 条：先取消映射、再删列），另把 `agent_reply` 的处理单独删：

1. 模型取消 `reply_claimed_by`、`reply_claimed_until` 的映射；推送钩子（`inbox_events.py`）的监听列去掉这两列。
2. 迁移删这两列。
3. 删 `agent_reply` 事件的处理（请求模型、路由、事件服务），之后它按认不出的类型回 `ignored`。第 4 项之后 CRM 不再发起发送，不会再有新的 `agent_reply`。

留着的列：`messages.sent_by`（`workbench_reply` 要用）、`template_name`、`template_language`、`template_params`（历史消息与工作台模板回复要用）、联系人的接管三列。

## 八、表结构与配置

迁移号登记时定。021 已预留给 CRM-TASK-020（删 `is_gateway` 列，`ready` 但还没做）：登记时它若仍没做，CR-1 依赖它，或两者互换迁移号，登记 PR 里写明。下面暂按 022 起。

| 迁移 | 表 | 改动 | 属于 |
|---|---|---|---|
| 022 | `messages` | 加 `conversation_ref` 字符串 64 可空、加索引；`author_kind` 的取值加 `workbench`、`phone` | 第 1 项 |
| 022 | `contacts` | 加 `wa_conversation_ref` 字符串 64 可空 | 第 1 项 |
| 023 | `contacts` | 加 `owner_set_at` `DATETIME(3)` 可空，迁移时全部填迁移那一刻 | 第 2 项 |
| 023 | 新表 `chatbot_owner_outbox` | `id` 自增主键；`contact_id` 字符串 36；`phone` 字符串 30 可空；`bsuid` 字符串 128 可空；`owner_ref` 字符串 36 可空；`owner_set_at` `DATETIME(3)`；`attempts` 小整数默认 0；`next_attempt_at` 时间（加索引）；`last_error` 字符串 300 可空；`created_at` | 第 2 项 |
| 026（原定 024，2026-12-22 顺延） | `contacts` | 删 `reply_claimed_by`、`reply_claimed_until` | 第 5 项 |

配置：新增 `WORKBENCH_URL`、`WORKBENCH_TENANT`、`CHATBOT_LOGIN_SECRET`（5.3）。`CHATBOT_SEND_URL`、`CHATBOT_SEND_SECRET` 留着，第 4 项之后只用来通知负责人（4.4）。`CHATBOT_EVENTS_SECRET` 两项不变。

## 九、个人数据

| 数据 | 存在哪 | 谁能看到 | 保留 |
|---|---|---|---|
| 工作台与手机 App 回复的正文（新增的副本内容） | `messages` | 与现在收件箱相同：联系人可见范围 | 跟着 Chatbot 删（3.4） |
| 回复人的 CRM 用户 id | `messages.sent_by` | 同上 | 随消息 |
| 对话编号（不透明的编号） | `messages.conversation_ref`、`contacts.wa_conversation_ref` | 不在页面显示 | 随消息、联系人 |
| 负责人设定时刻 | `contacts.owner_set_at` | 不在页面显示 | 随联系人 |
| 待发的负责人通知：顾客号码或 BSUID、CRM 用户 id | `chatbot_owner_outbox` | 没有页面 | 发成功即删，最多 24 小时 |

- **新的可见范围**：销售凭 CRM 的登录进工作台看这段对话（LINK L-4、L-7）。令牌只含 CRM 用户 id、租户代号、对话编号、时刻与令牌编号，不含姓名、邮箱、顾客号码；只放在网址 `#` 后面，不进服务器日志与 Referer；CRM 不记令牌。
- **发给 Chatbot 的**：通知里的顾客号码或 BSUID 本来就来自 Chatbot；CRM 用户 id 是不透明编号，不发姓名。
- **删除**：副本随 Chatbot 删（3.4），含切换前没有编号的副本；CRM 自己的业务记录不随之删（L-11）。CRM 接 Chatbot 之前就有的 WhatsApp 消息不是副本，不随之删（M-3）。
- 不新增导出。

## 十、上线顺序（LINK 第 9 节）

| LINK 步 | 谁 | 本仓库做什么 | 之后 |
|---|---|---|---|
| 前提 | Chatbot | — | 工作台能登录、看、回、交还 |
| 1 | **CRM** | 第 1 项：CR-1 → CR-2 → CR-3；CR-4（显示新来源）、CR-5（AI 认新来源）在第 4 步前任何时候 | Chatbot 发新事件、带对话编号都不会进死信 |
| 2 | Chatbot | — | 演示号照推事件，带对话编号；CRM 开始存编号、补旧消息 |
| 3 | **CRM** | 第 2 项：CR-6 → CR-7 → CR-8 → CR-9；第 3 项：CR-10 → CR-11 → CR-12；`WORKBENCH_URL` 先留空 | 线上行为不变（按钮不显示；应答多两个键、负责人变了开始通知） |
| 4 | 运营者 | Kelvin 生成第三把密钥，同值写进 CRM 的 `CHATBOT_LOGIN_SECRET` 与 Chatbot 的 `CRM_LOGIN_SECRET`；CRM 填 `WORKBENCH_URL`、`WORKBENCH_TENANT`，重启；真机验收（LINK 第 12 节） | 回复只在工作台；CRM 回复框残留但发不出（6.3）。出问题：Chatbot 关掉关联，**同时清空 CRM 的 `WORKBENCH_URL` 并重启**（否则「去回复」还在，点进去被工作台拒绝），即恢复原样 |
| 5 | **CRM** | 第 4 项：CR-13（前端）→ CR-14 → CR-15；第 5 项：CR-16 → CR-17，CR-18 | 全部上线后**告诉 Chatbot**，它才做 L-T8 删接口、L-T9 去掉 `crm_inbox` |

第 4 项必须等第 4 步真机验收通过：在那之前回退要靠 CRM 回复框还能用。

## 十一、任务拆分草案

只是草案，**不写进 `.platform/`**；登记时按当时的代码核对路径、定编号（暂从 CRM-TASK-101 起），碰个人数据与改表的都跑设计预审。后端测试只在 CI（`backend`）执行。

| 代号 | 层 | 内容 | 预计改的文件 | 依赖 | 设计闸门 |
|---|---|---|---|---|---|
| CR-1 | 数据库 | 迁移 022 与模型 | 迁移、`models/message.py`、`models/contact.py`、迁移测试、`tasks/todo.md` | CRM-TASK-020（迁移链，见第八节） | 本文件 |
| CR-2 | 业务规则 | 3.2 至 3.4：存编号与补旧消息、`workbench_reply` 与 `phone_reply`、`messages_purged` 删除与删标签、新消息 `created_at` 截到秒 | `services/chatbot_event_service.py`、新的删除服务、两个测试文件、`tasks/todo.md` | CR-1 | 本文件 |
| CR-3 | 接口 | 3.1 认不出的类型回 `ignored`；请求模型接受编号与三种新事件（M-11 的宽松字段、`messages_purged` 按 3.4 的宽松格式）；消息接口返回新来源 | `routers/internal_chatbot.py`、`schemas/chatbot_event.py`、`routers/messages.py`、测试、`tasks/todo.md` | CR-2 | 本文件 |
| CR-4 | 前端 | 收件箱显示「工作台 · 名字」「手机 App」；中英文案 | `pages/Inbox/ConversationView.tsx`、`types/index.ts`、两个 `inbox.json`、`tasks/todo.md` | CR-3 | 不适用（只展示） |
| CR-5 | 业务规则 | M-12：AI 读消息时 `workbench`、`phone` 记作 `agent` | `ai_assist_service.py`、`contact_summary_service.py`、`contact_extract_service.py`、`deal_next_step_service.py`、`message_triage_service.py`、测试、`tasks/todo.md` | CR-1 | 不适用（不改发给模型的数据范围） |
| CR-6 | 数据库 | 迁移 023 与模型（`owner_set_at` 回填、发件箱表） | 迁移、`models/contact.py`、新模型、`models/__init__.py`、迁移测试、`tasks/todo.md` | CR-1 | 本文件 |
| CR-7 | 业务规则 | 4.2、4.3 的 `set_owner`、落点、六个调用处与四种落点变化，写发件箱 | 新的 `owner_service.py`、`contact_service.py`、`chatbot_event_service.py`、`email_service.py`、`autocount_service.py`、测试、`tasks/todo.md` | CR-6、CR-2 | 本文件 |
| CR-8 | 业务规则 | 4.4 发件箱的发送任务（签名移到共用文件、退避、24 小时放弃）与启动 | 新的 `tasks/owner_notifier.py`、新的 `utils/chatbot_signature.py`、`services/chatbot_send_service.py`（改引用）、`main.py`、测试、`tasks/todo.md` | CR-7 | 本文件 |
| CR-9 | 接口 | 4.5 应答带负责人（含 `duplicate` 再找联系人、空时刻就地补） | `routers/internal_chatbot.py`、`services/chatbot_event_service.py`、测试、`tasks/todo.md` | CR-7、CR-3 | 本文件 |
| CR-10 | 业务规则 | 5.1 的令牌签发与配置三项 | 新的 `workbench_link_service.py`、`config.py`、测试、`tasks/todo.md` | — | 本文件 |
| CR-11 | 接口 | 5.1 接口；联系人详情返回 `workbench_reply_available`；`DEPLOY.md` 变量清单 | `routers/contacts.py`、`services/contact_service.py`、`schemas/contact.py`、`DEPLOY.md`、测试、`tasks/todo.md` | CR-10、CR-1 | 本文件 |
| CR-12 | 前端 | 5.2「去回复」按钮（收件箱头部、联系人详情）与开窗做法；中英文案 | `pages/Inbox/ConversationView.tsx`、`pages/Contacts/ContactDetailPanel.tsx`、`services/contacts.ts`、`types/index.ts`、`inbox.json` 与 `contacts.json` 中英各一、`tasks/todo.md` | CR-11 | 本文件（开工作台的入口） |
| CR-13 | 前端 | 6.1 前端部分：WhatsApp 会话只读、删模板弹窗、认领、交还、重试与认领时钟；回复框位置换成提示加按钮 | 6.1 前端表里的文件（含 `pages/Inbox/index.tsx`）、`tasks/todo.md` | CR-12；第 4 步验收通过 | 不适用（只删界面） |
| CR-14 | 接口与服务 | 6.1 后端：删发送、重试、模板的路由与两个服务及测试；验收含「通知任务的测试仍通过」 | `routers/messages.py`、两个服务、对应测试、`tasks/todo.md` | CR-13 已部署、CR-8 | 不适用（只删功能） |
| CR-15 | 接口与服务 | 6.1 后端：删认领、交还的路由与服务，联系人与会话列表不再返回窗口与认领字段，起草回复只接受邮件 | `routers/contacts.py`、`routers/messages.py`、`claim_service.py`、`contact_service.py`、`schemas/contact.py`、`schemas/ai.py`、`routers/ai.py`、`ai_assist_service.py`、对应测试、`tasks/todo.md` | CR-14 | 不适用（只删功能） |
| CR-16 | 数据库（模型） | 第七节第 1 步：取消认领两列的映射、推送钩子去掉这两列 | `models/contact.py`、`services/inbox_events.py`、测试、`tasks/todo.md` | CR-15 已部署 | 不适用 |
| CR-17 | 数据库 | 第七节第 2 步：迁移 026 删认领两列 | 迁移、迁移测试、`tasks/todo.md` | CR-16 已部署 | 本文件（删列） |
| CR-18 | 接口与服务 | 第七节第 3 步：删 `agent_reply` 的处理 | `schemas/chatbot_event.py`、`routers/internal_chatbot.py`、`services/chatbot_event_service.py`、测试、`tasks/todo.md` | CR-14 已部署 | 不适用（只删功能） |

CR-14、CR-15 删的测试文件多，`allowed_change_paths` 可能超过 12 个，登记时按实际文件数再拆。

## 十二、每条改变数据的规则：操作前 → 操作 → 操作后

例子里：联系人 C1（号码 `60123456789`，负责人销售 S1），Chatbot 那边它的对话编号 `501`。

1. **认不出的类型**
   - 操作：Chatbot 推 `type=foo_bar`（签名对）。
   - 后：200 `ignored`，不改数据；记 INFO。签名不对的照旧 401。
2. **第一次得到编号**
   - 前：C1 有 3 条 J-04 时代的 WhatsApp 消息（`author_kind` 非空、无编号）与 1 条 8 月 CRM 自己号码收的消息（`author_kind` 为空）；`wa_conversation_ref` 空。
   - 操作：`customer_message`（`conversation_ref=501`）到达。
   - 后：新消息编号 501；那 3 条补成 501；8 月那条不动；C1 `wa_conversation_ref=501`。应答（第 2 项上线后）带 S1 与 C1 的设定时刻。
3. **编号不合规**
   - 操作：`customer_message` 带 `conversation_ref` 为 100 字符的字符串。
   - 后：消息照存、编号为空，记 WARNING；回 `stored`，不进死信。
4. **工作台回复**
   - 操作：`workbench_reply`（`wamid.W`、`crm_user_ref=S1`、模板 `crm_followup`/`en`）。
   - 后：出站消息，`author_kind=workbench`、`sent_by=S1`、`template_name=crm_followup`；收件箱显示「工作台 · Mei」。再投一次：`duplicate`。
5. **删除**
   - 前：编号 501 的消息 10 条，最早 11-01、最晚 12-09 15:00:00；C1 有意图标签。
   - 操作：`messages_purged`（`conversation_ref=501`、`before=2026-12-01T00:00:00Z`、`reason=retention`）。
   - 后：12-01 之前的删掉，之后的留着；C1 的标签删掉；C1、它的商机与跟进任务都在。返回 `stored`；重投返回 `ignored`。
6. **切换前没编号的副本**
   - 前：已删除的联系人 C0（同号码）名下有 2 条 Chatbot 推来、没有编号的消息。
   - 操作：`messages_purged`（`conversation_ref=777`、`before=null`、`visitor.phone=+60 12-345 6789`）。
   - 后：号码规范化成 `60123456789`；编号 777 的全删；C0 那 2 条按 `sender_id` / `recipient_id` 对上号码，也删。
7. **改负责人**
   - 前：C1 负责人 S1，`owner_set_at` 10:00:00.000；C1 是号码的落点。
   - 操作：经理在收件箱头部把 C1 转给 S2。
   - 后：同一事务：`assigned_to=S2`、`owner_set_at`=现在（例如 10:05:12.345）、发件箱一行（号码、S2、10:05:12.345）。10 秒内发出，Chatbot 回 200，删行。
8. **同一毫秒改两次**
   - 前：上一条的 `owner_set_at` 10:05:12.345。
   - 操作：同一毫秒内又改成 S3。
   - 后：`owner_set_at`=10:05:12.346（M-7），两行通知，Chatbot 无论先收到哪条，最后都是 S3。
9. **同号码的另一个联系人**
   - 前：C1（最早建，落点，负责人 S2）；C2 同号码、后建，负责人 S4，`owner_set_at` T0。
   - 操作：经理把 C2 转给 S5。
   - 后：C2 改了、时刻前移，但号码的落点是 C1，不写通知。
   - 再操作：管理员删 C1（时刻 t1）。
   - 后：同一事务里号码改落到 C2：`set_owner(C2, S5)` 把 C2 的时刻推到 t1 之后，通知（号码、S5、新时刻）；不发 `null`。之后事件的应答带 C2 的新时刻，Chatbot 照收。
10. **通知发不出**
    - 操作：Chatbot 宕机 30 小时。
    - 后：退避重试；行满 24 小时记 ERROR、删行。顾客下一条消息的应答把负责人补上。
11. **删联系人、没有同号码的**
    - 操作：管理员删 C1。
    - 后：`deleted_at` 有值、`assigned_to` 仍是原负责人、`owner_set_at` 前移到 max(现在, 旧值 + 1 毫秒)，不发 C1 原负责人的通知；号码落空，通知 `owner_ref: null`，时刻就是这个新时刻。顾客再来消息：新建 C1'，按路由指派，时刻是现在，应答带新负责人。
12. **签令牌**
    - 操作：S2 在 C1 的会话里点「去回复」。
    - 后：新标签页打开 `<WORKBENCH_URL>/workbench/#crm=<令牌>`，令牌 `sub=S2`、`conv=501`、60 秒有效。S1 对 C1 调这个接口：403。
13. **只读之后**
    - 前：CR-13 至 CR-15 已上线。
    - 操作：旧的前端缓存调 `POST /api/messages/whatsapp/send`。
    - 后：404；不调 Chatbot，不存消息。

## 十三、需要 Kelvin 拍板（2026-12-10 已定：Q1 至 Q5 全部按建议）

| # | 问题 | 选项 | 建议 |
|---|---|---|---|
| Q1 | 邮件会话也改只读吗（M-1） | A 只改 WhatsApp，邮件照旧回复（含邮件的 AI 起草、回复框翻译）；B 邮件也改只读 | **A**：K-1 管的是经 Chatbot 收发的对话，邮件由 CRM 自己的 SMTP 发，与工作台无关；LINK 写「删 AI 起草回复」时没提邮件 |
| Q2 | 只读收件箱里留不留「转派」（M-2） | A 留；B 去掉，只在联系人页改负责人 | **A**：改的是 CRM 负责人，L-3 本来就要它；去掉只会让销售多跳一页 |
| Q3 | 补编号与按访客删的范围（M-3） | A 只动 Chatbot 推来的消息；B 照 LINK 字面，联系人名下所有没编号的 WhatsApp 消息 | **A**：B 会把 CRM 接 Chatbot 之前、经 CRM 自己号码收发的历史当成副本随 Chatbot 删掉（条数没有上 VPS 查） |
| Q4 | 负责人通知的范围与放弃（M-5、M-6） | A 新建不发，24 小时后放弃；B 新建也发、一直重试 | **A**：Chatbot 那边的对话一定还会来事件，应答会补上；B 在导入时发几百条没用的通知，一直重试则堵发件箱 |
| Q5 | 历史上「未确认送出」的客服消息（M-9） | A 只显示标记，不能重试；B 保留重试 | **A**：重试要调 `/internal/crm/send`，第 5 步之后这个接口就没了 |

## 十四、边缘情况

- **Chatbot 版本比 CRM 新**：认不出的事件直接 `ignored`，里面的内容 CRM 没存（例如以后再加的事件类型）。所以 Chatbot 加新事件类型之前，CRM 要先上线对应的处理，与 L-12 同一个道理。
- **已知类型的事件不合法**：消息必需的字段不合法仍 422、进 Chatbot 死信（第 1 阶段规则不变）；可选字段按 M-11 当作没有；`messages_purged` 按 3.4 收得最宽。
- **`messages_purged` 一直被拒**：只可能是 CRM 的 bug；队列堵住、Chatbot 告警，修好 CRM 后自动恢复（LINK L-11 有意如此）。
- **同一访客的号码与 BSUID 落到不同联系人**：两个身份各自按落点通知；同时带两者的事件按号码找，应答会把号码那边的负责人写到两个身份的对话行上，与按 BSUID 发的通知可能来回。罕见（第 1 阶段第八节第一条），不另处理。
- **联系人删了又来**：旧联系人名下的副本仍按编号随 Chatbot 删；新联系人另有负责人。
- **CRM 用户被停用**：CRM 里负责人不变，Chatbot 照旧把对话给他；他已经登录不了 CRM，签不出令牌；工作台账号要运营者停用（LINK L-9）。
- **令牌被拦或过期**：弹窗被拦当场提示；60 秒内没打开、点了两次，工作台提示回 CRM 重新点（LINK 6.2）。
- **`conv` 指向的对话这个人看不到**（负责人刚改了）：工作台停在列表（LINK 6.2 第 5 步）。
- **`workbench_reply` 的回复人已不是 CRM 用户**：`sent_by` 存 id，显示「工作台」。
- **同一秒的消息与 `before`**：留到下一次清理；旧消息因四舍五入最多晚一秒，同样留到下一次（3.4）。
- **发件箱积压**：Chatbot 长时间不可用时一个身份可能有多行；按时刻取舍，不会把旧的盖掉新的。
- **第 4 步到第 4 项前端上线之间**：CRM 回复框发不出、提示失败（6.3）。
- **CRM 时钟回拨**：`owner_set_at` 取「旧值加 1 毫秒」兜底，同一个联系人不会倒退；落点换到另一个联系人时，新落点的时刻取「现在」，回拨超过两次操作的间隔才会比旧落点的时刻早（同一台主机，不另处理）。

## 十五、对已批准文档的改动

| 文件 | 改动 |
|---|---|
| [chatbot-events.md](chatbot-events.md) | 文件头加一行指向本文；新加第十节：认不出的类型回 `ignored`；新增事件类型、`conversation_ref`、宽松字段；应答加负责人、`duplicate` 再找联系人；表结构加两个编号列与两种来源；`agent_reply` 到第 5 项删。第一至九节原文不动 |
| [chatbot-replies.md](chatbot-replies.md) | 文件头加一行；新加第十五节：发送、重试、交还、24 小时窗口相关的节与条在第 4 项上线后作废，`agent_reply` 到第 5 项作废；第七节已完成；第八、九节仍有效（`sent_by` 改由 `workbench_reply` 写） |
| [chatbot-phase3.md](chatbot-phase3.md) | 文件头加一行；新加第十六节：第 1 项实时刷新保留；第 2 项认领作废、转派保留；第 3 项模板作废（三列留作历史）；第 4 项媒体出站作废、入站未登记且需另写设计；对应的例子、边缘情况与第十四、十五节补充一并交代 |

其他仓库：hub `DECISIONS.md` 的 E-21、J-04 由另一会话按 LINK 改写，不在本 PR。

## 十六、登记第一批时的补充（2026-12-10，CRM-TASK-101 至 105）

第十一节草案的 CR-1 至 CR-5 登记为 CRM-TASK-101 至 105（第 1 项「收事件」），对应关系与范围不变。下面是登记时写死的细节，Kelvin 2026-12-10 在登记 PR kelvinpang90/acuven_crm_demo#289 上批准（原话「批准，合并」）。

1. **迁移号**：101 取 021（`down_revision` 020），CRM-TASK-020 的删列迁移顺延为 022、依赖改为 101（第八节说的「两者互换」）。这样第 1 步不用等一个不相关的删列。第八节的 023（第 2 项）、024（第 5 项）不变，所以 023 的 `down_revision` 是 022：CR-6 登记时依赖 CRM-TASK-020；020 那时若还没做，再互换一次。
2. **`author_kind` 降级**：021 的 downgrade 先把 `workbench`、`phone` 改成 `agent` 再收窄取值（MySQL 严格模式下，表里还有这两种值时收窄会失败），不可还原；AI 本来就把它们当 `agent`（M-12）。
3. **分层**：接口层（103）做第 3.2、3.3 节与 M-11 的宽松校验，服务（102）只收已校验的值：编号是 1 至 64 字符的字符串或空，模板名与语言、`crm_user_ref` 是合规的值或空。`messages_purged` 的删除放在新文件 `chatbot_purge_service.py`，`before` 由接口转成 naive UTC 再交给它。
4. **编号写在哪**：`handover_changed` 找不到联系人时什么都不写（它本来就不建联系人）；`agent_reply` 只在返回 `stored`（第一次确认）时补那条客服消息的编号；`delivery_status` 不看编号。
5. **截到秒**只对事件新建的消息（含两种新来源），接管时刻等其他时间的存法不变。
6. **`messages_purged` 什么时候 422**：缺 `conversation_ref` 或 `before` 键，或 `before` 既不是 `null` 也解析不了。第 3.4 节只要求合规时必须回 200，这几种是 Chatbot 的 bug，进它的告警。`visitor` 里不是字符串的 `phone`、`bsuid` 当作没有。
7. **接口细节**：认不出的类型记 INFO 时，`event_id` 是字符串才记；`conversation_ref` 为布尔时不算整数，当作没有。M-11 的 WARNING 只在键有值但不合规时记，缺省或 `null` 是正常情况、不记（`phone_reply` 通常不带 `crm_user_ref`）。`phone_reply` 带了合规的 `template` 也存模板名与语言（第 3.3 节「同形，带了也照收」）。`bot_id` 的校验照现有模型（所有事件相同），两种新来源不存它。`messages_purged` 的 `visitor` 不是对象时也当作没有。
8. **消息接口不用改**：会话、联系人消息等接口已原样返回 `author_kind` 与按 `sent_by` 查出的 `sent_by_name`，所以 CR-3 的「消息接口返回新来源」只加测试，不改 `routers/messages.py`。
9. **AI 的对照**（105）：五处共用一个小函数，不各写一份；只改作者取值，不改提示词与消息范围。
10. **谁来做**：OpenClaw 对 `crm_os` 已暂停（2026-12-09），五项由人工会话实现（分支、Draft PR、另一个会话独立审查、CI 全绿后 Claude 验证合并），放在 planning-v1「后续计划」。按第十节第 1 步，101 至 103 合并部署之后才告诉 Chatbot 可以推新事件、带对话编号。

## 十七、登记第二批时的补充（2026-12-10，CRM-TASK-106 至 113）

第十一节草案的 CR-6 至 CR-12（第 2 项「负责人」、第 3 项「进入工作台」）登记为 CRM-TASK-106 至 113。下面是登记时写死的细节，Kelvin 2026-12-10 在登记 PR（kelvinpang90/acuven_crm_demo#302）上批准，原话「批准，合并」。

1. **编号与拆分**：CR-6 → 106；CR-7 拆成 107（`set_owner`、落点函数、新建五处与转派，第 4.2 节与第 4.3 节第 1 条）与 108（四种落点变化，第 4.3 节第 2 条），否则验收标准超过 8 条；CR-8 → 109、CR-9 → 110、CR-10 → 111、CR-11 → 112、CR-12 → 113。依赖与第十一节相同（107 的 CR-2 依赖已上线）。迁移 023 的 `down_revision` 是 022（CRM-TASK-020 已上线）。
2. **上线前提**：109 合并之前，由人确认 Chatbot 的 `/internal/crm/owner` 已上线（LINK L-T4，第 9 节第 2 步）。更早上线不出错，只是每条通知都会被拒、按退避重试、满 24 小时放弃并记 ERROR；107、108 早于 109 上线时，发件箱的行留在表里，109 上线后发出（已满 24 小时的放弃）。所以 106 至 110 建议排在 Chatbot 第 2 步之后合并；111 至 113 不受影响（`WORKBENCH_URL` 留空，按钮不显示）。
3. **表（106）**：主键用普通自增整数；毫秒时间在 MySQL 上是 `DATETIME(3)`，其他方言是普通时间类型（测试用 SQLite）；回填取迁移时在 Python 里算出的一个 UTC 时刻（截到毫秒），含已软删除的联系人；发件箱不加外键（联系人只软删除）。联系人转成字典给接口时不返回 `owner_set_at`（第九节「不在页面显示」）。
4. **落点与身份（107）**：事件服务现有的 `_contact_by_phone` / `_contact_by_bsuid` 移到 `owner_service`、事件服务改为引用（反过来引用会循环导入），不另写一份；联系人的号码身份是 `normalize_phone(phone)`，存的是规范化不了的原样号码时没有号码身份。发件箱一行只放一个身份（`phone` 与 `bsuid` 只有一个有值）。
5. **调用处（107）**：新建的五处（手工、导入、事件、邮件、AutoCount）都在新联系人必填字段赋完值之后、第一次 flush 之前调 `set_owner(…, notify=False)`（对象还没写库，只赋值，不锁、不比旧值、不 flush），flush 之后才有的路由指派仍在原处、改由它写入；这样收件箱刷新钩子只在原来就会触发的地方触发（预审发现：flush 之后再写负责人会被钩子当成更新）。已写库的对象，`set_owner` 先 flush，再 `SELECT … FOR UPDATE` 加 `populate_existing` 锁住并重读，旧时刻取锁后的值。发件箱的 `contact_id` 是落点联系人的 id。邮件入站建联系人时传了模型没有的 `status` 参数（现有缺陷，现有测试都替换了这一步），107 一并去掉。AutoCount 新建的联系人没有负责人，也记时刻。编辑联系人只在真的换了负责人时 `notify=True`，在其他字段写入之后调用，所以同时改了号码时按改后的号码求落点（旧号码由 108 处理）；同一负责人再提交一次不调用（不推时刻）。
6. **落点变化（108）**：先推被改联系人 X 自己的时刻 t，落空时空负责人通知的时刻就用它（第 4.3 节第 2 条表中「删联系人」一行的做法推广到四种写入）。每个身份的新落点 Y（可以就是 X）都再推一次时刻，取现在、Y 旧值加 1 毫秒与 M 加 1 毫秒三者中最晚的（`set_owner` 加可选参数 `not_before`），M 为 t 与当前持有这个身份的所有未删除联系人时刻中最大的：这个身份以前的落点要么是 X（时刻已推到 t），要么仍持有这个身份，所以新时刻一定严格晚于 Chatbot 那边记的时刻。只取前两者时，旧时刻比现在还晚就会被 Chatbot 忽略（两轮预审发现，第 4.3 节第 2 条「时刻推到现在」据此细化，例 9「推到 t1 之后」照此成立）。锁住新落点后再核，最多三次。编辑接口现在不能改 BSUID，只处理号码；换负责人与改号码同时发生时先处理换人。AutoCount 同步只在未删除联系人规范化后的号码真的变了时处理，号码没变或联系人已软删除都不写任何行（同步每 60 秒一次，避免把行写脏；同步现在也会更新已软删除的联系人，它们不是任何身份的落点）。
7. **发送（109）**：签名函数与组请求头移到 `utils/chatbot_signature.py`，发送服务改为引用它（模板服务原本就从发送服务引入，跟着生效）；`_post_chatbot` 留在发送服务里（测试替换它）。调度器同一时刻只跑一次；每行处理完各自提交；退避的 `attempts` 取加 1 之后的值，即第一次失败后 20 秒、之后 40、80 秒……封顶 1 小时；满 24 小时在发之前判断。日志不写号码、BSUID 与请求体。
8. **应答（110）**：不改 `process_event` 的返回值；接口在事件处理完、提交之前，按与事件相同的找法（只找）再找一次联系人，找到就带两个键。这样 `duplicate` 与更旧被忽略的 `handover_changed` 自然也带。现有接口测试里断言整个应答的地方随之改，只改这一类断言（四个文件：两个事件接口测试、意图标注事件测试、回复接口测试）。
9. **令牌（111）**：`WORKBENCH_URL` 只能有协议、主机与端口（有路径、查询、片段或用户信息都算格式不对），格式不对按未配置处理：用 Settings 的字段校验器在构造配置时校验一次、改为空串并记一条 ERROR，之后每次读取不再记；去掉末尾斜杠。签发函数在未配置时抛错，由接口先判断。
10. **接口（112）**：成功时用本项目 `/api/` 统一的成功外壳，`data` 为 `{"url": …}`（第 5.1 节写的 `{"url": …}` 指的就是 `data`）；这个接口自己返回的 200、403、503 都带 `Cache-Control: no-store`（共用登录依赖的 401 不改）。联系人详情由服务返回字典、没有响应模型，所以不改 `schemas/contact.py`（`ContactResponse` 只用于列表的文档）；部署读 `.env`，compose 不用改，只补 `DEPLOY.md`；`backend/.env.example` 也逐项列着这类变量，但契约把 `.env*` 一律当敏感路径、任务不能改，112 合并后由运营者另开小 PR 补上三项空值。
11. **按钮（113）**：只放收件箱 WhatsApp 会话头部与联系人详情；「回复框的位置也放一个」属于第 4 项（6.1，回复框换成提示加按钮），不在 113。请求进行中按钮不可再点。联系人详情面板拿到的是列表行，没有 `workbench_reply_available`，面板按联系人 id 自己调一次详情接口取它，切换联系人时丢弃旧结果。验证段如实写有没有在浏览器里操作过。
12. **谁来做**：登记时按第十六节第 10 条放在 planning-v1「后续计划」、由人工会话实现；Kelvin 2026-12-10 改为交给 OpenClaw Worker 做，逐项移进「当前计划」（先移 106），Worker 合并部署后照常自动收尾。

## 十八、登记第三批时的补充（2026-12-11，CRM-TASK-114 至 124）

第十一节草案的 CR-13 至 CR-18（第 4 项「收件箱改只读」、第 5 项「清理」）登记为 CRM-TASK-114 至 124。第十六、十七节的登记记录原写「等第 4 步真机验收之后再登记」，Kelvin 2026-12-11 要求继续登记 CRM 的任务，所以提前登记；**什么时候能做不变**：仍要等第 4 步验收通过。下面是登记时写死的细节。

1. **什么时候能做**：114 放 planning-v1「已阻塞」，其余十项都直接或间接依赖它、放「后续计划」，它没完成就排不上。解除阻塞要两个条件：第 4 步真机验收通过（Kelvin），以及照当时的 master 复核这十一项——107 至 113 会改到同一批文件、新加测试，复核它们有没有引用这里要删的东西、文件清单够不够、107 的测试有没有用到认领两列、迁移号 026 有没有被占用（原定 024，被 CRM-TASK-131、133 的丢单原因占了 024、025 而顺延，2026-12-22）；改了实质内容的重跑设计预审。复核后一个 PR 把 114 移到「后续计划」，其余自动跟上。第 5 步不能退回（LINK 第 9 节）：115 上线起，CRM 这边就没有回复的后路了。
2. **编号与拆分**：CR-13 → 114；CR-14 → 115（模板接口）、116（模板服务）、117（文字发送与重试的接口）与 118（发送与重试的业务函数）；CR-15 → 119（交还与整个发送服务）、120（认领与返回字段）、121（AI 起草回复只支持邮件）；CR-16 → 122；CR-17 → 123；CR-18 → 124。第十一节说 CR-14 整个删掉两个服务、交还留给 CR-15，照做走不通：交还的业务函数就在 `chatbot_send_service.py` 里，模板服务又引用发送服务。所以按依赖从外往里删：先模板接口、模板服务，再发送与重试，最后交还连同整个文件。119 依赖 109，因为签名函数要先移到共用文件；第六节 6.1 表里各项的去留不变。
3. **前端（114）**：提示一直显示，按钮按第 5.2 节的条件显示，与会话头部那个共用一套处理。「发送中」是 CRM 自己发送时的 45 秒计时，没有发送就没有它：历史上未确认的客服消息一律显示「未确认送出」（M-9）。
4. **模板（115、116）**：消息的模板三列与接口返回的 `template_name` 保留。重试模板消息的分支在发送服务里，随 118 删；在那之前重试还能用，所以守住它的测试先搬到发送与回复的测试文件里，不跟着模板的测试一起删。
5. **发送与重试（117、118）**：例 13 的「404」由一个专门的测试文件守住，115、117、119、120 各加自己删掉的路径。原来用发送接口验证「无权就不发」的测试改为验证邮件发送接口。
6. **交还（119）**：`write_response_handover` 只给同步响应用，随发送服务一起删；接管状态此后只由 `handover_changed` 事件写。`CHATBOT_SEND_URL`、`CHATBOT_SEND_SECRET` 保留，只用来通知负责人（4.4）。
7. **认领与返回字段（120）**：换负责人时不再清认领两列（第 4.2 节的「清认领照旧」到此为止）；库里残留的认领没有人读，等 123 删列。
8. **AI 起草（121）**：请求照旧要带 `channel`，只接受 `email`。提示词不改（里面 WhatsApp 的字数一句对邮件没有影响），所以不用重新评测；评测样例里 8 个 WhatsApp 的只把渠道改成邮件，保住「已付款但单据显示未付」「问报价单里没有的产品」这些情况。
9. **删列（122、123）**：分两次部署，理由同第七节。两列没有索引与外键，不用先删索引。回退时列加回来、值不还原。
10. **`agent_reply`（124）**：之后按第 3.1 节认不出的类型处理，字段残缺的也回 200 `ignored`，不再 422。历史客服消息（`author_kind=agent`）照旧显示。
11. **做完之后**：十一项都上线后由人告诉 Chatbot，它才做 L-T8（删接口）与 L-T9（去掉 `crm_inbox`）（第十节第 5 步）。
12. **解除阻塞前的复核（2026-12-24，对照 master `c3f1489`）**：第 1 条要求的复核做完了，只差第 4 步真机验收。结果：
    - 迁移号 026 没有被占用，前一版是 025；107 至 113 与之后的任务没有新引用这里要删的接口、服务与字段；文件清单够用。
    - 114：Kelvin 2026-12-18 起页面改动先出视觉稿，补在 [docs/design/inbox-readonly/](design/inbox-readonly/README.md)，任务点名照它做（Kelvin 同日确认）。
    - 115：要搬走的夹具会替换模板服务，照原样搬过去，116 删掉模板服务后那个测试文件就导入失败，而 116 改不到它；写明搬过去的夹具不再引用模板服务。
    - 120：107 的测试没有用到认领两列，去掉 `test_owner_service.py` 这一项；`_not_assigned` 现在也给签工作台链接的接口用，写明留着。
    - 124：110 的测试里有一条把 `agent_reply` 当已知类型，由「若有」改成点名那一条。
