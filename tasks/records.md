# crm_os 任务记录

> 只放 OpenClaw 的 run 写的任务记录，每个任务一段：做了什么、偏离了什么、验证到什么程度。新的一段加在分隔线下面、其他记录之前，不改别的任务的记录。
> 人工会话（登记任务、改计划、临时需求）不改这个文件，计划与记录写在 [todo.md](todo.md)：两边改同一个文件，run 就会以 `branch_outdated` 失败。
> CRM-TASK-113 及以前的任务记录留在 [todo.md](todo.md)，没有搬过来。

---

## CRM-TASK-165 三种看板加成交预测

设计：docs/sales-forecast.md 第 5.3 节与第十节，视觉稿 docs/design/sales-forecast/README.md 与 boards 里的 dashboard 画板；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `frontend/src/pages/Dashboard/SalesForecast.tsx`：新组件，自己取 `GET /api/dashboard/forecast`；载入时只在这张卡片里显示现有的占位条，失败时写「没有载入成功，请再试一次」与「重试」（`role="alert"`），重试再取一次；组件消失或重试后，之前那次请求返回的结果不再使用。
- [x] 同一文件：每个月一块，依次是月份与月份名（`Intl.DateTimeFormat` 按界面语言、从接口的年月按 UTC 写）、合计与它是什么（本月有已成交的写「已成交加预计」，其余写「预计」）、横条、目标与差多少、按阶段的明细、「看这 N 单」；没设目标时写「没设目标」，不画竖线、不写差多少；明细只列有单的行，顺序是已成交、谈判中、跟进中、潜在客户，一行都没有时写「还没有预计在这个月成交的单」。
- [x] 同一文件：三条横条用同一个刻度，整宽是三个月里合计与目标的最大值，全是 0 时只画灰底；用普通的 `div`，已成交 `emerald-600`、预计主色，两段之间留 2px，目标是上下各超出 4px 的 2px 竖线，整条对读屏隐藏。
- [x] 同一文件：金额在组件里写成 RM 加带千分位的整数，不缩写；差额先取整，再按大于、小于、等于 0 写还差、超出、刚好到目标；说明里的三个比例取自接口第一个月 `open` 的 `percent`。
- [x] 同一文件：「看这 N 单」去 `/pipeline?close=<该月的组>`，N 是进行中的单数，0 单时不显示；下面一行写已过期（红字）、没填日期、更晚的单数与没打折的金额，分别去 `close=overdue`、`none`、`later`，0 单的不写，三组都是 0 时整行不显示；都用站内的 `Link`，手机上至少 44px 高。
- [x] 同一文件：1280px（`xl`）以上三个月并排，更窄时上下排、中间用分隔线隔开。
- [x] `frontend/src/pages/Dashboard/AdminDashboard.tsx`、`ManagerDashboard.tsx`、`SalesDashboard.tsx`：在最上面那排数字下面放这个组件，看板其他部分不变。
- [x] `frontend/src/services/dashboard.ts`：加预测的类型与 `getForecast`。
- [x] `frontend/src/locales/{zh,en}/dashboard.json`：新对象 `forecast`，文案照 README 的文案表，英文分单复数用 `_one`、`_other`；阶段名用现有的 `statusLabels`；只用项目现有的 Tailwind 类名。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-164 漏斗页加预计成交日的筛选

设计：docs/sales-forecast.md 第 5.4 节与第十节，视觉稿 docs/design/sales-forecast/README.md 与 boards 里的 pipeline 三张画板；其余照 CRM-TASK-157 的做法；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `frontend/src/pages/Pipeline/PipelineFilters.tsx`：新增并导出 `CLOSE_BUCKETS`（`overdue`、`this_month`、`next_month`、`third_month`、`later`、`none`）；筛选行最后多一个原生下拉，三种角色都有，读屏名称「预计成交日」，选项「全部日期」加六组，有值时与其他下拉同样用主色边框、文字与一成底色；桌面照旧 168px、放不下时换行。
- [x] 同一文件：手机上的网格固定两列，搜索框独占一行、下拉每行两个；销售没有负责人下拉，预计成交日占满第三行；都至少 44px 高。
- [x] `frontend/src/pages/Pipeline/index.tsx`：从网址读 `close`，不在六组里的当没选、留在网址里不动；有值时写进网址、作为 `close` 发给接口，与其他条件一样算进「找到几单」「清除筛选」「没有符合条件的商机」、`limit` 回到 100、卡片的返回地址与浏览器后退；从别的页面带着 `close` 进来时照它筛选。
- [x] 同一文件：记下画面上这批数据取的时候带不带 `close`；带的时候，拖到「已成交」保存成功、或拖到「已流失」在弹窗里保存成功后，把刷新计数加一重新取一次；原有的「期间有取数就再取一次」与它合成一次，一次保存最多多取一次；失败与取消照旧；不带 `close` 时拖动的行为不变。
- [x] `frontend/src/services/pipeline.ts`：`PipelineQuery` 加可选的 `close`，没选的不发；取数仍只经由页面里唯一的 effect。
- [x] `frontend/src/locales/{zh,en}/common.json`：`pipelineFilter` 加 `close`、`allCloseDates` 与 `closeOptions`，文案照 README 的文案表；只用项目现有的 Tailwind 类名。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-163 商机弹窗与客户详情能填预计成交日，过期的标红

设计：docs/sales-forecast.md 第 5.1、5.2 节与第十节，视觉稿 docs/design/sales-forecast/README.md 与 boards 里的 edit、contact、pipeline-desktop 画板；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `frontend/src/pages/Pipeline/DealEditModal.tsx`：新增并导出 `CLOSE_DATE_MIN`（2000-01-01）、`CLOSE_DATE_MAX`（2099-12-31）、`checkCloseDate`（`badInput` 为「日期没有填完整」，`rangeUnderflow` 或 `rangeOverflow` 为「年份要在 2000 到 2099 之间」，日期框不在就不查）与 `CloseDateField`（浏览器自带的 `type="date"`，有错时边框变红、下面写提示，手机上至少 44px 高）。
- [x] 同一文件：金额下面多一项「预计成交日」，状态是已成交或已流失时不显示、不检查、不发；只在与打开时不同才发，清空发空字符串；保存前检查不过就不保存；改了日期或状态后提示消失；切换状态让日期框消失时，填了一半或超出范围的还原成打开时的日期，填好的新日期留着。
- [x] `frontend/src/pages/Contacts/ContactDetailPanel.tsx`：新建商机多一项「预计成交日（可以不填）」，检查相同；没填或状态是已成交时不发；选已成交让日期框消失时不合格的清空；保存成功后整个表单连同日期清空；新建失败时用现有的 toast 写 `lostReason.saveFailed`，表单与填好的内容留着；收起表单时日期的提示一并清掉；状态选项不变。
- [x] `frontend/src/pages/Pipeline/PipelineCard.tsx`：新增并导出 `DealCloseDateLine`，进行中的单有日期才写「预计成交 日期」，早于浏览器的今天（按本地年月日拼成字符串比较）用红字写「已过预计成交日 日期」；漏斗卡片在负责人下面、客户详情的商机列表在金额下面都用它。
- [x] `frontend/src/types/index.ts` 的 `Deal` 与 `frontend/src/services/pipeline.ts` 的 `PipelineStageDeal` 加 `expected_close_date`；`frontend/src/services/deals.ts` 的新建与修改参数加可选的 `expected_close_date`。
- [x] `frontend/src/locales/{zh,en}/common.json`：新对象 `dealCloseDate`（`label`、`labelOptional`、`incomplete`、`yearRange`、`expected`、`overdue`），文案照 README 的文案表；只用项目现有的 Tailwind 类名。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-162 成交预测接口与漏斗的预计成交日筛选

设计：docs/sales-forecast.md 第 4.3、4.4 节；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `backend/app/routers/dashboard.py` 新增 `GET /api/dashboard/forecast`：没有参数，三种角色都能用；先由本地依赖 `_require_credentials`（`HTTPBearer(auto_error=False)`）检查凭据，不带 `Authorization` 头或不是 Bearer 时回 401，再用 `get_current_user` 解析用户，无效登录同样 401；`dependencies.py` 与其他接口不变；当前时间由模块里的 `_now()` 取一次（UTC），交给 `forecast_service.build_forecast`，结果用 `ok()` 包好返回。现有的看板接口与它们的角色限制没有改。
- [x] `backend/app/routers/pipeline.py` 的 `GET /api/pipeline` 多一个可以不传的 `close`，类型是六个代码的 `Literal`，别的值与空字符串由框架回 422；给了时 `_now()` 只取一次并换成 UTC 日期，把 `forecast_service.close_conditions` 加进筛选条件，所以只剩这一组进行中的单，已成交与已流失两栏为空、单数与金额是 0；角色范围、客户归档条件、排序、`limit`、`count`、`total_value` 都照旧，`owners` 仍在筛选之前算，不受 `close` 影响；不传 `close` 时不取时间，结果与原来相同。
- [x] 新测试 `backend/tests/test_forecast_api.py`：把两个路由的 `_now` 固定在 2026-12-27 10:00 UTC；三种角色的预测范围、响应外层格式、不带 `Authorization` 头、非 Bearer 与无效登录都是 401 且不取时间、现有看板接口的角色限制；六个代码都收、不认识的值与空字符串 422；不传 `close` 时漏斗与原来一样；每组在三种角色下只留范围内这一组的进行中单、已成交与已流失为空、排序不变；`close` 与负责人、优先级一起用；范围外的负责人仍为空；`owners` 不受 `close` 影响；`close` 下的 `limit` 与整栏单数；每次请求只取一次时间、UTC+8 的元旦凌晨仍算 12 月 31 日；六组在三种角色下预测的单数与金额等于漏斗同一 `close` 五栏之和，数据含已归档客户、已删除的单以及带日期的已成交与已流失单。每条测试写明守住的验收标准。

**偏离了什么**

- 无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-161 成交预测的分组规则与三个月的统计

设计：docs/sales-forecast.md 第 4.2、4.3 节与第十节第 2 条；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] 新文件 `backend/app/services/forecast_service.py`，只有业务函数，没有加路由。
- [x] `close_conditions(bucket, today)`：六组的唯一定义，返回进行中三种状态加日期条件；边界都是今天或 UTC 月初，左闭右开，每单恰好落在一组；不认识的代码抛 `ValueError`；不含角色范围与客户归档的条件。
- [x] `build_forecast(db, *, user, now)`：`now` 必须带时区（否则 `ValueError`），换成 UTC 后只取一次日期，三个月与各组都由它推算；进行中的单排除已删除的商机、客户已删除或已归档的，各组都用 `close_conditions` 取；负责人范围用 `owner_scope`，管理员含没有负责人的单。
- [x] 比例写在常量 `STAGE_PERCENTS`（谈判中 60、跟进中 30、潜在客户 10），进行中的三种状态也由它得出；每月每阶段先加总再乘比例，`Decimal` 计算、`ROUND_HALF_UP` 到分，预计合计是三个取整后的数之和，最后才转成小数。
- [x] 已成交按 `won_at` 落在该月 UTC 起止之间（左闭右开）、状态已成交、没有删除，不看客户是否归档；目标是 `owner_scope` 范围内用户该月目标之和，没有记录或合计为 0 时 `target_amount` 与 `gap` 是 null；`gap` 是目标减合计，可以是负数。
- [x] 返回的键、顺序与形状照 4.3：`as_of`、三个月（`open` 固定三项、谈判中在前）、`overdue`、`later`、`undated`，没有单的写 0。
- [x] 新测试 `backend/tests/test_forecast_service.py`：六组边界（昨天、今天、本月最后一天、下个月第一天与最后一天、再下个月第一天与最后一天、之后一天、没有日期）；1 月、11 月与 12 月的跨年；UTC 换算与不带时区的 `now`；0.05 乘 10% 得 0.01、先加总再乘、预计是取整后之和、设计例子的数；已归档与已删除的客户、已删除的商机；三种角色与无团队销售的范围与目标；没设目标、目标为 0、超出目标；`won_at` 在月初零点与前一秒；日期还在但已成交或已流失的单不进任何一组；返回形状与全为 0。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-160 演示数据配上预计成交日与后两个月的目标

设计：docs/sales-forecast.md 第三节与第十节第 1 条；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `backend/seed.py`：新函数 `utc_today()`、`add_months()`、`target_months(today)`、`expected_close_dates(today)`；`seed()` 开头取一次 UTC 当天日期，目标与日期都由它推算。
- [x] 进行中的 15 单按第十节第 1 条的表填日期：已过期 5、17（往前 7 天、3 天）；本月 2、15（本月最后一天）；下个月 3、16、19（10、15、20 日）；再下个月 6、11、18（10、15、20 日）；更晚 9（再往后一个月的 15 日）；4、7、8、10 与已成交、已流失的单不填。
- [x] 目标只给三位销售，各有上个月、本月、下个月、再下个月四条，数额与单数沿用原来的；两位经理的目标去掉；跨年按月份序号推算。脚本最后打印的目标说明改为 previous、current and next 2 months × 3 sales。
- [x] 商机的其他内容、客户、跟进、任务、消息与 `wipe` 不变；也没有对任何数据库运行 `seed.py`。
- [x] 新测试 `backend/tests/test_seed_forecast.py`：把会话工厂换成测试的 SQLite、密码哈希换成假的、关闭引擎换成空操作，用当天与 1 月 1 日、1 月 31 日、2 月 28 日、12 月 31 日各跑一遍 seed，断言每组的单与单数、已成交与已流失没有日期、目标的人与月份与数额、没有经理的目标；`expected_close_dates` 与 `target_months` 用这四天各测一次具体结果。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-159 商机与漏斗接口能填、能返回预计成交日

