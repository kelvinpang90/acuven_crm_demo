# 第 4 阶段：收件箱只读、回复归工作台：CRM 侧设计

> 状态：**待 Kelvin 批准**。本阶段任务的设计闸门引用本文件所在的 PR；设计一变，批准作废。
> 起因：Kelvin 2026-12-09 定（`acuven_chatbot` 会话）：人工回复界面归顾客侧 Chatbot，自带工作台是**唯一**的回复界面（K-1）；
> CRM 收件箱不再回复，只保留对话正文的只读副本，由 Chatbot 推送，CRM 不改，删除跟着 Chatbot 走（K-2）。
> 上位设计：`acuven_chatbot` 仓库 `docs/product/DESIGN_CRM_LINK.md` 0.3（Kelvin 2026-12-10 批准，PR kelvinpang90/acuven_chatbot#41，`60f2ae1`；下称 **LINK**）。
> LINK 第 8 节列了 CRM 要做的五项，并要求 CRM 登记任务前先按它修订本仓库的对接设计。本文就是这次修订：把五项落到本仓库的表、接口、页面与任务上。
> LINK 已定的内容本文照抄要点、不重新讨论；本文自己定的（LINK 没写到、或要按本仓库现状落地的）编号为 M-1 起，需要 Kelvin 拍板的列在第十三节。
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
| 4 | 收件箱改只读 | WhatsApp 会话去掉回复框、模板、认领、交还、重试、24 小时窗口、AI 起草回复；保留看、接管与送达状态、简报、翻译、标签、转派 | 第 5 步前半（第 4 步真机验收通过之后） |
| 5 | 清理 | 认领两列等不再用的列与 `agent_reply` 的处理，在第 4 项之后另外的任务里删 | 第 5 步之后 |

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
| L-14、第 9 节 | 切换五步；第 5 步「先 CRM、后 Chatbot」：先删 CRM 的回复框，免得 Chatbot 先删了接口、CRM 发送拿到 404 被当成「结果不明」 |

本文定的（批准本文即同意；不同意的指出编号）：

| # | 决定 | 另一种做法 |
|---|---|---|
| M-1 | 只读只针对 WhatsApp 会话；邮件会话的回复框、邮件的 AI 起草、回复框翻译都保留（Q1） | 邮件也一并改只读 |
| M-2 | 会话头部的「转派」（改负责人）保留：它改的是 CRM 负责人，正是 L-3 要同步给工作台的那个值（Q2） | 只读收件箱里也去掉转派，只在联系人页改 |
| M-3 | 给旧消息补对话编号、以及按访客删没有编号的消息，只动 Chatbot 推来的消息（`author_kind` 非空）；CRM 接 Chatbot 之前的 WhatsApp 消息不是副本，不补、不随 Chatbot 删（Q3） | 照 LINK 字面，按联系人补、删它所有没编号的 WhatsApp 消息 |
| M-4 | 负责人通知用 MySQL 里的发件箱表，与改负责人同一个事务写入，后台轮询发送 | Redis 队列（与改负责人不在同一个事务，提交后入队前崩溃就丢） |
| M-5 | 建联系人时不发负责人通知（Chatbot 那边的对话一定会再来事件，应答里带着负责人）；只有已存在的联系人改负责人、被删除时才发（Q4） | 建联系人也发（表格导入一次会发几百条无用的通知） |
| M-6 | 通知失败按退避重试 24 小时，之后放弃并记 ERROR；下一个事件的应答会把负责人补上（Q4） | 一直重试 |
| M-7 | 「负责人设定时刻」对每个联系人严格递增：取「现在」与「上次的时刻加 1 毫秒」中较晚的一个 | 直接取现在（同一毫秒两次变更，Chatbot 按到达先后取舍，可能取到旧的） |
| M-8 | 「去回复」只在 WhatsApp 会话与有 WhatsApp 消息的联系人上显示，且三项配置都填了才显示 | 所有联系人都显示 |
| M-9 | 已有的「未确认送出」客服消息只读显示原标记，不能再重试（Q5） | 保留重试 |

## 三、收事件（第 1 项）

### 3.1 认不出的类型

现状：请求模型里 `type` 是固定的几个值，别的值整体 422，Chatbot 把它进死信、不重试（[chatbot-events.md](chatbot-events.md) 第四节）。

改为，验签照旧，然后：

1. 请求体不是 JSON 对象，或没有字符串 `type`：422（照旧）。
2. `type` 不在本版认得的类型里：**200 `{"result": "ignored"}`**，不再校验其余字段、不改任何数据，记一条 INFO（`event_id` 与 `type`）。
3. 认得的类型照旧严格校验，不合法 422；多余的字段照旧忽略。

