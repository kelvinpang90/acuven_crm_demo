# crm_os 任务记录

> 只放 OpenClaw 的 run 写的任务记录，每个任务一段：做了什么、偏离了什么、验证到什么程度。新的一段加在分隔线下面、其他记录之前，不改别的任务的记录。
> 人工会话（登记任务、改计划、临时需求）不改这个文件，计划与记录写在 [todo.md](todo.md)：两边改同一个文件，run 就会以 `branch_outdated` 失败。
> CRM-TASK-113 及以前的任务记录留在 [todo.md](todo.md)，没有搬过来。

---

## CRM-TASK-126 改密码的业务规则：校验、计次锁定与带条件的写库，演示账号除外

设计：docs/change-password.md 第 3.2、3.3 节，第四节前两条，第十节第 2、3 条；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] 新文件 `backend/app/demo_accounts.py`：`DEMO_ACCOUNT_EMAILS` 是 `seed.py` 建的六个用户的邮箱，`is_demo_account(email)` 转小写后比较；`seed.py` 未改。
- [x] `auth_service` 新增异常 `PasswordChangeError`（`code`，WRONG_PASSWORD 时带 `remaining`，文字只有错误码）与 `change_password(user, current_password, new_password, db)`：按第 3.2 节表格依次判断演示账号、新密码不足 8 个码点、新密码含空字符或编不成 UTF-8、新密码的 UTF-8 超过 72 字节、邮箱被锁、当前密码不对、新旧相同，碰到第一条不符就抛对应错误码；当前密码含空字符、编不成 UTF-8 或超过 4096 个字符直接算不对并计次，不交给 bcrypt。
- [x] 当前密码正确且新旧不同时先清错误计数，再执行 `UPDATE users SET password_hash = 新哈希 WHERE id = 本人 AND password_hash = 校验过的哈希`，只按更新的行数判断，没有更新到就抛 `PASSWORD_CHANGED_ELSEWHERE`；更新到之后自己提交，提交成功才用新哈希签一对新令牌返回；写库之后不再访问 Redis，不写任何日志。`generate_tokens` 加了可选参数 `password_hash`，不传时与原来相同。
- [x] 登录与改密码共用计数与锁定：`is_account_locked`、`increment_login_attempts`、`reset_login_attempts` 的 Redis 键都改用转成小写的邮箱；登录的判断顺序与返回内容未改。按第十节第 3 条，部署前用大写邮箱记着的旧计数不迁移。
- [x] `database.py` 的引擎加 `hide_parameters=True`，其余参数不变。
- [x] 新测试 `backend/tests/test_change_pwd_service.py`，Redis 用内存替身换掉 `get_redis`：名单与 `seed.py` 一致且不分大小写；设计例 1 至 7（例 1 旧令牌两张失效、新令牌调 `/api/auth/me` 与刷新都成功，例 6 在校验之后、更新之前由另一会话改掉密码）；八个错误码、先后顺序与码点和字节的边界；各种坏的新旧密码只抛 `PasswordChangeError`；邮箱大小写不同时与登录合计次数、锁定互相生效；登录的返回内容不变；Redis 各处出错时密码不变；写库后不碰 Redis；提交失败时不签令牌；应用日志不含密码、哈希与令牌；引擎设了 `hide_parameters`，按同一设置报错的文字里没有参数值。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-125 登录令牌带密码指纹，密码一改旧登录全部失效

设计：docs/change-password.md 第 3.1 节、第十节第 1 条；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] `utils/security.py` 新增 `password_fingerprint(password_hash)`：以 `SECRET_KEY` 的 UTF-8 字节为密钥、对哈希的 UTF-8 字节做 HMAC-SHA256，取十六进制前 32 个字符；另加 `fingerprint_matches(claim, password_hash)`，`pwd` 不是字符串或含非 ASCII 字符时直接算不符，否则用 `hmac.compare_digest` 与重算的指纹比较。
- [x] `auth_service.generate_tokens` 给访问令牌与刷新令牌都放声明 `pwd`，其他声明与到期时间不变。
- [x] `dependencies.get_current_user` 查到用户之后、判断停用之前比较指纹，不符回 401；停用且指纹相符仍回 403。
- [x] `auth_service.refresh_access_token` 在查到用户之后、判断停用之前比较指纹，不符时由刷新接口照旧回 401 `TOKEN_ERROR`；黑名单、令牌类型、用户不存在与停用的判断和返回不变。
- [x] 管理员经现有 `PUT /api/users/{id}` 重设密码后，哈希变了，那个人原来的两种令牌自然失效；`routers/users.py` 未改。令牌、指纹与哈希都不写日志。
- [x] 新测试 `backend/tests/test_pwd_fingerprint.py`：真实令牌走 `/api/auth/login`、`/api/auth/me`、`/api/auth/refresh` 与用户更新接口，不替换 `get_current_user`，Redis 用内存替身换掉 `get_redis`；覆盖指纹算法、登录令牌可用、改哈希后两种令牌失效、缺 `pwd`／类型不对／含非 ASCII 字符回 401、停用与指纹不符同时成立回 401、只停用回 403、黑名单与令牌类型照旧、设计例 8、哈希不变时反复请求与刷新照常、解开的令牌里没有密码哈希、应用日志不含令牌指纹与哈希；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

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