设计：docs/sales-forecast.md 第 4.1 节与第十节第 7 条；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] `backend/app/schemas/deal.py`：`DealCreate` 与 `DealUpdate` 加 `expected_close_date`。校验在 Pydantic 转换之前先查写法：只收 `YYYY-MM-DD` 的字符串（数字、带时间的写法、别的格式、不存在的日子都 422），再查 2000-01-01 到 2099-12-31，可以是过去的日期。新建时不传或 null 为空、空字符串 422；修改时另外收空字符串，原样传给 service。
- [x] `backend/app/services/deal_service.py`：新建时存入日期；修改时日期不走通用的字段复制，不是 null 才处理，空字符串换成空值再赋给日期列；状态规则（成交、流失、重新打开）不碰它，不写跟进记录。`_deal_to_dict` 多返回 `expected_close_date`（年月日或 null）。
- [x] `backend/app/routers/pipeline.py`：漏斗卡片多返回 `expected_close_date`（年月日或 null）。
- [x] 新测试 `backend/tests/test_deal_expected_close.py`（会提交的 `committing_client`）：新建不传、null、日期、空字符串；修改设、改、清空、不传、null、只改标题、与其他字段同时传；数字时间戳 1790035200、带时间的写法等一律 422 且商机不变；两天边界收、往外一天 422；五种状态都收，填改清空不改状态、不写跟进记录；成交、流失、重新打开日期保留；列表、新建、修改与漏斗卡片的返回。每条测试写明守住的验收标准。
- [x] `test_pipeline_filters.py` 的 `CARD_FIELDS` 与 `test_project_from_deal_api.py` 的 `test_pipeline_card_keeps_its_other_fields` 各加上 `expected_close_date`。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-158 商机表加预计成交日一列

设计：docs/sales-forecast.md 第三节；设计闸门 kelvinpang90/acuven_crm_demo#426。

**做了什么**

- [x] 新迁移 `backend/alembic/versions/029_add_deal_expected_close_date.py`（revision 029，down_revision 028）：upgrade 只给 `deals` 加 `expected_close_date`（`Date`，可空，没有默认值）；不加索引，不动现有的行，旧商机一律为空。
- [x] downgrade 只删这一列；迁移说明写明降级会丢掉填过的日期，之后再升级也不还原。
- [x] `backend/app/models/deal.py` 映射 `expected_close_date: Mapped[date | None]`（`Date`，可空，没有 Python 或数据库默认值），注释写明是销售估计的成交日、成交或流失后保留不动。没有业务代码读写这一列。
- [x] 新测试 `backend/tests/test_migration_029_expected_close.py`，写法照 `test_migration_024_deal_lost.py`：迁移号与 down_revision；内存 SQLite 最小 `deals` 表（一行）上 upgrade 再 downgrade，列出现又消失、索引不变、行与其他列的值不变、旧行的新列为空；MySQL 方言离线生成的语句只有加这一列（`DATE`）与删这一列；迁移说明写明降级丢失；模型与迁移一致、编译成 MySQL 的 `DATE`。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-157 漏斗页加搜索框与三个筛选，超过一百单可以再显示

设计：docs/pipeline-filter.md 第五节与第十节，视觉稿 docs/design/pipeline-filter/README.md 与 boards 里的画板；设计闸门不适用（纯前端），设计与视觉稿见 kelvinpang90/acuven_crm_demo#424。

**做了什么**

- [x] `frontend/src/pages/Pipeline/PipelineFilters.tsx`（新）：搜索框加负责人、来源、优先级三个原生下拉；负责人只给经理与管理员，选项是「全部负责人」加接口的 `owners`（已停用的注明），「未分配」只给管理员；名单取到之前下拉停用、只写「负责人」；网址里的 `owner` 不在名单里（经理的 `none` 也算）时补一项「其他负责人」并选中。有值的下拉用主色边框、文字与一成底色；手机上搜索框独占一行、下拉平分下一行，都至少 44px 高，桌面每个下拉 168px、放不下时换行。
- [x] `frontend/src/pages/Pipeline/index.tsx`：条件从网址读，`q` 取前 100 字，不认识的来源与优先级、超过 36 字的 `owner` 与销售网址里的 `owner` 当没选、留在网址里不动；改条件时按当前有效的条件用替换的方式重写网址并带记号，「清除筛选」不带记号；`location.key` 变了、除非是带记号的替换，就换一个 `key` 让搜索框重新挂载。
- [x] 同一文件：登录人的资料取到之前只显示标题与占位条；取数只有一个 effect，由条件、`limit` 与刷新计数决定；条件一变在同一次渲染里把 `limit` 置回 100，只发一次请求；用请求序号只认最后一次的结果；改完商机、拖动失败、原因弹窗取消时失败过，一律把刷新计数加一。第一次载入与失败后重试或改条件显示占位条，已有画面时变淡且看板不能点、不能拖，失败时显示「没有载入成功，请再试一次」与「重试」（`role="alert"`），筛选行一直可用。
- [x] 同一文件：「找到 N 单」（`role="status"`，N 是五栏 `count` 之和）与「没有符合条件的商机」按画面上这批数据取的时候用的条件判断，跟着看板一起变淡。
- [x] 同一文件：从松手（已流失是从点确认）记下取数的开始次数与是否正在进行，保存返回后只要期间有取数正在进行或开始过就再取一次，失败照旧再取一次；拖动后两栏单数按原来的数减一、加一。
- [x] `frontend/src/pages/Pipeline/LostReasonDialog.tsx`：新增 `onSaveStart`、`onSaveEnd`，请求发出与返回（不管成败）时告诉漏斗页；失败时弹窗照旧开着、内容留着，其余行为不变。
- [x] `frontend/src/pages/Pipeline/PipelineColumn.tsx`：张数少于 `count` 时栏底固定在栏的最下面，写「共 N 单，已显示 M 单」与「再显示 100 单」，到 500 改为提示用搜索或筛选；栏内滚动区最高高度改为 `100vh - 380px`。
- [x] `frontend/src/pages/Pipeline/PipelineCard.tsx`：三个链接的 `returnTo` 改为 `/pipeline` 加上当前的查询部分，卡片内容不变。
- [x] `frontend/src/components/common/SearchInput.tsx`：消失时取消还没触发的搜索，触发时用最新的处理函数，加可选的 `maxLength`（漏斗用 100）；客户页不传新参数，表现不变。
- [x] `frontend/src/services/pipeline.ts`：`getPipeline` 收可选的 `search`、`owner`、`source`、`priority`、`limit`，没选的不发；类型加 `owners`。
- [x] `frontend/src/locales/{zh,en}/common.json`：文案照 README 文案表放在 `pipelineFilter` 里，英文「找到几单」分 `_one`、`_other`；只用项目现有的 Tailwind 类名。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-156 漏斗接口加搜索、筛选与每栏张数，并返回负责人名单

设计：docs/pipeline-filter.md 第四节；设计闸门不适用（不改表、不碰钱、不改状态规则，也不多收集或多展示个人数据），设计见 kelvinpang90/acuven_crm_demo#424。

**做了什么**

- [x] `backend/app/routers/pipeline.py`：`GET /api/pipeline` 收五个可选参数，由框架校验、不合规则回 422：`search` 最多 100 字，去首尾空白后为空就当没传；`owner` 1 到 36 字，`none` 是没有负责人；`source` 是 `DealSource` 六种之一或 `none`（没有来源）；`priority` 是 `high`、`mid`、`low`；`limit` 100 到 500，默认 100。除 `search` 外传空字符串都不合规则。
- [x] 条件加在原来按角色限定的范围之后，几个条件同时给要全部符合；`owner` 传范围之外的人与不存在的 id 一样，都是空的。`search` 在商机标题、客户姓名与客户公司里不分大小写地找包含的，用 SQLAlchemy 的 `icontains(..., autoescape=True)`，`%`、`_` 与 `/` 按字面找；不找电话、邮箱或其他内容。
- [x] 每栏的 `count` 与 `total_value` 用同样的条件算、不受 `limit` 影响；卡片按金额从高到低、相同按 `id` 排，每栏最多 `limit` 张。已归档或已删除客户的单、已删除的单照旧不出现；卡片字段与 `project_id` 不变。
- [x] 多返回 `owners`：同一范围内（不加任何条件）的单的负责人，内连 `users`，所以没有负责人的单与查不到用户记录的人不在里面；每人一条 `{id, name, is_active}`，含已停用的人，按姓名再按 `id` 排序。
- [x] 新测试 `backend/tests/test_pipeline_filters.py`：不传参数时五栏、单数、金额、排序与卡片字段同前；三种角色的范围；搜索标题、姓名、公司与不分大小写，`%`、`_`、`/` 按字面找，电话与邮箱搜不到，空白搜索等于没传，搜索不扩大范围；负责人、`none`、来源、优先级各自与一起用，单数与金额跟着条件；销售与经理传范围外的 `owner` 与不存在的 id 回一样的空结果；`limit` 99、501、非数字，101 字的搜索，不认识的来源与优先级，超过 36 字的 `owner` 与除搜索外的空字符串都是 422，边界值能用；一栏 120 单时单数与金额是整栏、默认 100 张、`limit` 能多取、金额相同按 id 先后固定，加条件后单数不被 `limit` 截断；`owners` 按角色的范围、含已停用的人、不含没有负责人与查不到用户的、同名按 id、只在被隐藏的单里出现的人不在、不受任何条件影响。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-155 漏斗卡片与客户详情加报价单入口

设计：docs/quotation.md 第六节，视觉稿 docs/design/quotation/README.md 与画板 pipeline-desktop、contact-desktop、contact-phone；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] `frontend/src/pages/Pipeline/PipelineCard.tsx`：每张卡片底部加一行链接，在拖动区外面、已流失的原因一行下面；左边「报价单」链到 `/quotations?deal=<商机 id>`，`state` 带 `returnTo: '/pipeline'`；右边是原来的项目链接，去处与显示条件不变；没有项目链接时「报价单」占满整行。两个链接各占一半、互不重叠，手机上至少 44px 高（桌面 36px）。
- [x] `frontend/src/pages/Contacts/ContactDetailPanel.tsx`：每一单商机底部同样一行，左边「报价单」（`returnTo` 是 `/contacts?contact=<客户 id>`），右边是原来的项目链接。
- [x] `frontend/src/pages/Pipeline/DealEditModal.tsx`：金额栏与打开时的内容相同就不发送 `amount`；改过才发送，清空照旧当作 0；其他栏目不变。
- [x] `frontend/src/locales/{zh,en}/common.json` 新增 `dealQuotations`（报价单 / Quotations），文案照 README 文案表；只用项目现有的 Tailwind 类名。

**偏离了什么**

- 无

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-154 报价填写页、定稿确认与复制

设计：docs/quotation.md 第六节、4.1 与第十一节，视觉稿 docs/design/quotation/README.md 与画板 edit-*、issue-*；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] `frontend/src/pages/Quotations/QuotationDetail.tsx`：`/quotations/new?deal=` 由现有的 `/quotations/:id` 路由接住，调 `GET /quotations/prefill` 用预填内容打开表单（没有 deal 参数或 404/422 提示「找不到这一单，或你没有权限查看」回漏斗页，其他失败提示「暂时打不开，请再试一次」）；草稿的编号打开同一个表单，定稿的仍是只读页。第一次保存后以替换方式把网址换成 `/quotations/<id>`，`returnTo` 照样带着，表单不重载、不重新取数。只读页加「复制成新的一份」（桌面在标题右边，手机在底部固定栏），成功后打开新的草稿，失败提示「没有复制成功，请再试一次」；复制与下载进行中两个按钮都停用。
- [x] 新文件 `frontend/src/pages/Quotations/QuotationForm.tsx`：照画板 edit-desktop、edit-phone 排客户、各行、合计（折扣与税率是输入框）、有效天数与条款；文字框按 3.1 与 4.1 用 `maxLength` 限制（姓名 100、公司 200、地址 300、说明 300、单位 20、条款 1000）。保存前按 4.1 检查，有错写在那一栏下面（`role="alert"`），不发请求；保存成功后表单改用接口返回的内容。看草稿 PDF 与定稿在没保存过或有改动时先保存，成功才继续。任何请求进行中，整张表单与所有按钮都停用并防重复点击。
- [x] 保存失败提示「没有保存成功，请再试一次」，409 提示「这份报价已经被改过或定稿了……」与「重新载入」，都用 `role="alert"`，桌面在按钮上方，手机在底部固定栏的总计上方；填好的内容留着，只有点「重新载入」才用接口的内容替换（重新载入时已定稿就变成只读页）。
- [x] 有没保存的改动时按「返回」用 `window.confirm` 确认，关闭或刷新由 `beforeunload` 让浏览器提示；「删除草稿」只在保存过后出现，先确认，成功回到这一单的列表（替换当前记录），失败提示「没有删除成功，请再试一次」。
- [x] 新文件 `frontend/src/pages/Quotations/IssueDialog.tsx`：照 issue-desktop、issue-phone-en，写明编号会固定、内容不能再改，显示总计；勾选框「同时把商机金额改成 RM …」默认勾上，下面写未含税与现在的商机金额；商机已成交或已流失时不显示勾选框，请求里 `update_deal_amount` 为假。成功后页面变成只读，提示「已定稿，编号 …」；`deal_amount_updated` 为假时提示「已定稿。商机已经结束，金额没有改」。409 关掉确认框并显示 409 提示；`COMPANY_PROFILE_MISSING` 时框里改成没有公司资料的说明，管理员有「去填公司资料」（到 `/settings/company`），其他人只有「知道了」；其他失败在框里按钮上方提示「没有定稿成功，请再试一次」，可以再试。
- [x] 新文件 `frontend/src/pages/Quotations/LineItems.tsx`：桌面是表格，手机每行一张卡片；只剩一行时删行按钮停用，满 50 行时「加一行」变灰并写「最多 50 行」；每行删除按钮有读屏文字，算不出来的金额显示「—」。
- [x] 新文件 `frontend/src/pages/Quotations/calc.ts`：金额用 `BigInt` 按分计算，四步与逢五进一同 4.1（每行、小计、税额、总计）；有一项算不出来时对应的小计、SST、总计显示「—」。检查项：客户姓名与说明必填，数量大于 0 且不超过 999,999.99，单价 0 到 9,999,999.99，最多两位小数，税率 0 到 100，有效天数 1 到 365，小计不超过 9,999,999,999.99，折扣不大于小计；`-0` 算 0；折扣与税率空着当作 0。
- [x] `frontend/src/pages/Quotations/index.tsx`：右上角（手机在标题下整行）显示「＋ 新建报价」，链到 `/quotations/new?deal=` 并带 `returnTo`；草稿可以点开；列表为空时补上第二行「点「新建报价」，客户资料会自动带出。」。
- [x] `frontend/src/services/quotations.ts` 新增 `prefill`、`create`、`update`、`remove`、`issue`、`copy`、`quotationApiCode` 与 `saveBlob`；`frontend/src/types/index.ts` 新增 `QuotationPrefill`、`QuotationFieldsInput`、`IssuedQuotation`；`frontend/src/locales/{zh,en}/quotations.json` 照 README 文案表与画板补齐文案，不显示后端的英文信息。