认得的类型：`customer_message`、`ai_reply`、`console_reply`、`agent_reply`（到第 5 项删掉）、`handover_changed`、`delivery_status`，以及新增的 `workbench_reply`、`phone_reply`、`messages_purged`。

### 3.2 对话编号

- 每个事件新增可选字段 `conversation_ref`（Chatbot 的 `customer_conversation.id`）：字符串或整数，CRM 一律存成字符串，最长 64；缺省或 `null` 视为没有（旧版 Chatbot）。
- 消息类事件（`customer_message`、`ai_reply`、`console_reply`、`workbench_reply`、`phone_reply`）新建的消息存进 `messages.conversation_ref`。
- `agent_reply` 确认那条 CRM 消息时，它的 `conversation_ref` 为空就补上。
- 联系人上记最近一次：消息类事件与 `handover_changed`，只要按访客找到（或建了）联系人且事件带编号，就写进 `contacts.wa_conversation_ref`。
  事件按先后队列一条一条投，最后处理的就是最近的。重复的消息事件（`duplicate`）不改它。
- **补旧消息**：写入前这个联系人的 `wa_conversation_ref` 为空（第一次得到编号）时，同一事务里把这个联系人 `channel=whatsapp`、`author_kind` 非空、`conversation_ref` 为空的消息都补上这个编号（M-3）。
  之后编号变了（Chatbot 那边旧对话行被清理、同一顾客开了新的一行）不再补。

### 3.3 `workbench_reply` 与 `phone_reply`

LINK 只写了要带什么，没写字段放在哪；CRM 按下面的形状收（与现有消息事件一致），Chatbot 实现 L-T4 时照这个形状推。对不上的地方登记任务前两边核对。

```json
{
  "type": "workbench_reply",
  "occurred_at": "…", "visitor": {…}, "conversation_ref": "…",
  "message": {"wa_message_id": "wamid.…", "body": "正文；模板为填好参数后的正文"},
  "template": {"name": "crm_followup", "language": "en"},
  "crm_user_ref": "CRM 用户 id 或 null"
}
```

- `message` 必填；`template` 可省或为 `null`（文本回复）；`crm_user_ref` 可省或为 `null`（回复的人没绑定 CRM，例如主管）。`phone_reply` 同形，没有 `template`、`crm_user_ref` 也接受。
- 照现有消息事件处理（找或建联系人、按 `wa_message_id` 去重、`assigned_to` 取联系人当前负责人、`created_at` 取 `occurred_at`），出站、已读：

| 事件 | `author_kind` | `sent_by` | 其他 |
|---|---|---|---|
| `workbench_reply` | 新值 `workbench` | `crm_user_ref`（超过 36 字符的记 WARNING、按 `null` 存） | 有模板时存 `template_name`、`template_language`；`template_params` 留空（事件不带参数） |
| `phone_reply` | 新值 `phone` | 空 | — |

- 收件箱显示：`workbench` 显示「工作台 · 名字」（名字按 `sent_by` 查用户，查不到或为空只显示「工作台」）；`phone` 显示「手机 App」。
- 不触发意图与紧急度标注（那只对顾客消息）。

### 3.4 `messages_purged`

LINK 6.5：Chatbot 删掉推过 CRM 的对话的消息之前，先推这条；CRM 拒收（422）时 Chatbot 不进死信，一直重试并告警，**后面所有事件都堵住**。所以 CRM 的格式要求只写到够用为止，下面这些都满足就必须回 200：

| 字段 | 要求 |
|---|---|
| `type` | `messages_purged` |
| `conversation_ref` | 必填，非空字符串或整数 |
| `before` | 必填，`null` 或带时区的 ISO 8601 时刻 |
| `visitor` | 对象；`phone`、`bsuid` 都可省或为 `null`；`phone` 无法规范化时当作没有（**不**像别的事件那样 422） |
| `reason`、`occurred_at`、`event_id` | 可省；有也不校验取值、不存 |

处理（一个事务，任何数据库错误回 5xx，Chatbot 重试）：

1. 删 `conversation_ref` 等于它、且 `created_at` 早于 `before`（`before` 为 `null` 时不限时间）的消息。不看联系人是否已删除：已软删除联系人名下的副本也删。
2. 切换前的副本（没有编号）：再删 `conversation_ref` 为空、`channel=whatsapp`、`author_kind` 非空、时间条件同上，且访客一方（入站看 `sender_id`，出站看 `recipient_id`）等于 `visitor.phone` 或 `visitor.bsuid` 的消息（M-3）。
   事件存消息时访客一方填的就是号码（没有号码填 BSUID），所以按这两列找，不经联系人：号码冲突、联系人已删、号码改过都不影响。
