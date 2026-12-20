# crm_os 任务记录

> 只放 OpenClaw 的 run 写的任务记录，每个任务一段：做了什么、偏离了什么、验证到什么程度。新的一段加在分隔线下面、其他记录之前，不改别的任务的记录。
> 人工会话（登记任务、改计划、临时需求）不改这个文件，计划与记录写在 [todo.md](todo.md)：两边改同一个文件，run 就会以 `branch_outdated` 失败。
> CRM-TASK-113 及以前的任务记录留在 [todo.md](todo.md)，没有搬过来。

---

## CRM-TASK-109 后台发送负责人通知

设计：docs/chatbot-workbench.md 第 4.4 节、第十七节第 2、7 条；设计闸门 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] 新文件 `backend/app/utils/chatbot_signature.py`：`request_signature`（HMAC-SHA256，密钥为 `CHATBOT_SEND_SECRET` 的 UTF-8 字节，签「时间戳.原始请求体」，返回 `sha256=` 加十六进制）与组请求头的 `signed_headers`。
- [x] `chatbot_send_service.py` 删掉自己的 `_request_signature`，`_post_chatbot` 改为用 `signed_headers`；`_post_chatbot` 仍留在发送服务里，发送、重试、模板与交还的逻辑不变。
- [x] 新文件 `backend/app/tasks/owner_notifier.py`：照 `autocount_poller` 用 APScheduler 每 10 秒跑一次（`max_instances=1`）；URL 或密钥为空时只记一条 INFO、不启动；`main.py` 在启动与关闭时开停它。
- [x] 每次取 `next_attempt_at` 不晚于现在的行，按 id 升序最多 50 行；`created_at` 已满 24 小时的不发、记 ERROR 后删行。
- [x] 逐行 POST 到 `CHATBOT_SEND_URL` 去掉末尾斜杠加 `/internal/crm/owner`，请求体为 `type`、`visitor`（`phone`、`bsuid`）、`owner_ref`、`owner_set_at`（UTC、三位毫秒、`Z` 结尾），单次总时限 10 秒。
- [x] 200 删行；422 记 ERROR 后删行；其他状态码与异常记 WARNING，`attempts` 加 1，`next_attempt_at` = 现在 + min(10 秒 × 2^attempts, 1 小时)，`last_error` 存状态码或异常类名（截到 300 字符）；每行各自提交，一行出错回滚后继续下一行。
- [x] 日志只写行 id、联系人 id 与结果；模块注释写明后台单进程、以后多实例要加行锁。
- [x] 新测试 `backend/tests/test_owner_notifier.py`：五种结果、退避计算、`last_error` 截断、满 24 小时放弃、最多 50 行且按 id、一行出错不影响其他行、未配置不跑与配置后的调度、请求体与签名验证、签名函数本身、发送服务引用共用签名；每条测试写明守住的验收标准。现有发送、重试、模板、交还测试未改。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。