**偏离了什么**

- 文字框的 `maxLength` 按 UTF-16 计数，基本多文种平面以外的字符（如表情符号）算两个字，比后端按字符计数的上限略严。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-153 报价列表与已定稿的只读页，可以下载 PDF

设计：docs/quotation.md 第六节与第十一节第 15、17 条，视觉稿 docs/design/quotation/README.md 与画板 list-desktop、list-phone、list-empty、issued-desktop、issued-phone；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] `frontend/src/App.tsx` 登记 `/quotations`（列表）与 `/quotations/:id`（单份），两个页面都按需加载。
- [x] 新文件 `frontend/src/pages/Quotations/index.tsx`：读 `deal` 参数调 `GET /quotations?deal_id=`；没有参数或 404 时提示条「找不到这一单，或你没有权限查看」并以替换方式回到漏斗页，其他失败提示「暂时打不开，请再试一次」并回到 `returnTo`（没有就是漏斗页）。标题是「报价单」，下面是商机标题与客户。桌面是表格（编号、日期、有效期至、状态、总计靠右），手机每份一张卡片（编号与状态、有效期至或「未定稿」、总计）。状态按接口的 `status` 与 `expired` 显示草稿、已定稿、已过期。定稿的编号（手机上整张卡片）链到只读页并带上 `returnTo`；草稿不能点开，不显示新建报价；列表为空时只显示「这一单还没有报价」。换 `deal` 时先清掉旧列表，晚到的旧应答丢掉。
- [x] 新文件 `frontend/src/pages/Quotations/QuotationDetail.tsx`：调 `GET /quotations/{id}`，换编号时先清掉旧内容，晚到的旧应答丢掉。编号不是数字、404 或 422 时提示「找不到这份报价，或你没有权限查看」，其他失败提示「暂时打不开，请再试一次」，都以替换方式回到 `returnTo`，没有就回漏斗页。照画板显示编号与状态（已过期也标）、商机与客户、日期与有效期至、客户三项、各行（桌面表格，手机每行一块）、小计、折扣、SST、总计与条款；折扣为 0 不显示折扣一行，税率为 0 不显示 SST 一行，税率去掉末尾多余的 0；草稿在编号位置显示「草稿」，日期与有效期显示「—」，没有任何按钮。不显示「复制成新的一份」。
- [x] 下载 PDF（只有定稿）：经 `services/api.ts` 的客户端以 `responseType: 'blob'` 取回，请求带登录令牌，成功后存成「编号.pdf」；下载中按钮停用并防重复点击；失败只用提示条「暂时生成不了 PDF，请再试一次」，不存文件。桌面按钮在标题右边，手机固定在底部导航上方。
- [x] 返回：单份回到 `/quotations?deal=<商机 id>` 并带着 `returnTo`；列表回到 `returnTo`，没有就是 `/pipeline`。`returnTo` 只认以一个斜杠开头、第二个字符不是斜杠或反斜杠的路径。
- [x] `frontend/src/utils/currency.ts` 新增 `formatAmount`（两位小数加千分位，从字符串直接排版，不经浮点数）、`formatMYRFull`、`isZeroAmount`、`formatRate`；`formatMYR` 没有改。
- [x] 新文件 `frontend/src/services/quotations.ts`（`list`、`get`、`downloadPdf`、`quotationApiStatus`），`frontend/src/types/index.ts` 新增报价的类型。
- [x] 新的 `quotations` 命名空间：`frontend/src/locales/{zh,en}/quotations.json`，在 `i18n.ts` 登记；文案照 README 文案表，表里没有的栏目名与「未定稿」照画板。只用项目现有的 Tailwind 类名，没有引入 `quotation.css`。

**偏离了什么**

- 无

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-152 设置里的公司资料，手机上设置导航移到上方

设计：docs/quotation.md 第六节、3.2 与 4.1，视觉稿 docs/design/quotation/README.md 与画板 settings-desktop、settings-phone；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] `frontend/src/pages/Settings/index.tsx`：导航最后加「公司资料」，路由 `/settings/company`，沿用设置页现有的 `canManageSettings` 限制。md 以下导航在内容上方横向滑动（`overflow-x-auto`，左右贴到页边），每一项至少 44px 高、不换行，打开或换页时把当前那一项滑到中间；内容占满宽度。md 及以上的类名与原来相同，桌面不变；其他设置页的内容没有改。
- [x] 新文件 `frontend/src/pages/Settings/Company/index.tsx`：打开时 `GET /company-profile` 读现有内容填进表单；读取失败时在页面里显示「暂时读不到公司资料，请刷新再试」（`role="alert"`），不显示表单。七栏照画板：公司名称（必填）与 SST 登记号、地址占一行、电话与邮箱、默认 SST 税率 %（靠右）、默认条款（多行，保留换行）；桌面两栏，手机一栏，保存按钮在手机上占满宽度。文字框按 3.2 用 `maxLength` 限制长度（100、50、300、50、100、1000）。
- [x] 保存前检查：公司名称去首尾空白后不能为空（「必填」）；税率要是最多两位小数的数字（「请填数字，最多两位小数」）且在 0 到 100 之间（「要在 0 到 100 之间」），`-0` 算 0；错误写在那一栏下面（`role="alert"`），有错不发请求。税率空着时不传，由后端当作 0（第十一节第 11 条）。保存中整张表单与按钮停用，并防重复提交；成功提示条「已保存」并用应答回填表单，失败提示条「没有保存成功，请再试一次」，填好的内容留着，不显示后端的英文信息。
- [x] 新文件 `frontend/src/services/companyProfile.ts`（`get`、`replace`），`frontend/src/types/index.ts` 新增 `CompanyProfile` 与 `CompanyProfileInput`。
- [x] `frontend/src/locales/{zh,en}/settings.json` 新增 `companyProfile` 与 `company` 段，文案照 README 文案表；只用项目现有的 Tailwind 类名与 `card`、`input`、`btn-primary`，没有引入 `quotation.css`。

**偏离了什么**

- 文字框的 `maxLength` 按 UTF-16 计数，基本多文种平面以外的字符（如表情符号）算两个字，比后端按字符计数的上限略严。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱里没有运行前端）。

---

## CRM-TASK-151 报价单的全部接口与 PDF 下载

设计：docs/quotation.md 第 4.3、4.4 节与第十一节；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 新文件 `backend/app/routers/quotations.py`，九个接口全部要登录（`get_current_user`），规则都在 `quotation_service`：`GET ?deal_id=` 列表、`GET /prefill?deal_id=` 预填（写在 `/{id}` 前面）、`POST` 建草稿（201）、`GET /{id}`、`PUT /{id}` 整份替换（200）、`DELETE /{id}`（200，没有 data）、`POST /{id}/issue` 定稿（200，带 `deal_amount_updated`）、`POST /{id}/copy` 复制（201）、`GET /{id}/pdf`。
- [x] `QuotationError` 统一换成失败外壳：`NOT_FOUND` 404（所有接口同一个消息「Quotation not found」）、`QUOTATION_CHANGED` 409、`COMPANY_PROFILE_MISSING` 400；请求体不符由框架回 422。写入成功的路由自己 `await db.commit()`，失败时不提交。
- [x] PDF 用 `asyncio.to_thread` 调 `build_quotation_pdf`；应答 `application/pdf`，`Content-Disposition: attachment; filename="CQ-00012.pdf"`，草稿为 `quotation-draft.pdf`，带 `Cache-Control: no-store`。
- [x] `backend/app/main.py` 以前缀 `/api/quotations` 登记新路由。
- [x] 新测试 `backend/tests/test_quotations_api.py`，用会提交的客户端：例 1 至 14 逐条走接口（例 4 先放一份编号 11 的报价，得到 `CQ-00012`；例 14 用 `DELETE /api/contacts/{id}` 删客户）；每次被拒（404、409、400、422）前后比对报价、商机与设置三张表，什么都没存；看不到这一单的业务员、不存在的报价与商机、已删除的商机，对九个接口都是同一个 404 应答体，经理能看；没带令牌 403、令牌无效 401；`/prefill` 回预填，不带 `deal_id` 的 422 指向查询参数；应答里没有浮点数，金额、数量、税率与 deal 的金额都是两位小数的字符串；PDF 的应答头、`%PDF-` 开头、草稿与定稿的文件名，以及生成不在事件循环的线程上。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-150 由一份报价生成中英双语的 PDF

设计：docs/quotation.md 第五节与第十一节，样张 docs/design/quotation/reference/pdf.png 与 pdf-draft.png；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 新文件 `backend/app/services/quotation_pdf.py`：`build_quotation_pdf(content)` 收一份报价的内容，返回 A4 直式 PDF 的字节，不碰数据库、不写文件。字体用 `settings.pdf_font_path`（集合里的第 0 个），只注册一种粗细；表头用 `FontFace(emphasis=TextEmphasis(0))` 关掉粗体，全文不用粗体。固定中英双语标签，依次是公司资料（名称、地址、Tel 与邮箱、SST No.）、右侧的「报价单 QUOTATION」与编号、日期、有效期，「致 To」与客户三项，各行表格，小计、折扣、SST、总计，「条款 Terms」；空着的公司与客户栏目整行不印，条款为空不印条款标题。折扣为 0 不印折扣行，税率为 0 不印 SST 行；税率去掉末尾多余的 0（8.00 印成 8%，6.50 印成 6.5%）；金额、单价与数量加千分位，折扣印成负数，总计前加 RM。
- [x] 各行用 `fpdf2` 的表格，跨页时每页重复表头；合计几行先用 `will_page_break` 量好，放不下就整段换到下一页。页脚是编号（草稿为「草稿 DRAFT」）与「页码 / 总页数」，下一行固定印「演示系统生成 Generated by a demo system」。总页数先排一遍得出，再排第二遍；关掉 `fpdf2` 的总页数占位符，表格与文字都不按标记解析，员工填的 `{nb}`、`**…**` 原样印。
- [x] 模块载入时把 `fpdf` 与 `fontTools.subset` 的日志级别调到 ERROR：字体里没有的字印成空框不报错，缺的字不进日志。
- [x] `backend/app/services/quotation_service.py` 新增 `get_pdf_content`：先照其他函数用 `visible_deal` 查（看不到为 `NOT_FOUND`），定稿的只用自己抄下的编号、`issue_date`、`valid_until` 与 `seller`；草稿没有编号，日期是 `_utcnow` 换成的马来西亚当天，有效期为它加有效天数，公司资料用 `get_seller` 取现在的，没填就是空字符串。金额与税率为两位小数的字符串。
- [x] 新测试 `backend/tests/test_quotation_pdf.py`，用 pypdf 读回文字：定稿的编号、日期、页脚与各项标签和金额；草稿的「草稿 DRAFT」、马来西亚当天与有效期、没有 `CQ-` 编号；没填公司资料的草稿；定稿后改公司资料，定稿印旧的、草稿印新的；只嵌入一种字体；折扣与税为 0 时没有那两行；税率去零与千分位；空栏目不留行；没有条款不印标题；50 行、每行 300 字跨页时每页有表头与页码、合计在同一页；员工文字里的标记与 `{nb}` 原样印；含表情符号与泰米尔文的客户名与公司能生成、日志里没有它们。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-149 报价定稿、更新商机金额与复制的规则