3. 第 1、2 步删到了消息的联系人，删掉它的 `conversation_triage`（意图与紧急度标签由最近 10 条消息算出，删了一部分就不再可信；顾客下一条消息会重新算）。
4. 不删联系人、商机、任务（含从聊天生成的跟进）、活动、备注、`ai_requests`（只有功能名与结果，不存正文，E-16）。
5. 删到了返回 `stored`，一条都没删到返回 `ignored`；重投同一条只会是 `ignored`。应答不带负责人（第四节）。

`before` 向下取整到秒、CRM 的时间列也只到秒，「早于」是严格小于：与 `before` 同一秒的消息留到下一次清理（LINK 已接受）。

**测试**：表驱动地覆盖上表每个字段的边界（整数编号、`before` 为 `null`、`visitor` 空对象、号码无法规范化、未知的 `reason`、多余字段），都回 200。

### 3.5 应答

照旧顶层 `{"result": …}`，第 2 项上线后加负责人（4.4）。

## 四、负责人（第 2 项）

### 4.1 设定时刻

- `contacts` 加 `owner_set_at`：`DATETIME(3)`，UTC（本仓库时间列一律存不带时区的 UTC，这一列多到毫秒），可空。
- 迁移把**所有**联系人填成迁移那一刻（LINK 只要求有负责人的；没负责人的也填，免得应答里出现「负责人为空、时刻也为空」，Chatbot 那边没有对应的写法）。
- 之后每次经 4.2 的函数改，取「现在」与「本行旧值加 1 毫秒」中较晚的（M-7）。

### 4.2 一个函数

新文件 `owner_service.py` 的 `set_owner(db, contact, owner_id)` 是 `contacts.assigned_to` 与 `owner_set_at` 唯一的写入处：写两列；按 4.3 决定是否写一条通知。下面这些地方都改成调它：

| 现在写 `assigned_to` 的地方 | 说明 |
|---|---|
| `contact_service.create_contact` | 手工新建（含路由引擎指派） |
| `contact_service.import_contacts` | 表格导入新建（含自动指派） |
| `chatbot_event_service._find_or_create_contact` | 事件建联系人 |
| `email_service` 入站建联系人 | |
| `autocount_service` 同步新建 | 没有负责人，也要记时刻 |
| `contact_service.update_contact` | 编辑联系人改负责人；收件箱会话头部的转派走同一个接口 |
| `contact_service.soft_delete_contact` | `assigned_to` 不动（CRM 里留着原负责人），但时刻照样前移、通知里报 `owner_ref: null` |

LINK 6.1 还提到「分派规则重新分派」「导入合并」：本仓库现在没有这两种操作（路由引擎只在新建时用；导入只新建或给已有联系人加商机，不改负责人）。以后加的话也走这个函数。

### 4.3 通知 Chatbot

- **什么时候写通知**：已存在的联系人改了负责人（`update_contact` 里真的换了人）或被软删除，且它有号码或 BSUID，且 `CHATBOT_SEND_URL`、`CHATBOT_SEND_SECRET` 都配了。新建不写（M-5）。
- **发件箱**：新表 `chatbot_owner_outbox`，与改负责人同一个事务写入（M-4）。一行存发送时要的全部内容：`visitor` 的号码与 BSUID（取改动那一刻联系人上的值）、`owner_ref`、`owner_set_at`。
- **发送**：新后台任务（沿用 `backend/app/tasks/` 的轮询器写法）每 10 秒取到期的行，按 id 先后，每次最多 50 行，逐行 `POST <CHATBOT_SEND_URL>/internal/crm/owner`：

  ```json
  {"type": "owner_changed", "visitor": {"phone": "60123456789", "bsuid": null}, "owner_ref": "CRM 用户 id 或 null", "owner_set_at": "2026-12-10T08:00:00.123Z"}
  ```

  签名与第 2 阶段发送相同（`CHATBOT_SEND_SECRET`，`<时间戳>.<原始请求体>` 的 HMAC-SHA256），单次总时限 10 秒。
- **结果**：200 删行。422（请求体不对，重发也不会对）记 ERROR、删行。其余（401、404、503、其他 5xx、超时、连接失败）记 WARNING，`attempts` 加 1，下次时间 = 现在 + min(10 秒 × 2^attempts, 1 小时)；
  行创建已满 24 小时的，不再发，记 ERROR、删行（M-6）。
- 不合并同一联系人的多行：Chatbot 按时刻只认不更旧的，先后无所谓；后台单进程，不会两个实例抢同一行（以后多实例要加行锁，注释写明）。

### 4.4 收事件的应答带负责人

