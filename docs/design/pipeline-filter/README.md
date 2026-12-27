# 漏斗搜索与筛选的视觉稿

> 状态：**已确认**（Kelvin 2026-12-27，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#424）。流程、接口与规则以 [pipeline-filter.md](../../pipeline-filter.md) 为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `default-desktop`、`default-phone` | 经理与管理员打开漏斗，没有条件：标题下多一行搜索与筛选 |
| `sales-desktop`、`sales-phone` | 销售看到的，没有负责人下拉 |
| `filtered-desktop`、`filtered-desktop-en`、`filtered-phone`、`filtered-phone-en` | 选了条件：下拉变蓝，写明找到几单，可以清除；五栏的单数与金额跟着变 |
| `more-desktop`、`more-phone` | 「已流失」有 137 单，栏底可以再显示 100 单 |
| `more-capped` | 一栏超过 500 单，只能再用搜索或筛选找 |
| `empty-desktop`、`empty-phone` | 没有符合条件的 |
| `loading-desktop` | 改了条件、新结果还没回来：原来的画面变淡 |
| `failed-desktop`、`failed-phone` | 载入失败 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）；`pipeline-filter.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 桌面（768px 以上）搜索框占满剩余宽度，下拉每个 168px；窄到放不下时换行。手机上搜索框独占一行，下拉平分下一行（经理与管理员三个，销售两个），都至少 44px 高。
- 下拉用浏览器原生的 `select`，各有读屏名称（负责人、来源、优先级）；名字太长时截断。有值时边框与文字用主色，底色用主色的一成。
- 「找到 N 单」用 `role="status"`，载入失败用 `role="alert"`，读屏能读到。
- 栏底的「共 137 单」固定在栏的最下面，不跟着卡片滚动，不用拉到底才看见。
- 多了筛选行、「找到 N 单」与栏底按钮，栏内滚动区的最高高度从 `100vh - 260px` 改成 `100vh - 380px`。屏幕矮或下拉换行时整页仍可能上下滚动，这是接受的。
- 载入时下拉与搜索框不变淡；第一次载入时负责人下拉停用，只写「负责人」。
- 五栏仍是每栏至少 260px，放不下时左右滚动，与现在一样。`more-phone` 画的是滚到最右边的样子。
- 卡片本身不改。侧栏与底部导航照现状。
- 画板里的姓名、公司与数字都是编的；按钮点了没有反应。

## 文案

新文案放在 `common.json` 的一个嵌套对象 `pipelineFilter` 里，不加顶层的键：商机弹窗正在用不存在的 `unassigned`，加了顶层同名键，那里的文字会跟着变。英文分单复数的用 `count` 参数与 `_one`、`_other` 两个键，中文用不带后缀的键，照 `dashboard.json` 的 `lostReasonsSummary`。

| 位置 | 中文 | 英文 |
|---|---|---|
| 搜索框 | 搜索商机、客户或公司 | Search deals, contacts or companies |
| 负责人，名单还没取到 | 负责人 | Owner |
| 负责人，没选 | 全部负责人 | All owners |
| 负责人，没有负责人的（只有管理员有） | 未分配 | Unassigned |
| 负责人，已停用的人 | {{name}}（已停用） | {{name}} (inactive) |
| 负责人，网址里的人不在名单里 | 其他负责人 | Another owner |
| 来源，没选 / 没有来源 | 全部来源 / 没有来源 | All sources / No source |
| 优先级，没选 | 全部优先级 | All priorities |
| 有条件时 | 找到 {{count}} 单　清除筛选 | 1 deal found / {{count}} deals found　Clear filters |
| 没有符合条件的 | 没有符合条件的商机　[清除筛选] | No deals match　[Clear filters] |
| 载入失败 | 没有载入成功，请再试一次　[重试] | Couldn't load. Please try again.　[Retry] |
| 栏底，可以再显示 | 共 {{total}} 单，已显示 {{shown}} 单　[再显示 100 单] | Showing {{shown}} of {{total}} deals　[Show 100 more] |
| 栏底，到 500 了 | 共 {{total}} 单，已显示金额最高的 500 单，其余请用搜索或筛选找 | Showing the 500 largest of {{total}} deals. Use search or filters to find the rest. |