设计：docs/quotation.md 第 4.4 节与第十一节；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 请求模型 `backend/app/schemas/quotation.py` 新增 `QuotationIssue`：必填 `version`，`update_deal_amount` 不传当作假，多余的键忽略。
- [x] `backend/app/services/quotation_service.py` 新增 `issue_quotation`：先用 `visible_deal` 查（看不到为 `NOT_FOUND`），再用 `get_seller` 查公司名称（没有为 `COMPANY_PROFILE_MISSING`），然后只读这份的 `version` 与 `validity_days`（行不在或版本不同为 `QUOTATION_CHANGED`），最后一条 `id`、`status = draft`、`version` 相同的条件更新写入状态、`issued_at`、`issued_by`、`issue_date`（UTC 加 8 小时的当天）、`valid_until`（加有效天数）、只有五项的 `seller`、`version` 加 1 与 `updated_at`，没命中抛 `QUOTATION_CHANGED`；金额与各行不改；用 `populate_existing` 重新查一次再返回，另加 `deal_amount_updated`。选了更新商机金额时，再用一条商机没删除、状态不是 `won` 或 `lost` 的条件更新把金额改成小计减折扣并更新 `updated_at`，结果为真或假，没有选为空；两条语句在调用方的同一个会话与事务里，只 flush。
- [x] 新增 `copy_quotation`：草稿与定稿都能复制，同一单新建一份草稿，抄客户三项、各行、折扣、税率、条款、有效天数与合计，不抄编号、日期与公司资料，`version` 为 1，`created_by` 为本人，原来那份不动。
- [x] 新增 `malaysia_date`（naive UTC 时间换成马来西亚当天）与 `_utcnow`（定稿与复制取当前时间，测试替换它来跨过马来西亚午夜）；`QuotationError` 多一个 `COMPANY_PROFILE_MISSING`。定稿与复制都不写跟进记录。
- [x] 新测试 `backend/tests/test_quotation_issue_service.py`：直接调业务函数，例 4 至 9 与例 11；只改定稿的几列、金额与各行不变；`seller` 只有五项；UTC 15:59:59 与 16:00 的定稿日期与有效期；有效天数；没选更新时商机不变、已成交与已流失、检查后商机被删除时金额不改而报价照样定稿；回滚后两边都没写；定稿后再改、删、定稿都被拒；别人先改过时用旧 version 定稿被拒而且商机金额没动；检查后被删或被改为 `QUOTATION_CHANGED`；没有公司资料或名称为空被拒、什么都没写；先 `NOT_FOUND` 再 `COMPANY_PROFILE_MISSING` 的顺序；看不到、已删除的商机或客户、不存在的编号对定稿与复制都是 `NOT_FOUND`；定稿后改公司资料与客户资料，报价里抄下的不变；复制草稿与定稿、复制后改价再定稿得到新编号、两份互不影响；不写跟进记录。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-148 报价草稿的计算、预填、新建、修改与删除规则

设计：docs/quotation.md 第 4.1、4.2、4.4 节与第十一节；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 新文件 `backend/app/services/quotation_calc.py`：唯一的计算函数 `calculate(lines, discount, tax_rate)`，只用 `Decimal`，按 4.1 的四步、每步用 `round_money` 四舍五入（逢五进一），返回各行金额、小计、折扣、税额与总计。
- [x] 新请求模型 `backend/app/schemas/quotation.py`：`QuotationItemIn`、共用的 `QuotationFields`，以及带 `deal_id` 的 `QuotationCreate` 与带 `version` 的 `QuotationUpdate`。各项范围照 4.1 的表与 3.1 的长度；文字先去首尾空白再查长度，客户地址与项目说明用 `one_line` 换成一行，条款保留换行；数字收字符串也收数字，先查是有限数、按数值最多两位小数、在范围内（范围在取整之前查），再统一成两位小数、负零为 0.00；行数 1 至 50；整份检查用 `calculate` 算出的小计查上限与折扣不超过小计；没传的照第十一节第 6 项取默认，传 null 是 422；多余的键（含传来的合计与行金额）忽略。
- [x] `project_service._visible_deal` 移到 `access_service`，改名 `visible_deal`，内容不变；`project_service` 的三处调用改用它，删掉不再用到的 `Contact`、`Deal` 与 `may_access_deal` 引入。
- [x] 新服务 `backend/app/services/quotation_service.py`：`get_prefill`、`list_quotations`、`get_quotation`、`create_quotation`、`update_quotation`、`delete_quotation` 与 `QuotationError`（`NOT_FOUND`、`QUOTATION_CHANGED`）。每个函数先用 `visible_deal` 判断（按编号的先只查这份报价的 `deal_id`），看不到、不存在、商机或客户已删除都是 `NOT_FOUND`，管理员也一样。预填与列表、单份的返回字段照第十一节第 1、2、4 项，`deal` 是 `{id, title, status, contact_name, amount}`；本人不过 `may_access_contact` 时地址为空字符串，地址与第一行说明换成一行后取前 300 字。金额、数量与税率以 `money_str` 存进 JSON、返回为两位小数的字符串；`expired` 为已定稿且 `valid_until` 早于马来西亚当天（固定 UTC+8）；定稿的编号 `CQ-` 加至少五位。修改是一条 `id`、`status = draft`、`version` 相同的条件更新（`version` 加 1），删除是一条 `id`、`status = draft` 的条件删除，没命中抛 `QUOTATION_CHANGED`；所有检查与计算在写入之前，修改后用 `populate_existing` 重新查一次再返回。只 flush，不提交；不写跟进记录，不改商机，不写日志。
- [x] 新测试 `backend/tests/test_quotation_calc.py`：例 2、例 3 的数字逐一对上，逢五进一、税按取整后的小计减折扣算、负零与类型；请求模型的默认值、字符串与 JSON 数字、负零、去空白与换成一行、条款保留换行、各项长度与范围的边界与坏值、行数、例 12 的折扣超过小计、小计上限、传来的合计被忽略、`deal_id` 与 `version`。
- [x] 新测试 `backend/tests/test_quotation_service.py`：直接调业务函数，例 1、2、3、5、7、10、12、13 的草稿部分；返回字段集合；存进去的列与算出的一致；直接读表确认 JSON 列里的数字是字符串；列表倒序与只列这一单；`expired` 当天与前一天；修改后版本加 1、重新查得到新 `updated_at`；旧版本与定稿的行（测试里直接造）改不了也删不掉、内容不变；检查后行被删掉时为 `QUOTATION_CHANGED`；本人、经理与管理员三种角色能做全部操作，别人与已删除的商机或客户、不存在的编号对六个函数都是 `NOT_FOUND`、什么都没写；不改商机、不写跟进记录、应用日志里没有客户资料；`visible_deal` 在 `access_service`。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-147 公司资料的读写规则与接口

设计：docs/quotation.md 第 3.2、4.1、4.2、4.3 节与第十一节；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 新路由 `backend/app/routers/company_profile.py`，在 `main.py` 挂到 `/api/company-profile`：`GET` 要登录（`get_current_user`），`PUT` 用 `require_role("admin")`，其他角色是现有的 403 `Permission denied`；没登录沿用现有检查。`PUT` 整份替换，由路由 `await db.commit()`，再读一次返回存好的内容；两个都用 `ok()` 统一成功外壳。
- [x] 新请求模型 `backend/app/schemas/company_profile.py` 的 `CompanyProfileUpdate`：文字先去首尾空白再查长度（100、300、50、100、50、1000）；`name` 必填，只有空白算空；`address` 用 `one_line` 把换行与连续空白换成一个空格；`default_terms` 只去首尾空白、保留换行；`default_tax_rate` 收字符串或数字，0 至 100，按数值算最多两位小数（`10.500` 算两位、`1e1` 收下），不是有限数也拒绝，通过后统一成两位小数；只有 `name` 必填，其余没传是空字符串与 0，传 null 是 422；多余的键忽略。
- [x] 新文件 `backend/app/utils/money.py`：`round_money` 按四舍五入（逢五进一）统一成两位小数、负零换成 0.00；`money_str` 转成两位小数的字符串（`format(..., "f")`，不用科学记数法）。
- [x] 新文件 `backend/app/utils/text.py`：`one_line(text, limit=None)`，由 `project_service._one_line` 移来，不传上限时只换成一行、去首尾空白；`project_service` 改用它，两处调用都传原来的上限，行为不变，删掉了它自己的正则与 `re` 引入。
- [x] 新服务 `backend/app/services/company_profile_service.py`：`get_company_profile` 读整份（没有那一行时文字为空字符串、税率 `0.00`），`get_seller` 读定稿要抄的 `name`、`address`、`phone`、`email`、`sst_no`；`replace_company_profile` 整份写入 `settings` 的 `company_profile` 键，税率用 `money_str` 存成字符串，只 flush，不提交。
- [x] 新测试 `backend/tests/test_company_profile_api.py`，用照 `test_deal_lost_api.py` 写的 `committing_client`：没填过、写入后读回、再写整份替换、只传名称、多余的键、管理员与经理与销售三种角色、没带令牌与令牌无效、各种坏税率（含 18.505、负数、超过 100、空值、NaN）、名称缺失或只有空白、null、各栏超长与去空白后刚好、地址换成一行后再算长度、条款保留换行；`1e1` 与 `-0.00`（字符串与 JSON 数字原样）存成 `10.00` 与 `0.00`；JSON 列里税率是字符串；服务的两个读函数；不动其他键；`round_money`、`money_str` 与 `one_line` 各自的边界。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-146 新建报价单表，清库时一并清掉报价与公司资料

设计：docs/quotation.md 第三节；设计闸门 kelvinpang90/acuven_crm_demo#400。

**做了什么**

- [x] 新迁移 `backend/alembic/versions/028_add_quotations.py`（revision 028，down_revision 027）：upgrade 只建 `quotations` 表与 `deal_id` 上的普通索引 `idx_quotation_deal_id`；各列名字、类型照设计 3.1，`id` 是整数自增主键，只有 `seller`、`issue_date`、`valid_until`、`issued_by`、`issued_at` 可空；没有外键、没有数据库默认值，不动其他表与现有的行。
- [x] downgrade 先删索引再删表；迁移说明写明降级会丢掉全部报价，之后再升级也不还原。
- [x] 新模型 `backend/app/models/quotation.py` 与迁移一致，`status` 是普通 `String(10)`；只在 Python 一侧给了默认值（`status` 为 `draft`、`version` 为 1、`validity_days` 为 30、客户公司与地址和条款为空字符串、两个时间为当前 UTC）；在 `models/__init__.py` 登记。没有业务代码读写这张表。
- [x] `seed.py` 的 `wipe` 在删商机之前清掉 `quotations` 的全部行，再用 ORM 的 `delete(Setting).where(Setting.key == "company_profile")` 只删公司资料那一行，其他键不动。
- [x] 新测试 `backend/tests/test_migration_028_quotations.py`，写法照 `test_migration_027_project_deal.py`：迁移号与 down_revision；内存 SQLite 上 upgrade 再 downgrade，表、列、可空、主键、无外键与索引出现又消失，新行自动编号；MySQL 方言离线生成的语句只有建表（`id INTEGER NOT NULL AUTO_INCREMENT`，各列类型与可空，无外键、枚举与默认值）与建索引，降级只有删索引与删表；模型与迁移一致；模型存取一份草稿。`test_seed_wipe.py` 加一条：报价清掉、公司资料清掉、另一个键还在。每条测试写明守住的验收标准。

**偏离了什么**

- 无

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-144 漏斗卡片与客户详情加建项目和查看项目

设计：docs/won-deal-to-project.md 第五节与 docs/design/won-to-project/README.md；设计闸门 kelvinpang90/acuven_crm_demo#388。

**做了什么**

- [x] `services/pipeline.ts` 的 `PipelineStageDeal` 与 `types/index.ts` 的 `Deal` 多一个 `project_id: string | null`。
- [x] `PipelineCard.tsx`：拖动区外面、卡片最下面加一行链接：有 `project_id` 的在哪一栏都显示「查看项目」，到 `/projects?project=<项目 id>`；没有的只在「已成交」显示「建项目」，到 `/projects?from_deal=<商机 id>`；都带 `state.returnTo = '/pipeline'`；其他商机不渲染这一行。「已流失」的原因一行仍在拖动区里，在它上面。拖到「已成交」后漏斗现有的乐观更新把卡片状态改成 `won`，链接随即出现，不弹表单。`PipelineColumn.tsx` 不需要改。
- [x] `ContactDetailPanel.tsx`：商机列表每一条同样的规则，`returnTo` 为 `/contacts?contact=<客户 id>`；原来的一行内容与删除按钮包进一层，链接放在下面。
- [x] 链接整行可点，上面一条分隔线，手机上 `min-h-[44px]`、`md` 以上 36px；只用现有 Tailwind 类名。
- [x] 客户详情载入商机时记下请求的客户 id，回来时已换了客户就丢掉结果、不改载入状态；换客户时先清空列表。
- [x] 文案中英两份照 README 文案表，放 `common` 命名空间的 `dealProject.create` 与 `dealProject.view`。

**偏离了什么**

- 无

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱，未启动前端与后端）。

---

## CRM-TASK-143 项目页能用商机预填新建表单，详情显示来源

设计：docs/won-deal-to-project.md 第五节与 docs/design/won-to-project/README.md；设计闸门 kelvinpang90/acuven_crm_demo#388。

**做了什么**

- [x] `services/projects.ts` 新增 `getDealPrefill`、`createProjectFromDeal` 与 `projectApiError`（只取状态码、错误代码与 `fields`，不用后端的英文信息）；`getProject` 返回 `Project`、id 做 URL 编码。`types/index.ts` 新增 `ProjectDealSource`、`ProjectDealPrefill`，`Project` 多一个可选的 `deal`。
- [x] `Projects/index.tsx` 认 `?from_deal=`：预填内容与项目列表（`Promise.all` 等当前那一次列表载入，列表失败也照样往下走）都回来后才打开表单；有 `project_id` 时用单个项目的接口打开它并提示已有项目；取预填失败按 `DEAL_NOT_WON`、404、其他三种提示。认 `?project=`：用 `GET /projects/{id}` 打开，404 与其他失败提示不同。两种都是打开或提示之后最后才 `navigate('/projects', { replace: true })`，离开或参数变了由 effect 清理丢掉旧结果，没有只处理一次的标记，提示条用固定 id `projects-url`。
- [x] 从商机打开的表单记下 `location.state.returnTo`（只认以 `/` 开头的），取消、× 与遮罩用替换的方式回到它，没有就换成 `/projects`；保存成功打开新项目的详情；409 用 `fields.project_id` 单独取已有的项目打开并提示。
- [x] `ProjectFormModal.tsx`：来自商机时最上面是来源（没有标题只写客户名）与所有同事可见的提醒，步骤默认第 5 步，选项仍是 1 至 11；保存失败的提示写在按钮上方、`role="alert"`，`DEAL_NOT_WON`、404 与其他失败各用文案表的一句，手工新建与编辑只用「没有保存成功」一句，填好的内容留着；保存中 ×、遮罩与取消都不理会且按钮置灰；四个输入框 `maxLength` 200、300、100、100；外框最高 `90vh`，中间滚动，标题与按钮固定。
- [x] `ProjectDetail.tsx`：按项目 id 单独取一次 `deal`，结果带着项目 id，换了项目就不用旧结果；有来源时标题下一行显示「来自商机：标题」、状态徽章（现有 `Badge`）与客户名，打得开客户时客户名是到 `/contacts?contact=<id>` 的链接；取不到或为空不显示这一行，取回之前不占位。
- [x] `Contacts/index.tsx` 认 `?contact=`：取那位客户打开详情，404 与其他失败提示不同，最后才换成 `/contacts`，旧结果丢掉，提示条固定 id `contacts-url`。
- [x] 文案中英两份照 README 文案表，放 `projects` 与 `contacts` 命名空间；样式只用现有 Tailwind 类名，没有引入画板的样式文件。