- 按访客找到（或建了）未删除联系人的事件——消息类事件（`stored` 与 `duplicate` 都算）与 `handover_changed`——应答加两个键：

  ```json
  {"result": "stored", "owner_ref": "CRM 用户 id 或 null", "owner_set_at": "2026-12-10T08:00:00.123Z"}
  ```

  值取这个事件处理完、提交前联系人上的 `assigned_to` 与 `owner_set_at`；时刻按 UTC、三位毫秒、以 `Z` 结尾输出。
- `duplicate` 现在在找联系人之前就返回；改为返回前再按访客找一次联系人（只找，不建、不补）。
- 不带这两个键：没找到联系人的 `ignored`、`delivery_status`、`agent_reply`、`messages_purged`、认不出的类型、所有错误应答；联系人的 `owner_set_at` 为空（迁移之后不应发生）时也不带，并记 WARNING。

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

- 位置：收件箱 WhatsApp 会话头部；联系人详情。
- 显示条件（M-8）：联系人接口新返回 `workbench_reply_available`：三项配置都填了、且这个联系人至少有一条 WhatsApp 消息。收件箱的 WhatsApp 会话本来就有消息，所以只看配置。
- 点击（LINK 6.2 第 1 步）：在点击处理函数里**同步**先 `window.open("", "_blank")` 开一个空白标签页（浏览器不会当弹窗拦下）；返回 `null`（仍被拦）就提示「浏览器拦下了新标签页」、不调接口。
  再调 5.1：成功后把那个标签页的 `opener` 置空，再把它导到返回的网址；失败就关掉那个标签页，按错误码提示（403 无权、503 未配置、其他「暂时无法打开工作台」）。
- 中英文案。

### 5.3 配置

| 项 | 说明 |
|---|---|
| `WORKBENCH_URL` | 工作台对浏览器的地址（只到域名与端口，`http` 或 `https` 开头）；格式不对按未配置处理，启动时记 ERROR |
| `WORKBENCH_TENANT` | 工作台的租户代号（阶段 3 前一个 Chatbot 实例只关联一套 CRM，所以只有一个，LINK L-2） |
| `CHATBOT_LOGIN_SECRET` | 与 Chatbot 的 `CRM_LOGIN_SECRET` 同值；必须与 `CHATBOT_EVENTS_SECRET`、`CHATBOT_SEND_SECRET` 都不同（Kelvin 生成时保证，代码不比较）。轮换：Chatbot 先把旧值放进 `CRM_LOGIN_SECRET_PREVIOUS`、新值放进 `CRM_LOGIN_SECRET`，再改 CRM |

`DEPLOY.md` 的环境变量清单补这三项（空值）。

## 六、收件箱改只读（第 4 项）

### 6.1 去掉的

后端：

| 去掉 | 现在在哪 |
|---|---|
| `POST /api/messages/whatsapp/send`、`GET /api/messages/whatsapp/templates`、`POST /api/messages/whatsapp/send-template`、`POST /api/messages/{id}/whatsapp/retry` | `routers/messages.py`；服务 `chatbot_send_service.py`、`chatbot_template_service.py` 整个删 |
| `POST /api/contacts/{id}/whatsapp/handback`、`POST` 与 `DELETE /api/contacts/{id}/claim` | `routers/contacts.py`；服务 `claim_service.py` 整个删 |
| 联系人与会话列表返回的 `wa_reply_window_until`、`reply_claimed_by`、`reply_claimed_by_name`、`reply_claimed_until` | `contact_service.py`、`schemas/contact.py` |
| AI 起草回复的 WhatsApp 用法：`POST /api/ai/conversations/{id}/reply-draft` 只再接受 `channel=email`，`whatsapp` 回 422 | `routers/ai.py`、`ai_assist_service.py` |
| 上面这些的测试 | `backend/tests/` 下对应文件（登记时逐个列） |

前端：

| 去掉 | 现在在哪 |
|---|---|
| WhatsApp 会话的回复框（窗口提示、发送、发送中与 45 秒、AI 起草、回复框翻译、「发模板」） | `pages/Inbox/ReplyBox.tsx` 的 WhatsApp 分支；邮件分支不动（M-1） |
| 模板弹窗 | `pages/Inbox/TemplateDialog.tsx` 整个删 |
| 认领、释放、接手、「X 正在处理」、交还 AI、重试、「发送中」计时 | `pages/Inbox/ConversationView.tsx`、`pages/Inbox/MessageList.tsx` |
| 对应的接口调用、类型、文案 | `services/messages.ts`、`services/contacts.ts`、`services/ai.ts`、`types/index.ts`、`locales/*/inbox.json` |

WhatsApp 会话里原来放回复框的位置换成一行提示：「回复请到工作台」加「去回复」按钮（按钮的显示条件同 5.2）。

### 6.2 留着的

会话列表与详情、新消息实时刷新（推送）、接管状态、送达状态与失败原因、消息来源（AI · 行业、控制台、客服 · 名字、工作台 · 名字、手机 App、模板 · 名字）、AI 会话简报、每条消息上的翻译、意图与紧急度标签、会话头部的转派（M-2）、邮件会话的全部功能。
其他不依赖回复框的 AI 功能（从聊天生成跟进、客户摘要、信息提取）照旧读副本。

历史上的客服消息（`author_kind=agent`）照旧显示；当时「未确认送出」的只显示原标记，没有重试按钮（M-9）。

### 6.3 先前端、后后端

第 4 项拆成前端与后端两个任务，前端先上线：后端先删的话，还开着的旧页面点发送拿到 404。前端上线后旧接口无人调用，再删后端。
第 4 步（演示号切到工作台）到第 4 项上线之间，CRM 回复框还在：Chatbot 对关联渠道的发送、发模板、交还一律回 422 `moved_to_workbench`；
CRM 现有的结果分类把 422 当「明确没发出」（删掉这条、提示发送失败），交还提示失败，都不会留下「结果不明」的消息。这段时间只该很短，不为它改代码。

## 七、清理（第 5 项）

照第 2 阶段删 `is_gateway` 的做法分两次部署（[chatbot-replies.md](chatbot-replies.md) 第十四节第 12 条：先取消映射、再删列）：

1. 模型取消 `reply_claimed_by`、`reply_claimed_until` 的映射；推送钩子（`inbox_events.py`）的监听列去掉这两列；删 `agent_reply` 事件的处理（之后它按认不出的类型回 `ignored`）。
2. 迁移删这两列。

留着的列：`messages.sent_by`（`workbench_reply` 要用）、`template_name`、`template_language`、`template_params`（历史消息与工作台模板回复要用）、联系人的接管三列。

## 八、表结构与配置

迁移号登记时定；021 已预留给 CRM-TASK-020（删 `is_gateway` 列），下面暂按 022 起。

| 迁移 | 表 | 改动 | 属于 |
|---|---|---|---|
| 022 | `messages` | 加 `conversation_ref` 字符串 64 可空、加索引；`author_kind` 的取值加 `workbench`、`phone` | 第 1 项 |
| 022 | `contacts` | 加 `wa_conversation_ref` 字符串 64 可空 | 第 1 项 |
| 023 | `contacts` | 加 `owner_set_at` `DATETIME(3)` 可空，迁移时全部填迁移那一刻 | 第 2 项 |
| 023 | 新表 `chatbot_owner_outbox` | `id` 自增主键；`contact_id` 字符串 36；`phone` 字符串 30 可空；`bsuid` 字符串 128 可空；`owner_ref` 字符串 36 可空；`owner_set_at` `DATETIME(3)`；`attempts` 小整数默认 0；`next_attempt_at` 时间（加索引）；`last_error` 字符串 300 可空；`created_at` | 第 2 项 |
| 024 | `contacts` | 删 `reply_claimed_by`、`reply_claimed_until` | 第 5 项 |

配置：新增 `WORKBENCH_URL`、`WORKBENCH_TENANT`、`CHATBOT_LOGIN_SECRET`（5.3）。`CHATBOT_SEND_URL`、`CHATBOT_SEND_SECRET` 留着，第 4 项之后只用来通知负责人（4.3）。`CHATBOT_EVENTS_SECRET` 两项不变。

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
| 1 | **CRM** | 第 1 项：CR-1 → CR-2 → CR-3；CR-4（显示工作台与手机 App 回复）在第 4 步前任何时候 | Chatbot 发新事件、带对话编号都不会进死信 |
| 2 | Chatbot | — | 演示号照推事件，带对话编号；CRM 开始存编号、补旧消息 |
| 3 | **CRM** | 第 2 项：CR-5 → CR-6 → CR-7 → CR-8；第 3 项：CR-9 → CR-10 → CR-11；`WORKBENCH_URL` 先留空 | 线上行为不变（按钮不显示；应答多两个键、负责人变了开始通知） |
| 4 | 运营者 | Kelvin 生成第三把密钥，同值写进 CRM 的 `CHATBOT_LOGIN_SECRET` 与 Chatbot 的 `CRM_LOGIN_SECRET`；CRM 填 `WORKBENCH_URL`、`WORKBENCH_TENANT`，重启；真机验收（LINK 第 12 节） | 回复只在工作台；CRM 回复框残留但发不出（6.3）。出问题：Chatbot 关掉关联即恢复，CRM 不用改 |
| 5 前半 | **CRM** | 第 4 项：CR-12（前端）→ CR-13、CR-14（后端） | CRM 不再调发送、模板、交还；**通知 Chatbot 后**它才做 L-T8 删接口 |
| 5 之后 | **CRM** | 第 5 项：CR-15 → CR-16 | — |