**偏离了什么**

- 手工新建与编辑时，客户名必填的提示在再次保存且通过检查后会清掉，以前会一直留着。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱，未启动前端与后端）。

---

## CRM-TASK-142 从商机建项目的接口，漏斗与项目详情返回关联

设计：docs/won-deal-to-project.md 第 4.1 至 4.4 节与第 4.6 节；设计闸门 kelvinpang90/acuven_crm_demo#388。

**做了什么**

- [x] `routers/projects.py` 新增 `GET` 与 `POST /api/projects/from-deal/{deal_id}`，都要登录，调 `get_deal_prefill` 与 `create_project_from_deal`；`ProjectFromDealError` 按代码换成项目的失败外壳：`NOT_FOUND` 404、`DEAL_NOT_WON` 400、`PROJECT_EXISTS` 409（`fields` 带 `project_id`）；建成回 201 与项目。两个路由写在 `/{project_id}/advance` 之前，商机 id 为 `advance` 时也走到这里。
- [x] `GET /api/projects/{id}` 多返回 `deal`，由 `get_project_deal` 按本人的权限取；列表、新建、修改与推进不变，任何项目接口都不返回 `deal_id`。
- [x] `schemas/project.py` 新增 `ProjectFromDealCreate`：四个文字字段先去首尾空白，客户名必填且不能为空，长度上限 200、300、100、100，步骤默认 5、只收 1 至 11；不符是框架默认的 422。`ProjectCreate`、`ProjectUpdate` 的四个文字字段加同样的上限，不去空白。
- [x] `routers/pipeline.py` 在五栏都查完后，用 `project_ids_by_deal` 一次取全部卡片的项目，每张卡片多一个 `project_id`；其余查询与字段不变。`schemas/deal.py` 的 `DealResponse` 加 `project_id`（可空）。
- [x] 新测试 `backend/tests/test_project_from_deal_api.py`，用会提交的 `committing_client`：设计例 2 至 9、12 走接口（例 4 含重复提交与撞唯一索引两种）；被拒时没有项目、历史与跟进记录；请求体的缺失、空白、非字符串、超长与步骤越界；销售、经理、管理员与看不到这一单的人；未登录 401；详情的 `deal` 与各接口没有 `deal_id`；漏斗卡片的 `project_id`、字段集合与对 `projects` 只查一次；商机列表与 `DealResponse` 的 `project_id`；现有新建与修改的超长 422、刚好到上限能存、不去空白；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-141 从已成交商机建项目的业务规则

设计：docs/won-deal-to-project.md 第 4.1 至 4.5 节；设计闸门 kelvinpang90/acuven_crm_demo#388。

**做了什么**

- [x] `project_service.py` 新增 `ProjectFromDealError`（`code` 为 `NOT_FOUND`、`PROJECT_EXISTS`、`DEAL_NOT_WON`，`PROJECT_EXISTS` 的 `fields` 带 `{"project_id": …}`）与内部函数 `_visible_deal`：先过 `may_access_deal`，再对所有人（含管理员）查商机与客户都没删除，否则按找不到处理。
- [x] `get_deal_prefill`（4.1）：有未删除的项目时不管状态返回它的 id；没有项目且不是已成交为 `DEAL_NOT_WON`；返回 `project_id`、`deal_title`、`contact_name`、`customer_name`、`address`、`service_type`；地址与服务类型把换行与连续空白换成一个空格、去首尾空白，再取前 300、100 字并去掉截断后末尾的空格；本人不过 `may_access_contact` 时地址为空字符串。
- [x] `create_project_from_deal`（4.2）：按找不到、`PROJECT_EXISTS`、`DEAL_NOT_WON` 的顺序在写入前判断；项目带 `deal_id`，步骤默认第 5 步，历史只写所选那一步一条、照片为空；不改商机、不写跟进记录。写入撞上唯一索引时回滚整个事务，用参数里的 `deal_id` 字符串重新查，查到抛同样的 `PROJECT_EXISTS`，查不到把原来的 `IntegrityError` 照常抛出；不用保存点，不用加锁查询。
- [x] `delete_project` 软删除时把 `deal_id` 清空；手工新建、修改、推进与示例数据未改；`_project_to_dict` 仍不带 `deal_id`。
- [x] `get_project_deal`（4.4）：本人看得到这一单时返回 `title`、`status`、`contact_id`、`contact_name`，`contact_id` 只在也打得开客户时有值；没有关联、商机或客户已删除、看不到时为 `None`；不带金额。`project_ids_by_deal` 一次查出多个商机未删除项目的 id。
- [x] `deal_service._deal_to_dict` 多返回 `project_id`，可传入列表一次查好的对照表；`list_deals` 用 `project_ids_by_deal` 一次取全部；增、改与单条商机的返回自己查一次。
- [x] 新测试 `backend/tests/test_project_from_deal_service.py`：直接调业务函数，覆盖第六节例 2、4 至 12 的规则部分；例 4 让第一次查询查不到、写入撞唯一索引，断言只有一个项目、错误带它的 id，另有重新查仍没有时抛原错误一例；管理员遇到不存在与已删除的商机；第 3、10 步没有示例照片名；商机列表对 `projects` 只查一次；每条测试写明守住的验收标准。

**偏离了什么**

- 单条商机 `get_deal` 也经过 `_deal_to_dict`，所以它的接口返回同样多了 `project_id`，验收标准只点名了列表与增改。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-140 项目表加来源商机一列与唯一索引

设计：docs/won-deal-to-project.md 第三节；设计闸门 kelvinpang90/acuven_crm_demo#388。

**做了什么**

- [x] 新迁移 `backend/alembic/versions/027_add_project_deal_id.py`（revision 027，down_revision 026）：upgrade 给 `projects` 加 `deal_id`（String(36)，可空，没有默认值），再建唯一索引 `idx_project_deal_id`；不加外键，不更新现有的行。
- [x] downgrade 先删索引再删列；迁移说明写明降级会丢掉项目与商机的关联，之后再升级也不还原，项目本身还在。
- [x] `models/project.py` 映射 `deal_id`（`String(36)`，可空）与唯一索引 `idx_project_deal_id`，类型与迁移一致；类说明原来「模块自成一体、不与 CRM 核心关联」的说法改为：不加外键，`deal_id` 记来源商机，手工建的与以前的项目为空，唯一索引保证一单最多一个项目。没有代码读写这一列，项目接口不返回它。
- [x] 新测试 `backend/tests/test_migration_027_project_deal.py`，写法照 `test_migration_024_deal_lost.py`：迁移号与 down_revision；在内存 SQLite 的最小 `projects` 表（含两行）上 upgrade 再 downgrade，断言列与唯一索引出现又消失、行与其他列的值不变（降级前有一行填了 `deal_id` 也一样）；`deal_id` 为空的可以有多行，同一个值第二行插不进去；MySQL 方言离线生成的语句只有加列与建唯一索引（降级只有删索引与删列）；模型的列、默认值、外键与索引与迁移一致；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-124 删掉 agent_reply 事件的处理，之后按认不出的类型忽略

设计：docs/chatbot-workbench.md 第七节第 3 步与第十八节第 10 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `schemas/chatbot_event.py` 的 `EventType` 去掉 `agent_reply`，`REF_EVENTS` 随之去掉它；删只给它用的 `crm_message_id` 字段、`type_fields_present` 里它的两条校验与 `service_kwargs` 里它的分支。`KNOWN_EVENT_TYPES` 不再含 `agent_reply`，验签通过后它按认不出的类型应答 `{"result": "ignored"}` 并记一条 INFO，字段不再校验。
- [x] `routers/internal_chatbot.py` 删 `agent_reply` 分支，所有已知类型都走 `process_event`。
- [x] `services/chatbot_event_service.py` 删 `store_agent_reply`，以及因此不再用的 `logging` 导入与 `logger`。
- [x] `models/message.py` 的 `author_kind` 取值、消息列表的发送人名字与 AI 读消息的作者对照都没动。
- [x] 删除 `tests/test_chatbot_reply_rules.py`（只剩 `agent_reply` 的用例）。
- [x] `tests/test_chatbot_reply_api.py` 删两条 `agent_reply` 用例与不再用的 `ANY` 导入；其他类型照旧分派、消息发送人字段的用例保留。
- [x] `tests/test_chatbot_event_conversation_ref.py` 删两条 `store_agent_reply` 用例与不再用的 `chatbot_event_service` 导入。
- [x] `tests/test_chatbot_event_triage.py` 的 `_event` 去掉 `agent_reply` 分支、`_seed` 去掉只给它用的客服消息、`test_other_event_types_do_not_queue` 去掉 `agent_reply` 参数。
- [x] `tests/test_chatbot_events_api_phase4.py`：`no_service` 不再替换 `store_agent_reply`；删 `test_agent_reply_passes_the_ref`；新增 `test_agent_reply_is_ignored_as_an_unknown_type`（守“验签通过后收到 agent_reply，字段齐全或残缺都一样：200、只有 result 为 ignored、不改数据、记一条认不出类型的 INFO”：字段齐全与残缺各一例，断言库里的客服消息与联系人不变、不调服务）；`test_unsigned_unknown_type_and_purge_are_401` 加一例 `agent_reply`（守“签名不对仍 401”）。
- [x] `tests/test_chatbot_events_owner.py` 的 `test_agent_reply_has_only_result` 改为断言 200 且应答只有 `result` 为 `ignored`（守“应答只有 result 为 ignored”）。

**偏离了什么**

- 字段齐全与残缺的 `agent_reply` 两例写成认不出类型那一节里单独的参数化用例，没有并进 `test_unknown_type_is_ignored_without_checks`，因为那条用例的 `_unchanged` 只认种子里的一条消息，放不进库里的客服消息。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-123 删除联系人表的认领两列

设计：docs/chatbot-workbench.md 第七节第 2 步、第八节与第十八节第 9 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] 新迁移 `alembic/versions/026_drop_contact_reply_claim.py`（revision 026，down_revision 025）：upgrade 删 `contacts.reply_claimed_until` 与 `contacts.reply_claimed_by`，不动其他列、索引与数据；downgrade 按迁移 019 加回两列（字符串 36 可空、DateTime 可空，没有外键与索引），迁移说明写明原来的值不还原。
- [x] 新测试 `tests/test_migration_026.py`：`test_migration_revises_025`（守 AC1：迁移号与 down_revision）；`test_upgrade_drops_claim_columns_then_downgrade_adds_them_back_empty`（守 AC1 与 AC2：内存 SQLite 的最小 contacts 表上 upgrade 后两列消失、行与其他列的值和索引还在，downgrade 后两列可空且为空、没有外键与新索引）；`test_mysql_statements_touch_only_the_claim_columns`（守 AC1 与 AC2：MySQL 方言离线生成的语句只有这两列的删与加）。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-122 联系人模型取消认领两列的映射，收件箱推送不再监听它们