第 4 项必须等第 4 步真机验收通过：在那之前回退要靠 CRM 回复框还能用。

## 十一、任务拆分草案

只是草案，**不写进 `.platform/`**；登记时按当时的代码核对路径、定编号（暂从 CRM-TASK-101 起），碰个人数据与改表的都跑设计预审。后端测试只在 CI（`backend`）执行。

| 代号 | 层 | 内容 | 预计改的文件 | 依赖 | 设计闸门 |
|---|---|---|---|---|---|
| CR-1 | 数据库 | 迁移 022 与模型 | 迁移、`models/message.py`、`models/contact.py`、迁移测试、`tasks/todo.md` | — | 本文件 |
| CR-2 | 业务规则 | 3.2 至 3.4：存编号与补旧消息、`workbench_reply` 与 `phone_reply`、`messages_purged` 删除与删标签 | `services/chatbot_event_service.py`、新的删除服务、两个测试文件、`tasks/todo.md` | CR-1 | 本文件 |
| CR-3 | 接口 | 3.1 认不出的类型回 `ignored`；请求模型接受编号与三种新事件（`messages_purged` 按 3.4 的宽松格式）；消息接口返回新来源 | `routers/internal_chatbot.py`、`schemas/chatbot_event.py`、`routers/messages.py`、测试、`tasks/todo.md` | CR-2 | 本文件 |
| CR-4 | 前端 | 收件箱显示「工作台 · 名字」「手机 App」；中英文案 | `pages/Inbox/ConversationView.tsx`、`types/index.ts`、两个 `inbox.json`、`tasks/todo.md` | CR-3 | 不适用（只展示） |
| CR-5 | 数据库 | 迁移 023 与模型（`owner_set_at` 回填、发件箱表） | 迁移、`models/contact.py`、新模型、`models/__init__.py`、迁移测试、`tasks/todo.md` | CR-1 | 本文件 |
| CR-6 | 业务规则 | 4.1 至 4.3 的 `set_owner`，七个调用处改用它，写发件箱 | 新的 `owner_service.py`、`contact_service.py`、`chatbot_event_service.py`、`email_service.py`、`autocount_service.py`、测试、`tasks/todo.md` | CR-5、CR-2 | 本文件 |
| CR-7 | 业务规则 | 4.3 发件箱的发送任务（签名、退避、24 小时放弃）与启动 | 新的 `tasks/owner_notifier.py`、`main.py`、测试、`tasks/todo.md` | CR-6 | 本文件 |
| CR-8 | 接口 | 4.4 应答带负责人（含 `duplicate` 再找联系人） | `routers/internal_chatbot.py`、`services/chatbot_event_service.py`、测试、`tasks/todo.md` | CR-6、CR-3 | 本文件 |
| CR-9 | 业务规则 | 5.1 的令牌签发与配置三项 | 新的 `workbench_link_service.py`、`config.py`、测试、`tasks/todo.md` | CR-1 | 本文件 |
| CR-10 | 接口 | 5.1 接口；联系人返回 `workbench_reply_available`；`DEPLOY.md` 变量清单 | `routers/contacts.py`、`services/contact_service.py`、`schemas/contact.py`、`DEPLOY.md`、测试、`tasks/todo.md` | CR-9 | 本文件 |
| CR-11 | 前端 | 5.2「去回复」按钮（收件箱头部、联系人详情）与开窗做法；中英文案 | `pages/Inbox/ConversationView.tsx`、`pages/Contacts/ContactDetailPanel.tsx`、`services/contacts.ts`、`types/index.ts`、`inbox.json` 与 `contacts.json` 中英各一、`tasks/todo.md` | CR-10 | 本文件（开工作台的入口） |
| CR-12 | 前端 | 6.1 前端部分：WhatsApp 会话只读、删模板弹窗、认领、交还、重试；回复框位置换成提示加按钮 | 6.1 前端表里的文件、`tasks/todo.md` | CR-11；第 4 步验收通过 | 不适用（只删界面） |
| CR-13 | 接口与服务 | 6.1 后端：删发送、重试、模板的路由与两个服务及测试 | `routers/messages.py`、两个服务、对应测试、`tasks/todo.md` | CR-12 已部署 | 不适用（只删功能） |
| CR-14 | 接口与服务 | 6.1 后端：删认领、交还的路由与服务，联系人不再返回窗口与认领字段，起草回复只接受邮件 | `routers/contacts.py`、`claim_service.py`、`contact_service.py`、`schemas/contact.py`、`routers/ai.py`、`ai_assist_service.py`、对应测试、`tasks/todo.md` | CR-12 已部署 | 不适用（只删功能） |
| CR-15 | 数据库（模型） | 第七节第 1 步 | `models/contact.py`、`services/inbox_events.py`、`chatbot_event_service.py`、`schemas/chatbot_event.py`、`routers/internal_chatbot.py`、测试、`tasks/todo.md` | CR-13、CR-14 已部署 | 不适用 |
| CR-16 | 数据库 | 第七节第 2 步：迁移 024 删认领两列 | 迁移、迁移测试、`tasks/todo.md` | CR-15 已部署 | 本文件（删列） |

CR-13、CR-14 删的测试文件多，`allowed_change_paths` 可能超过 12 个，登记时按实际文件数再拆。

## 十二、每条改变数据的规则：操作前 → 操作 → 操作后

例子里：联系人 C1（号码 `60123456789`，负责人销售 S1），Chatbot 那边它的对话编号 `501`。

1. **认不出的类型**
   - 操作：Chatbot 推 `type=foo_bar`（签名对）。
   - 后：200 `ignored`，不改数据；记 INFO。签名不对的照旧 401。
2. **第一次得到编号**
   - 前：C1 有 3 条 J-04 时代的 WhatsApp 消息（`author_kind` 非空、无编号）与 1 条 8 月 CRM 自己号码收的消息（`author_kind` 为空）；`wa_conversation_ref` 空。
   - 操作：`customer_message`（`conversation_ref=501`）到达。
   - 后：新消息编号 501；那 3 条补成 501；8 月那条不动；C1 `wa_conversation_ref=501`。应答（第 2 项上线后）带 S1 与 C1 的设定时刻。
3. **工作台回复**
   - 操作：`workbench_reply`（`wamid.W`、`crm_user_ref=S1`、模板 `crm_followup`/`en`）。
   - 后：出站消息，`author_kind=workbench`、`sent_by=S1`、`template_name=crm_followup`；收件箱显示「工作台 · Mei」。再投一次：`duplicate`。
4. **删除**
   - 前：编号 501 的消息 10 条，最早 11-01、最晚 12-09 15:00:00；C1 有意图标签。
   - 操作：`messages_purged`（`conversation_ref=501`、`before=2026-12-01T00:00:00Z`、`reason=retention`）。
   - 后：12-01 之前的删掉，之后的留着；C1 的标签删掉；C1、它的商机与跟进任务都在。返回 `stored`；重投返回 `ignored`。
5. **切换前没编号的副本**
   - 前：已删除的联系人 C0（同号码）名下有 2 条 Chatbot 推来、没有编号的消息。
   - 操作：`messages_purged`（`conversation_ref=777`、`before=null`、`visitor.phone=60123456789`）。
   - 后：编号 777 的全删；C0 那 2 条按 `sender_id` / `recipient_id` 对上号码，也删。
6. **改负责人**
   - 前：C1 负责人 S1，`owner_set_at` 10:00:00.000。
   - 操作：经理在收件箱头部把 C1 转给 S2。
   - 后：同一事务：`assigned_to=S2`、`owner_set_at`=现在（例如 10:05:12.345）、发件箱一行（号码、S2、10:05:12.345）。10 秒内发出，Chatbot 回 200，删行。
7. **同一毫秒改两次**
   - 前：上一条的 `owner_set_at` 10:05:12.345。
   - 操作：同一毫秒内又改成 S3。
   - 后：`owner_set_at`=10:05:12.346（M-7），两行通知，Chatbot 无论先收到哪条，最后都是 S3。
8. **通知发不出**
   - 操作：Chatbot 宕机 30 小时。
   - 后：退避重试；行满 24 小时记 ERROR、删行。顾客下一条消息的应答把负责人补上。
9. **删联系人**
   - 操作：管理员删 C1。
   - 后：`deleted_at` 有值、`assigned_to` 仍是 S2、`owner_set_at` 前移；通知 `owner_ref: null`。顾客再来消息：新建 C1'，按路由指派，应答带新负责人。
10. **签令牌**
    - 操作：S2 在 C1 的会话里点「去回复」。
    - 后：新标签页打开 `<WORKBENCH_URL>/workbench/#crm=<令牌>`，令牌 `sub=S2`、`conv=501`、60 秒有效。S1 对 C1 调这个接口：403。
11. **只读之后**
    - 前：CR-12 至 CR-14 已上线。
    - 操作：旧的前端缓存调 `POST /api/messages/whatsapp/send`。
    - 后：404；不调 Chatbot，不存消息。

## 十三、需要 Kelvin 拍板