设计：docs/chatbot-workbench.md 第七节第 1 步与第十八节第 9 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `models/contact.py` 删 `reply_claimed_by`、`reply_claimed_until` 两个字段及其注释，其他字段与索引不变；没加迁移，库里的两列留给 CRM-TASK-123 删。
- [x] `services/inbox_events.py` 的 `_INBOX_CONTACT_COLUMNS` 只剩接管三列与 `assigned_to`，模块说明改为只提接管与负责人列；消息写入的推送不变；`backend/app` 下不再出现 `reply_claimed`。
- [x] `tests/test_contact_model_unmapped.py` 的期望列去掉这两列、模块说明补一句 CRM-TASK-122，期望索引不变；新增 `test_contacts_work_on_the_old_table_with_claim_columns`（守 AC4：由模型建表后手工加两个可空列，新建、读取与修改联系人都成功，两列保持原值）。
- [x] `tests/test_inbox_events.py` 删 `test_contact_reply_claim_change_publishes`，模块说明随之改；新增 `test_inbox_contact_columns_are_handover_and_owner`（守 AC2：监听列正好是接管三列与 `assigned_to`）。
- [x] `tests/test_migration_019.py` 删 `test_model_matches_migration_columns` 与 `test_contact_created_without_claim_columns_has_them_empty`，以及不再用的 `Session`、`Base`、`Contact` 导入；迁移本身的两条用例保留。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-121 AI 起草回复只支持邮件，WhatsApp 起草请求回 422

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 8 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `schemas/ai.py` 的 `Channel` 只剩 `email`，`ReplyDraftRequest.channel` 仍必填，`whatsapp` 与其他值都是 422；`routers/ai.py` 没改。
- [x] `ai_assist_service.generate_reply_draft` 保留 `channel` 参数，只接受 `email`，其他值在调用模型与写 AI 请求记录之前返回 `INVALID_INPUT`；schema 固定为 `EMAIL_DRAFT_SCHEMA`，数据块的键与取值不变，快照照旧含 WhatsApp 与邮件消息。
- [x] `ai_features.py` 删 `WHATSAPP_DRAFT_SCHEMA`；`validate_reply_draft` 去掉 `channel` 参数，只按邮件规则校验（正文 1 至 1500、主题 1 至 150、提醒 0 至 200 字符）；`REPLY_DRAFT_SYSTEM` 没改。
- [x] `evals/samples/reply_draft.json` 的 8 个 WhatsApp 样例（reply-01 至 05、11、13、15）只把 `params.channel` 改为 `email`，`covers` 的渠道说明改为「邮件……（来往消息为 WhatsApp）」；消息、单据、员工要求与 `must_not_contain` 不变，仍是 16 个样例。`docs/ai-eval.md` 样例表起草回复一行改为只有邮件。
- [x] `tests/test_ai_api.py` 新增 `test_reply_draft_accepts_only_email_channel`（守 AC1：`whatsapp` 与缺 `channel` 都是 422，不调业务函数）；成功响应用例改用 `email`。
- [x] `tests/test_ai_features.py` 新增 `test_whatsapp_reply_draft_is_invalid_input_without_call_or_audit`（守 AC2）与 `test_reply_draft_accepts_the_email_upper_limits`（守 AC3）；原用 `whatsapp` 的用例改用 `email` 与 `EMAIL_DRAFT_SCHEMA`，并断言数据块 `channel` 为 `email`、快照仍是 WhatsApp 消息；WhatsApp 的 1000 字上限用例删掉，缺 `subject` 改为无效。
- [x] `tests/test_reply_draft_documents.py` 的 `_draft_input` 固定用 `email`，请求键用例改为有无员工要求两例、都断言 `EMAIL_DRAFT_SCHEMA`；只有单据没有消息的用例改用 `email`。
- [x] `tests/test_evals_samples_inbox.py` 的渠道计数改为 16 个 `email`（守 AC4），其他计数不变。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-120 删掉认领的接口与服务，联系人和会话不再返回认领与回复窗口

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 7 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `routers/contacts.py` 删 `POST` 与 `DELETE /api/contacts/{contact_id}/claim`、只给它们用的 `_claim_refused`，以及 `ClaimRequest`、`claim_service` 的导入；`_not_assigned` 还给 workbench-link 用，留着。
- [x] `services/claim_service.py` 整个删除；删前用搜索确认 `backend/app` 下只有 `routers/contacts.py` 与 `contact_service.py` 引用它。
- [x] `schemas/contact.py` 删 `ClaimRequest` 与不再用的 `StrictBool` 导入；`ContactResponse` 删 `wa_reply_window_until`、`reply_claimed_by`、`reply_claimed_by_name`、`reply_claimed_until`。
- [x] `contact_service.py` 删 `_reply_windows_for`、`CLAIMED_MESSAGE`、`_user_names`、`empty_claim`、`_claim_fields`、`claims_for`、`claims_for_contact_ids`、`claim_to_dict`、`claim_conflict_fields`，以及 `timedelta`、`claim_service` 的导入；列表与详情不再拼回复窗口和认领三个字段，`_contact_to_dict` 不再带 `wa_reply_window_until`，所以新建、编辑、归档返回的联系人也没有这个键。
- [x] `contact_service.update_contact` 换负责人时不再清认领两列；设定负责人（带通知）与同步消息 `assigned_to` 不变。
- [x] `routers/messages.py` 会话列表不再拼认领三个字段，删掉不再用的 `contact_service` 导入；其余键不变。
- [x] `tests/test_claim_service.py`、`tests/test_contact_claim_api.py`、`tests/test_chatbot_send_claim.py` 整个删除；`tests/test_chatbot_reply_api.py` 删 `test_contact_list_and_detail_reply_windows`。
- [x] `tests/test_whatsapp_write_routes_removed.py` 新增 `test_claim_and_release_routes_are_404`（守 AC1：负责人对自己的联系人认领与释放都得到 404）与 `test_contacts_and_conversations_omit_reply_window_and_claim`（守 AC2：联系人列表、详情与会话列表的每一项都没有这四个键）。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-119 删掉交还 AI 的接口与整个发送服务

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 2、6 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `routers/contacts.py` 删 `POST /api/contacts/{contact_id}/whatsapp/handback` 与 `chatbot_send_service` 的导入，认领那里提到交还的注释改掉；`contact_service.py` 删 `handover_to_dict`，联系人与会话返回接管三个字段用的 `_handover_in_effect`、`_isoformat` 不变。
- [x] `services/chatbot_send_service.py` 整个删除；删前用搜索确认 `backend/app` 下只有 `routers/contacts.py` 引用它。
- [x] `chatbot_event_service.py` 删 `write_response_handover` 和只给它用的 `or_` 导入；`update_handover` 不变。
- [x] `config.py` 的 `chatbot_send_url`、`chatbot_send_secret` 保留，注释改为只用来通知 Chatbot 负责人变了（拼 `/internal/crm/owner`）；`utils/chatbot_signature.py`、`tasks/owner_notifier.py` 不改。
- [x] `tests/test_chatbot_reply_rules.py` 删 `_handback` 与全部 `test_handback_*` 用例及只给它们用的夹具和导入，四条 agent_reply 用例不变；`tests/test_chatbot_reply_api.py` 删三条交还用例与 `chatbot_send_service` 导入、不再用的 `OTHER`。
- [x] `tests/test_owner_notifier.py` 删 `test_send_service_uses_the_shared_signature` 与 `chatbot_send_service` 导入；用同一密钥验出签名的断言保留。
- [x] `tests/test_inbox_events.py` 的 `test_bulk_contact_handover_update_publishes` 改为直接执行原来 `write_response_handover` 那条写接管三列的批量 update，原来断言返回 `STORED` 改为断言影响一行，提交前不推送、提交后推送一次不变。
- [x] `tests/test_whatsapp_write_routes_removed.py` 新增 `test_handback_route_is_404_and_keeps_takeover`：负责人对正在接管中的联系人请求交还得到 404，接管三列不变，也没有经 httpx 发出请求。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-118 发送服务删掉发送与重试的函数，只留交还 AI 用到的

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 2、5 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `services/chatbot_send_service.py` 删 `send_agent_reply`、`retry_agent_reply`、`_deliver_stored`、`SendReplyResult`，以及只给它们用的 `_last_inbound`、`_message`、`_claimed_by_other`、`_take_claim`、`_apply_sent_response`、`_explicit_failure`、`_sent`，常量 `CHATBOT_PARTY`、`REPLY_WINDOW`、`NO_PHONE`、`WINDOW_CLOSED`、`SENT`、`SEND_FAILED`、`UNCONFIRMED`、`NOT_RETRYABLE`、`IN_PROGRESS`、`RETRY_EXPIRED`、`CLAIMED`，和 `timedelta`、`update`、`Message`、`User`、`claim_service` 的导入；删前用搜索确认 backend 下只有这三个测试文件引用被删的函数。
- [x] 留下 `handback_to_ai`、`HandbackResult`、`_live_contact`、`_post_chatbot`、`_handover`，常量 `NOT_FOUND`、`NOT_CONFIGURED`、`NO_IDENTITY`、`CHATBOT_FAILED`、`HANDOFF_FAILED`、`ENDED`、`NOT_ACTIVE`；交还的代码不变，只改了模块说明和交还里提到重试的那句注释。`routers/contacts.py` 用到的常量都还在。
- [x] `tests/test_chatbot_send_service.py` 整个删除。
- [x] `tests/test_chatbot_send_claim.py` 只留 `test_reassignment_clears_the_claim_only_when_the_owner_changes` 与它用到的 `NOW`、`PHONE`、`S1`、`S2`、`_contact`、`_seed`、`_stored_claim`、`_user`、`_ADMIN`；发送与重试遇到认领的用例、其余夹具和无用导入都删了，模块说明改为只讲换负责人清认领。
- [x] `tests/test_chatbot_reply_rules.py` 删 `_retry` 与六条 `test_retry_*` 用例，以及只给它们用的 `_inbound` 和导入；agent_reply 与交还的用例不变。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-117 删掉 WhatsApp 文字发送与重试的接口和接口测试

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 2、5 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `routers/messages.py` 删 `POST /api/messages/whatsapp/send`、`POST /api/messages/{message_id}/whatsapp/retry`、`_send_result`，以及只给它们用的 `WhatsAppSendRequest` 与 `chatbot_send_service` 导入；`contact_service` 仍给会话列表的认领字段用，留着。`POST /api/messages/email/send` 没改。
- [x] `schemas/message.py` 删 `WhatsAppSendRequest` 与只给它用的 `field_validator` 导入。`chatbot_send_service.py`、`claim_service.py`、`routers/contacts.py`、`contact_service` 都没改。
- [x] `tests/test_chatbot_reply_api.py` 删经接口发送与重试的用例，含 CRM-TASK-115 搬来的四条 `test_template_retry_*` 与 `test_text_send_returns_empty_template_name`，以及只给它们用的 `_template_message`、`_text_message`、`_inbound`、`_chatbot`、`_seed_unconfirmed_template` 和无用导入；交还、agent_reply、消息字段与窗口字段的用例不变。
- [x] `tests/test_contact_claim_api.py` 删发送与重试遇到认领的四条用例和只给它们用的 `_configured`、`_outbound`、`_agent_message` 与导入；认领、释放与认领字段的用例不变。
- [x] `tests/test_message_permission.py` 的 `test_send_endpoint_refuses_and_sends_nothing` 改对 `POST /api/messages/email/send` 验证：403、`NOT_ASSIGNED`、`email_service.send_email` 没被调用；权限矩阵那条不变。
- [x] `tests/test_whatsapp_write_routes_removed.py` 加 `test_send_and_retry_routes_are_404_and_write_nothing`：对有号码且一分钟前来过消息的联系人请求发送、对一条 30 分钟前未确认的客服消息请求重试，都是 404，所有消息的内容与投递字段不变，替换 `httpx.AsyncClient` 断言没有建客户端也没有发请求，不引用 `chatbot_send_service`。共用的 `_seed` 加了那条未确认的客服消息，模板两条用例的断言不变。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-116 删掉模板服务，重试模板消息的测试搬到发送服务的测试里

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 2、4 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `services/chatbot_template_service.py` 整个删除；删前用搜索确认 backend 下只有 `tests/test_chatbot_template_service.py` 引用它。`chatbot_send_service.py` 没改，重试模板消息的分支留给 CRM-TASK-118。
- [x] `tests/test_chatbot_template_service.py` 整个删除。重试一节的四条（`test_template_retry_with_the_window_closed_calls_send_template`、`test_template_retry_keeps_the_row_whatever_the_outcome`、`test_template_retry_keeps_the_other_retry_checks`、`test_text_retry_still_calls_the_text_send`）搬到 `tests/test_chatbot_send_service.py`，参数与断言不变，说明里写明守住的是 CRM-TASK-097 的 AC5。
- [x] 随测试搬过去的夹具：`NOW`、`BSUID`、`BASE_URL`、`SECRET`、`S1`、`M1`、`SEND_TEMPLATE_PATH`，`_template_message`、`_user`、`_stored_claim`、`_sent`、`_chatbot`、`_paths`、`_retry`；与该文件已有夹具同名但内容不同的改名为 `_retry_contact`、`_retry_inbound`、`_retry_configured`，内容不变；`_seed`、`_response`、`_outbound` 与 `PHONE` 用该文件原有的。`_chatbot` 去掉只给读白名单用的 `templates` 分支与回调分支，替换 HTTP 客户端时改用该文件原有的 `_stub_http`，签名校验与路径检查不变，不引用模板服务。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-115 删掉读模板与发模板的接口，重试模板消息的测试先搬走

设计：docs/chatbot-workbench.md 第 6.1 节后端部分与第十八节第 2、4 条；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `routers/messages.py` 删 `GET /api/messages/whatsapp/templates`、`POST /api/messages/whatsapp/send-template`、`_template_dict` 与对 `chatbot_template_service` 的引用；`_send_result` 删 NO_OPT_IN、TEMPLATE_PENDING、TEMPLATE_UNKNOWN、TEMPLATE_PARAMS 四个分支，其余分支与顺序不变。文字发送与重试（含重试模板消息）不动，消息返回的 `template_name` 照旧。
- [x] `schemas/message.py` 删 `WhatsAppTemplateSendRequest`、`TEMPLATE_PARAM_FORBIDDEN` 以及只给它们用的 `re` 与 `Field` 导入；`chatbot_template_service.py`、`chatbot_send_service.py`、消息表的三列模板字段都没改。
- [x] `tests/test_template_api.py` 整个删除。`test_messages_carry_template_name` 搬到 `tests/test_chatbot_fields_api.py`，改用 `tests._people` 的人和客户，断言不变；四条 `test_template_retry_*` 与 `test_text_send_returns_empty_template_name` 搬到 `tests/test_chatbot_reply_api.py`，连同 `_template_message`、`_text_message`、`_inbound`、`_chatbot`、`_seed_unconfirmed_template`，断言不变；`_chatbot` 只替换 `chatbot_send_service._post_chatbot`，不再引用 `chatbot_template_service`；该文件原有的 `_seed` 加了可选的 `*rows`，原有调用不受影响。
- [x] 新增 `tests/test_whatsapp_write_routes_removed.py`：管理员登录后请求两个路径都得 404、消息数不变，并把 `httpx.AsyncClient` 换成记录用的假客户端，断言没有建客户端也没有发请求；测试不引用任何发送服务或模板服务。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-114 收件箱的 WhatsApp 会话改只读，回复框换成去工作台回复的提示

设计：docs/chatbot-workbench.md 第 6.1 节前端部分、第 6.2 节与第十八节第 3 条，docs/design/inbox-readonly/README.md 与 `boards/*.html`；设计闸门不适用（只删功能），依据 kelvinpang90/acuven_crm_demo#288。

**做了什么**

- [x] `ConversationView.tsx`：WhatsApp 会话底部不再渲染 ReplyBox，换成一行（上边线、`p-3`，左边「回复请到工作台」、右边「去回复」，放不下时按钮换行）；「去回复」按钮只定义一次（`workbenchButton`，显示条件仍是 WhatsApp 会话且 `workbench_reply_available === true`，点击走同一个 `openWorkbench`，共用 `openingWorkbench` 禁用），头部与底部渲染的是同一个元素；按钮不显示时提示照样在。邮件会话照旧渲染 ReplyBox。
- [x] `ConversationView.tsx` 删掉认领状态与认领、释放、接手按钮及头部的认领一行，交还 AI 的按钮、确认、5 秒延时刷新，重试按钮，以及 45 秒「发送中」计时；`author_kind` 为 agent、没有 `external_id` 的 WhatsApp 消息一律显示「未确认送出」、没有按钮；同时删掉 `retryErrorMessage`、`handbackErrorMessage`、`isHandoverActive` 与 `now` 属性。接管状态、送达状态与失败原因、消息来源、模板标签、会话简报、每条消息的翻译、转派、推送刷新与加载更早的消息不变。
- [x] `ReplyBox.tsx` 只剩邮件：主题、正文、发送、AI 起草（`channel` 固定 `email`）、回复框翻译与覆盖确认照旧；删掉 24 小时窗口、缺号码提示、发模板、认领冲突与接手并发送、4096 字上限，以及只给它们用的属性（`channel`、`contactName`、`waReplyWindowUntil`、`contactPhone`、`onClaimChange`）和 `claimedMessage`、`claimErrorMessage`、`whatsappErrorMessage`。`TemplateDialog.tsx` 整个删除。
- [x] `MessageList.tsx` 去掉「X 正在处理」小标与 `now` 属性；`Inbox/index.tsx` 去掉 30 秒时钟与传给两个子组件的 `now`。
- [x] `services/messages.ts` 删 `sendWhatsApp`、`getWhatsAppTemplates`、`sendWhatsAppTemplate`、`retryWhatsApp`；`services/contacts.ts` 删 `handbackWhatsApp`、`claim`、`releaseClaim`、`activeClaim` 与 `WhatsAppHandover`、`ActiveClaim`；`services/ai.ts` 的 `createReplyDraft` 只接受 `'email'`；`types/index.ts` 删 `WhatsAppTemplate`、`WhatsAppTemplateParam`、`ReplyClaim`、`ClaimResult`，以及 Contact 的 `wa_reply_window_until` 与三个 `reply_claimed_*`，`Conversation` 不再继承 `ReplyClaim`。
- [x] 中英 `inbox.json` 加 `workbenchReplyHint`（回复请到工作台 / Reply to WhatsApp messages in the workbench），删掉只被上述代码用到的文案（发送与重试的错误提示、窗口、发送中、交还、模板弹窗、认领、缺号码、译文超 WhatsApp 上限等）；仍被引用的与改动前就没人引用的不动，两个文件的键集合一致。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过收件箱，在任何环境都没有；以上行为是对照视觉稿与现有代码读代码写出的，删改后用搜索确认前端不再引用被删的接口、字段、函数与文案键。

---

## CRM-TASK-139 数据分析页加丢单原因卡片，并把总客户改叫总商机

设计：docs/deal-lost-reason.md 第五节、第十节第 9 条与第 10 条，docs/design/lost-reason/README.md 与 `boards/analytics-*.html`；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `services/analytics.ts` 加 `LostReasonStat`（`reason` 可为 null、`count`、`amount`），`AnalyticsDashboard` 多一个 `lost_reasons`。
- [x] `Analytics/index.tsx` 在两张图与销售排名之间加「丢单原因」卡片：每行名称、横条、单数、占比、金额；横条宽度按单数、最长的一条撑满，用 `bg-primary`，没填的一行名称用 `text-text-secondary`、横条用 `bg-text-muted`，并且前端再排一次保证它在最后；占比按单数占总单数取整；金额写完整的整数令吉、带千位分隔，不用 `formatMYR`；右上写所选天数、总单数与总金额；手机（`md` 以下）横条换到第二行、不显示占比；没有丢单时只留标题并显示「暂无数据」，照 `analytics-empty` 画板。
- [x] 原因名称用 `common:lostReasons.<代码>`；其余文案加在中英 `dashboard.json` 的 `analytics` 下，英文右上一句用 `_one` / `_other` 区分一单与多单。
- [x] 六个汇总数字上方加「累计，不随天数变化」；`totalContacts`、`newContacts` 两个键改名为 `totalDeals`、`newDeals`，文案改为总商机／新增商机（Total deals / New deals），其余四个名称中英不变，汇总数字仍用 `formatMYR`；转化趋势图例随「新增商机」改名，图表与销售排名其他部分不变。

**偏离了什么**

- 没有丢单时卡片右上不写天数、单数与金额，只显示「暂无数据」，照 `analytics-empty` 画板而不是验收标准里右上那一句的字面。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过这个页面，在任何环境都没有；以上行为是对照视觉稿与后端 `routers/analytics.py` 的返回格式读代码写出的。

---

## CRM-TASK-138 统计接口返回丢单原因，渠道分布按权限算

设计：docs/deal-lost-reason.md 第 4.4 节、第十节第 7 条、第六节例 7 与例 11；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `routers/analytics.py` 新函数 `_get_lost_reasons`：用这一页其他商机数字的同一范围（`_get_scoped_deal_conditions`，含没删除），只算状态已流失、`lost_at` 不早于窗口起点的商机，按 `lost_reason` 分组数单数与金额；金额转成数字，没填的 `reason` 为 null；排序为单数从多到少、金额从多到少、原因代码，没填的一律最后；没有商机的原因不出现，全没有时是空列表。窗口起点沿用现有的往前推所选天数（UTC）。
- [x] `routers/analytics.py` 新函数 `_get_channel_distribution`：原来的渠道查询搬进来，加上 `access_service.owner_scope` 按 `Message.assigned_to` 的范围；返回形状与占比算法不变。
- [x] `GET /api/analytics` 多返回 `lost_reasons`；其他数字与字段不变，两个新查询都只用通用的 SQL；`schemas/analytics.py` 未改。
- [x] 新测试 `test_analytics_lost_reasons.py`：在 SQLite 上直接调两个函数，测例 7、例 11、销售与经理与管理员各自的范围（管理员含没有负责人的）、窗口外与已删除与没流失的不算、排序与没填的在最后、空结果、渠道占比；每条写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-137 商机变成已流失时必须带原因

设计：docs/deal-lost-reason.md 第 4.1 节、第十节第 2 条、第六节例 8 与例 10；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `deal_service.update_deal`：从别的状态变成「已流失」而请求没带原因（没有这个字段或为 null）时抛 `DealRuleError("LOST_REASON_REQUIRED")`，放在「其他」缺说明的检查之前、给任何字段赋值之前，接口照现有的转换回 400，商机与跟进记录都不变。
- [x] 本来就是「已流失」的商机不经过这条检查，原因为空的旧商机照样能改其他字段；建商机、建客户与导入不经过 `update_deal`，不受影响。
- [x] `test_deal_lost_rules.py`：原来「不带原因照收」与「只带说明照收」两条改成被拒，按四种原状态和不带、null、只带说明、空说明各测一遍，断言同一请求里的金额没入库、没有跟进记录；加缺原因先于缺说明报、旧商机不带状态改标题两条；例 8、例 10 与新建的测试写明对应本任务的验收标准。
- [x] `test_deal_lost_api.py`：用会提交的客户端测不带原因变成「已流失」回 400 `LOST_REASON_REQUIRED`、同一请求的标题与金额没入库；缺原因先于缺说明报；例 8 走接口仍能保存；看不到的商机不带原因仍是 404。其他不带原因就改成「已流失」的现有测试已都带原因，未再改动。

**偏离了什么**

无。

**验证到什么程度**

后端测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-136 客户详情显示丢单原因，新建时不能直接选已流失

设计：docs/deal-lost-reason.md 第 4.2 节、第五节「客户详情」一条，docs/design/lost-reason/ 的 contact-desktop 与 contact-phone 画板；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `Contacts/ContactDetailPanel.tsx`：商机列表里状态为「已流失」的，在状态与金额下面多一行：有原因时原因加粗，没有原因时灰字显示「未填写原因」；有说明时接在后面（` · 说明`），整行最多两行，超出截断。其他状态的商机不变。
- [x] `Contacts/ContactDetailPanel.tsx`：「新建商机」的状态选项去掉「已流失」，默认仍是「潜在客户」，优先级与金额不变。
- [x] `Contacts/ContactForm.tsx`：新建客户时初始商机的状态选项去掉「已流失」，默认仍是「潜在客户」，其余选项不变。
- [x] 文案用 CRM-TASK-135 在 `common` 里加的 `lostReasons` 与 `lostReason.noReason`，没有新增文案。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱，没有可用的前端与后端环境）。

---

## CRM-TASK-135 漏斗拖到已流失时先选原因，商机弹窗也能填和改

设计：docs/deal-lost-reason.md 第五节、第十节第 8、10 条，docs/design/lost-reason/README.md 与 pipeline、dialog、edit-lost 开头的画板；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] 新组件 `Pipeline/LostReasonFields.tsx`：七个原因用真正的单选框（同一 `name`，方向键可选），说明框 `maxLength=300`；没选原因、选「其他」没写说明时，提示分别写在单选组与说明框下面，用 `aria-describedby` 与 `aria-invalid` 关联；同时导出七个代码与校验函数，两处共用。
- [x] 新组件 `Pipeline/LostReasonDialog.tsx`：用现有的 `Modal`，标题下一行是客户名 · 商机标题 · 金额（没有标题就省去）；内容自己限高、中间滚动，失败提示与按钮固定在下方。校验不过不发请求；保存中按钮不可点，遮罩、Esc 与关闭按钮都不理会；保存失败在按钮上方显示提示、内容留着，失败过之后再取消会重新加载漏斗。
- [x] `Pipeline/index.tsx`：拖到「已流失」只记下待处理的商机并弹框，不改画面、不发请求，原卡片在原处变淡；保存成功后才把卡片移过去，数量与金额随之变化，原因与说明取接口返回的值；取消什么都不变。拖到其他栏照旧先改画面再发请求，从「已流失」拖走时卡片上的原因、说明与时间一并清掉。
- [x] `PipelineCard.tsx`、`PipelineColumn.tsx`：只有「已流失」一栏的卡片多一行原因，没有的用灰字显示「未填写原因」，说明不显示；待处理的卡片变淡。
- [x] `DealEditModal.tsx`：状态为「已流失」时显示原因与说明并带出已填内容，换成别的状态就收起、不提交；状态、原因、说明只在改过时提交，清空说明发空字符串；从别的状态改成「已流失」必须选原因，本来就已流失且没有原因的可以只改其他字段；保存失败在按钮上方显示提示；弹窗最高九成屏高，标题与按钮固定，中间（含 AI 下一步建议与负责人下拉）滚动。
- [x] `types/index.ts` 加 `LostReason` 与 `Deal` 的三个字段；`services/pipeline.ts` 的卡片加三个字段、新增 `markDealLost`；`services/deals.ts` 的 `DealUpdateParams` 加 `lost_reason`、`lost_note`。
- [x] 中英 `common.json` 加 `lostReasons`（按代码取）与 `lostReason` 下的文案，照 README 文案表；页面不显示后端的错误信息。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过（Worker 沙箱，没有可用的前端与后端环境）。

---

## CRM-TASK-133 给以前已流失的商机补上丢单时间

设计：docs/deal-lost-reason.md 第三节旧数据一条、第十节第 5 条；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] 新迁移 `backend/alembic/versions/025_backfill_deal_lost_at.py`（revision 025，down_revision 024），只有数据：一条带关联子查询的 `UPDATE deals SET lost_at = COALESCE(...)`，MySQL 与 SQLite 通用。只更新 `status = 'lost'` 且 `lost_at` 为空的商机（不看 `deleted_at`，已删除的也补），值取该商机类型为 `status change`、内容匹配 `% changed from % to lost%` 的跟进记录中最大的 `created_at`，没有就取商机的 `created_at`。
- [x] 语句只设 `lost_at`，不动 `lost_reason`、`lost_note` 与 `updated_at`；已有 `lost_at` 的与不是已流失的不在条件内，再跑一次不变。downgrade 什么都不做，迁移说明写明原因：补上的时间与程序写的分不开，清空会连真的丢单时间一起抹掉。
- [x] 新测试 `backend/tests/test_migration_025_lost_at.py`，写法照 `test_migration_023`：迁移号与 down_revision；在内存 SQLite 的最小 `deals` 与 `activities` 表上执行，覆盖多条匹配记录取最新、内容后面带 Reason 与 Note 也匹配、只有变成别的状态的记录（以及别的类型的同样内容）时取商机建立时间、没有记录同样、已删除的也补、已有时间的与已成交、线索阶段的整行不变、只有 `lost_at` 变而 `updated_at` 等其他列不变、跟进记录不变、再跑一次结果相同、downgrade 不改数据；MySQL 方言离线生成的升级语句只有一条只设 `deals.lost_at` 的 UPDATE，降级没有语句；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-134 商机接口收丢单原因与说明，状态只收五种，漏斗返回原因