| # | 问题 | 选项 | 建议 |
|---|---|---|---|
| Q1 | 邮件会话也改只读吗（M-1） | A 只改 WhatsApp，邮件照旧回复（含邮件的 AI 起草、回复框翻译）；B 邮件也改只读 | **A**：K-1 管的是经 Chatbot 收发的对话，邮件由 CRM 自己的 SMTP 发，与工作台无关；LINK 写「删 AI 起草回复」时没提邮件 |
| Q2 | 只读收件箱里留不留「转派」（M-2） | A 留；B 去掉，只在联系人页改负责人 | **A**：改的是 CRM 负责人，L-3 本来就要它；去掉只会让销售多跳一页 |
| Q3 | 补编号与按访客删的范围（M-3） | A 只动 Chatbot 推来的消息；B 照 LINK 字面，联系人名下所有没编号的 WhatsApp 消息 | **A**：B 会把 CRM 接 Chatbot 之前、经 CRM 自己号码收发的历史当成副本随 Chatbot 删掉（条数没有上 VPS 查） |
| Q4 | 负责人通知的范围与放弃（M-5、M-6） | A 只在已有联系人改负责人与删除时发，24 小时后放弃；B 新建也发、一直重试 | **A**：Chatbot 那边的对话一定还会来事件，应答会补上；B 在导入时发几百条没用的通知，一直重试则堵发件箱 |
| Q5 | 历史上「未确认送出」的客服消息（M-9） | A 只显示标记，不能重试；B 保留重试 | **A**：重试要调 `/internal/crm/send`，第 5 步之后这个接口就没了 |

## 十四、边缘情况

- **Chatbot 版本比 CRM 新**：认不出的事件直接 `ignored`，里面的内容 CRM 没存（例如以后再加的事件类型）。所以 Chatbot 加新事件类型之前，CRM 要先上线对应的处理，与 L-12 同一个道理。
- **已知类型的事件不合法**：仍 422、进 Chatbot 死信（第 1 阶段规则不变），只有 `messages_purged` 例外（Chatbot 一直重试）。
- **`messages_purged` 一直被拒**：只会是 CRM 的 bug（格式之外的拒绝都是 5xx）；队列堵住、Chatbot 告警，修好 CRM 后自动恢复（LINK L-11 有意如此）。
- **号码改了、号码冲突修正了**：Chatbot 按访客号码记负责人；CRM 改了联系人号码，或删掉重复的联系人让同号码改挂另一个联系人，Chatbot 那边要到这个访客下一个事件才拿到新负责人。不另发通知。
- **联系人删了又来**：旧联系人名下的副本仍按编号随 Chatbot 删；新联系人另有负责人。
- **CRM 用户被停用**：CRM 里负责人不变，Chatbot 照旧把对话给他；他已经登录不了 CRM，签不出令牌；工作台账号要运营者停用（LINK L-9）。
- **令牌被拦或过期**：弹窗被拦当场提示；60 秒内没打开、点了两次，工作台提示回 CRM 重新点（LINK 6.2）。
- **`conv` 指向的对话这个人看不到**（负责人刚改了）：工作台停在列表（LINK 6.2 第 5 步）。
- **`workbench_reply` 的回复人已不是 CRM 用户**：`sent_by` 存 id，显示「工作台」。
- **同一秒的消息与 `before`**：留到下一次清理（3.4）。
- **发件箱积压**：Chatbot 长时间不可用时一个联系人可能有多行；按时刻取舍，不会把旧的盖掉新的。
- **第 4 步到第 4 项上线之间**：CRM 回复框发不出、提示失败（6.3）。
- **CRM 时钟回拨**：`owner_set_at` 取「上次加 1 毫秒」兜底，对同一个联系人不会倒退；不同联系人之间无所谓。

## 十五、对已批准文档的改动

| 文件 | 改动 |
|---|---|
| [chatbot-events.md](chatbot-events.md) | 文件头加一行指向本文；新加第十节：返回表里「请求体不合法 422」不再包括认不出的类型；新增事件类型与 `conversation_ref`；应答加负责人。第一至九节原文不动 |
| [chatbot-replies.md](chatbot-replies.md) | 文件头加一行；新加第十五节：发送、重试、交还、24 小时窗口（第一、三、五、六节与相关的 R1 至 R3、R6、R8，第十一节例 1 至 5、7 至 9）在第 4 项上线后作废；第七节已完成；第八、九节仍有效（`sent_by` 改由 `workbench_reply` 写） |
| [chatbot-phase3.md](chatbot-phase3.md) | 文件头加一行；新加第十六节：第 1 项实时刷新保留（第 5 项后监听列去掉认领两列）；第 2 项认领作废、转派保留；第 3 项模板作废（三列留作历史）；第 4 项媒体出站作废、入站未登记且需另写设计 |

其他仓库：hub `DECISIONS.md` 的 E-21、J-04 由另一会话按 LINK 改写，不在本 PR。