设计：docs/deal-lost-reason.md 第 4.1、4.3 节、第十节第 2、3、6 条；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `schemas/deal.py` 新增 `DealStatus`（五种状态）与 `LostReason`（第 3.1 节七个代码）两个 `Literal`；`DealCreate.status`、`DealUpdate.status` 与 `schemas/contact.py` 的 `ContactCreate.initial_status` 改用 `DealStatus`，缺省值仍是 `lead`。
- [x] `DealUpdate` 加 `lost_reason`（`LostReason`）与 `lost_note`：说明先去首尾空白，再限 300 字，超过回 422；空字符串原样交给业务函数，null 照旧被接口丢掉、等于没带。`DealResponse` 加 `lost_reason`、`lost_note`、`lost_at`。
- [x] `routers/deals.py` 的改商机接口捕获 `deal_service.DealRuleError`，用 `fail` 回 400，`code` 为业务函数给的错误码；权限、改负责人、商机不存在三步的顺序与返回不动。建商机与建客户的请求模型没有原因与说明字段。
- [x] `routers/pipeline.py` 每张卡片多返回 `lost_reason`、`lost_note`、`lost_at`（`isoformat()`，与 `updated_at` 同一写法）；阶段、排序、数量与范围不动。
- [x] 新测试 `backend/tests/test_deal_lost_api.py`，用会提交的客户端：第六节例 1、3、4、5 走接口；例 3 被拒时同一请求的标题与金额未入库、没有新跟进记录；三处状态的坏值（大小写不同、数字字符串、空字符串等）422 与五种都能用、缺省值不变；坏原因与超长说明 422、去空白后 300 字可存；说明带首尾空白、空字符串与 null；建商机与建客户不收原因；商机列表、建与改的返回、漏斗卡片的三个字段；销售改别人的商机仍是 404、不存在仍是 404、改负责人仍先回 403；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-132 商机变成已流失时记原因、说明与时间的业务规则

设计：docs/deal-lost-reason.md 第三节、第 4.1、4.2 节、第十节第 2 至 4 条；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] `deal_service.py` 新增 `DealRuleError`（带 `code`）。`update_deal` 先算结果状态、结果原因与结果说明（带了用请求的、没带或 null 用现在的；说明去首尾空白，空的为 null），结果状态是 `lost` 且原因为 `other` 而说明为空时抛 `LOST_NOTE_REQUIRED`；这一步在任何赋值与新增跟进记录之前。原因不必填，没带就存 null。
- [x] 通用的逐字段赋值跳过 `lost_reason`、`lost_note`、`lost_at`，改按第 4.1 节表格处理：变成已流失记 `lost_at = datetime.utcnow()` 并写原因与说明；一直是已流失只更新原因与说明，`lost_at` 不变；离开已流失三列清空；两头都不是已流失时不理会带来的原因与说明。
- [x] 状态变成 `lost` 时，`status change` 记录在原句后按第十节第 4 条接 `. Reason: <代码>` 与 `. Note: <说明>`；其他状态变化照旧；状态没变时不写记录。
- [x] `create_deal`、`contact_service.create_contact` 的初始商机、`import_contacts` 的两处建商机：状态是 `lost` 时 `lost_at` 记为现在、原因留空，其他状态三列为空。`_deal_to_dict` 多返回 `lost_reason`、`lost_note`、`lost_at`（ISO 格式，同 `won_at`）。
- [x] `seed.py`：Michael Scott 的商机原因 `price`、Rachel Green 的 `budget`，两单 `lost_at` 取 `created_ts`；其他种子数据不变。
- [x] 新测试 `backend/tests/test_deal_lost_rules.py`：直接调业务函数并提交会话，覆盖第六节例 1、例 3（抛错后商机各列不变、没有新跟进记录）、例 4 至 6、例 8 至 10，`other` 带现有说明只改金额能保存、清空说明被拒，只有说明、空说明存 null、不带原因变成已流失，三处新建的 `lost_at` 与返回的三个字段；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-131 商机表加丢单原因、说明与丢单时间三列

设计：docs/deal-lost-reason.md 第三节、第十节第 1 条；设计闸门 kelvinpang90/acuven_crm_demo#340。

**做了什么**

- [x] 新迁移 `backend/alembic/versions/024_add_deal_lost_fields.py`（revision 024，down_revision 023）：upgrade 给 `deals` 加 `lost_reason`（String(20)）、`lost_note`（String(300)）、`lost_at`（DateTime），都可空、没有默认值，再给 `lost_at` 建索引 `idx_deal_lost_at`；不更新现有的行。
- [x] downgrade 先删索引再删三列；迁移说明写明降级会丢掉填过的原因、说明与丢单时间，之后再升级也不还原。
- [x] `models/deal.py` 映射三列与索引 `idx_deal_lost_at`，类型与迁移一致；`lost_reason` 用普通 `String(20)`，不用数据库枚举。没有代码读写这三列，旧数据不补（留给 CRM-TASK-133）。
- [x] 新测试 `backend/tests/test_migration_024_deal_lost.py`，写法照 `test_migration_023`：迁移号与 down_revision；在内存 SQLite 的最小 `deals` 表（含一行）上 upgrade 再 downgrade，断言三列与索引出现又消失、行与原有列的值不变；MySQL 方言离线生成的语句只有三条加列与一条建索引（降级只有删索引与三条删列）；模型的列、默认值与索引与迁移一致；每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-130 用户管理改演示账号被拒时弹出提示

设计：docs/change-password.md 第四节第 5 条、第十节第 6 条，docs/design/account/README.md 与画板 `users-demo-refused`、`users-demo-refused-phone`；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] `UserForm.tsx` 新增并导出 `isDemoAccountRefusal`，按 `ApiError` 的 `error.code === 'DEMO_ACCOUNT'` 判断（写法同 `Inbox/TemplateDialog.tsx`）。保存（新建与编辑共用同一处）被拒时用 `react-hot-toast` 的 `toast.error` 显示提示；不调用 `onSaved`，编辑框不关、已填内容保留、列表不重新加载，保存按钮恢复可点。
- [x] `Users/index.tsx` 的启用停用：被拒时同样弹出这条提示，不重新加载列表。
- [x] 其他错误照旧不提示；建用户、列表与表单的外观和字段未改。
- [x] 文案加在中英 `settings.json` 的 `userManagement.demoAccountRefused`，文字照 README 文案表「用户管理的提示」。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过这个页面，在任何环境都没有；以上行为是对照设计文档与后端 `routers/users.py` 的返回格式读代码写出的。

---

## CRM-TASK-129 我的账号页面：自己改密码，手机上能进系统设置与退出登录

设计：docs/change-password.md 第五节、第十节第 6 条，docs/design/account/README.md 与 `boards` 里 account、demo、state 开头的画板；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] 新页面 `frontend/src/pages/Account/index.tsx`，`App.tsx` 在登录后的布局里加路由 `/account`，不限角色。内容最宽 560 像素：头像、姓名、邮箱与角色（角色名取 `settings` 命名空间已有的 `userManagement.*`）；`is_demo_account` 为真时只显示演示账号说明，否则显示改密码表单；用户资料还没取到时两样都不显示。只用项目现有的 Tailwind 类名（`card`、`input`、`btn-primary` 与主题色），没有引入 `account.css`；黄色提示用 Tailwind 自带的 amber。
- [x] 表单：三个密码框各有显示／隐藏切换（读屏文字随状态切换），`autocomplete` 依次为 `current-password`、`new-password`、`new-password`，另有一个隐藏的 `username` 框填当前邮箱。提交前按第五节检查：空着的写「请填写这一项」；新密码按码点（`[...s].length`）不足 8、UTF-8 超过 72 字节、与当前密码相同；再输入一遍与新密码不一致；错误写在对应的框下面，有错不发请求。提交中三个框、眼睛按钮与提交按钮都不可用，按钮显示转圈与「正在修改…」。
- [x] 成功时 `authStore.changePassword` 先把返回的两张令牌写进本地存储，页面再清空三个框并显示绿色提示。失败按错误码取文案：`WRONG_PASSWORD` 写在当前密码框下并带 `fields.remaining`；`PASSWORD_TOO_SHORT`、`PASSWORD_TOO_LONG`、`PASSWORD_INVALID`、`PASSWORD_UNCHANGED` 写在新密码框下；`ACCOUNT_LOCKED`、`PASSWORD_CHANGED_ELSEWHERE` 与 `DEMO_ACCOUNT`（演示账号那句说明）以红色写在表单上方；没有应答、5xx、认不出的错误码（含 `WRONG_PASSWORD` 却没有数字形式的剩余次数）一律以黄色显示「不确定有没有改成」。不显示后端的英文信息，密码与令牌不写控制台。
- [x] `services/auth.ts`：`UserInfo` 加 `is_demo_account`，新增 `ChangePasswordParams` 与 `authApi.changePassword`（`POST /auth/change-password`）；`types/index.ts` 与 `services/api.ts` 未改。
- [x] `Sidebar.tsx`：底部头像与姓名那一块改成去 `/account` 的链接，提示文字「我的账号」，在这一页时高亮；侧栏收起时也显示头像并能点。语言切换与退出登录未改。
- [x] `BottomTabBar.tsx`：最后一格由「系统设置」改为「我的」（人形图标），所有人都去 `/account`，其他格未改。手机宽度（与 `useBreakpoint` 一致，小于 768 像素）时页面下方有「系统设置」（只有管理员）与「退出登录」两行，桌面不显示。
- [x] 文案中英两份：新命名空间 `account`（`locales/zh|en/account.json`，在 `i18n.ts` 注册），底部那一格的名字是 `common` 的 `nav.me`；文字照 README 的文案表。

**偏离了什么**

无。

**验证到什么程度**

前端类型检查与构建由 PR 的必需检查 frontend 执行；检查结果由 Worker 和 CI 记录，不写在这里。没有在浏览器里实际操作过这个页面，在任何环境都没有；以上行为是对照设计文档与后端 `routers/auth.py` 的返回格式读代码写出的。

---

## CRM-TASK-128 用户管理不能改演示账号的密码、邮箱、角色与启用状态

设计：docs/change-password.md 第四节第 3、4 条，第十节第 5 条；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] `backend/app/routers/users.py` 的 `PUT /api/users/{id}`：依次判断用户不存在（404）、演示账号、邮箱重复、角色无效，全部通过才给字段赋值。是不是演示账号用 `demo_accounts.is_demo_account` 按库里现在的邮箱判断；`password` 不是 null，或 `email`、`role`、`is_active` 带了且与现值不同（邮箱按原样比较）就回 403 `DEMO_ACCOUNT`，整个请求不生效；没带、为 null 或与现值相同不算改，姓名与上级主管照旧可改。非演示账号的新邮箱在名单里（不分大小写，不管那个账号在不在）按邮箱重复拒绝。邮箱重复与角色无效的返回内容未改，但不再留下任何改动。
- [x] `PATCH /api/users/{id}/toggle`：用户不存在仍是 404；演示账号一律回 403 `DEMO_ACCOUNT`，先于不能停用自己的判断。
- [x] 建用户、列表、改语言、权限要求与前端未改。
- [x] 新测试 `backend/tests/test_demo_account_guard.py`，数据库会话替身在路由返回后提交（写法同 `database.py` 的 `get_db`），令牌用 `generate_tokens` 现签：设计例 10；演示管理员停用自己也是 `DEMO_ACCOUNT`；不存在 404；四项（含只改邮箱大小写）逐一被拒且同一请求里的姓名没改，按库里大小写不同与全小写的两个演示账号各测一遍；按库里的邮箱判断；带着没变的邮箱、角色、启用状态与 null 密码只改姓名与上级主管成功；演示账号的无效角色先回 `DEMO_ACCOUNT`；邮箱重复与角色无效时姓名与新邮箱没有入库；把别的账号改成大小写不同的演示邮箱、或不在库里的演示邮箱按邮箱重复拒绝；非演示账号照旧能改全部字段、保留原邮箱、启停与不能停用自己；非管理员仍是 403。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

---

## CRM-TASK-127 改密码的接口，登录与当前用户返回是否演示账号

设计：docs/change-password.md 第 3.2 节，第四节第 2 条，第十节第 4 条；设计闸门 kelvinpang90/acuven_crm_demo#325。

**做了什么**

- [x] `backend/app/schemas/auth.py` 新增 `ChangePasswordRequest`：只有 `current_password`、`new_password` 两个字符串，不去空白、不限长度，多带的键按 pydantic 默认忽略；缺字段或类型不对是框架默认的 422。
- [x] `backend/app/routers/auth.py` 新增 `POST /api/auth/change-password`：要登录（沿用 `get_current_user`，未改），用户只取自令牌，把两个字段原样交给 `auth_service.change_password`；`PasswordChangeError` 按第 3.2 节表格转成状态码（`DEMO_ACCOUNT` 403，`PASSWORD_TOO_SHORT`、`PASSWORD_INVALID`、`PASSWORD_TOO_LONG`、`WRONG_PASSWORD`、`PASSWORD_UNCHANGED` 400，`ACCOUNT_LOCKED` 423，`PASSWORD_CHANGED_ELSEWHERE` 409），用项目的 `fail` 外壳，`WRONG_PASSWORD` 带 `fields.remaining`，其余 `fields` 为 null，都不用 401；成功回 200，`data` 是业务函数返回的 `access_token`、`refresh_token`、`token_type`；成功与失败的应答都加 `Cache-Control: no-store`。
- [x] `backend/app/schemas/user.py` 的 `UserResponse` 加计算字段 `is_demo_account`，由 `demo_accounts.is_demo_account` 按邮箱算；登录与 `/api/auth/me` 都经它返回。用户管理各接口用的是自己的 `_user_to_dict`，返回内容不变。
- [x] 新测试 `backend/tests/test_change_pwd_api.py`，用登录接口现签的真实令牌、不替换 `get_current_user`，Redis 用内存替身换掉 `get_redis`：表格里八个错误码的状态码、外壳与 no-store；剩余次数 4 至 1 后 423；令牌无效、类型不对、已过期 401；没带令牌是框架现有的 403；缺字段、类型不对、null 为 422；密码不去空白、长度交给业务规则；请求里带别人的 id 或别人的当前密码仍只校验并修改自己；成功的三个键与 no-store，新令牌能调 `/api/auth/me` 与刷新、旧令牌两种都 401；演示账号 403、密码不变、不计次；`is_demo_account` 在登录与 `/api/auth/me` 对演示账号为真、对其他人为假；用户管理的返回键不变。每条测试写明守住的验收标准。

**偏离了什么**

无。

**验证到什么程度**

测试由 PR 的必需检查 backend 执行；检查结果由 Worker 和 CI 记录，不写在这里。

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
