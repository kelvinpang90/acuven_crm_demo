# 赢单转项目的视觉稿

> 状态：**已确认**（Kelvin 2026-12-26，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#388）。流程、接口与规则以 [won-deal-to-project.md](../../won-deal-to-project.md) 为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `pipeline-desktop`、`pipeline-desktop-en`、`pipeline-phone` | 漏斗：「已成交」没有项目的显示「建项目」；有项目的在哪一栏都显示「查看项目」 |
| `contact-desktop`、`contact-phone`、`contact-phone-en` | 客户详情的商机列表，同样两种 |
| `form-desktop`、`form-desktop-en`、`form-phone`、`form-phone-en` | 从商机建项目的表单，内容已预填，最上面写明来自哪一单 |
| `form-failed` | 保存失败，填好的内容还在 |
| `form-not-won-phone` | 保存时这一单已经不是「已成交」 |
| `detail-desktop`、`detail-desktop-en`、`detail-phone` | 项目详情多一行来源；前四步没有日期 |
| `detail-reopened-no-link` | 商机改回「谈判中」，而且本人打不开这位客户，名字不是链接 |
| `detail-already-exists` | 这一单已经有项目，直接打开并提示 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）；`won-to-project.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 卡片与商机列表里的这一行是链接，整行可点，上面一条分隔线；手机上至少 44px 高。漏斗里放在拖动区外面，「已流失」的原因一行在它上面。
- 没有「建项目」也没有「查看项目」的商机，不留空行。
- 新建表单与项目详情保留自己现在的外框，不换成公共的 `Modal`。表单多了来源说明与错误提示，会变高：最高占屏幕的九成，中间滚动，标题与按钮固定。
- 手工新建与编辑时没有最上面的来源说明，其余一样，保存失败也显示同一种提示。
- 项目详情的来源一行，窄屏放不下时换行；没有来源就不留空行。取回来之前不占位。
- 保存中，×、遮罩与取消都点不动。
- 错误提示用 `role="alert"`，读屏能读到。
- 侧栏、底部导航、项目列表与客户详情里略去的部分都照现状；时间线只画到第 8 步。
- 画板里的姓名、公司、地址与数字都是编的；按钮点了没有反应。

## 文案

| 位置 | 中文 | 英文 |
|---|---|---|
| 商机上，没有项目 | ＋ 建项目 | + Create project |
| 商机上，有项目 | 查看项目 → | View project → |
| 表单最上面 | 来自商机：{{商机标题}} · {{客户名}}（没有标题就只写客户名） | From deal: … |
| 表单最上面第二行 | 保存后，所有同事都能看到项目里的客户名和地址。 | Once saved, everyone on the team can see the customer name and address. |
| 保存失败 | 没有保存成功，请再试一次 | Not saved. Please try again. |
| 保存时，或取预填内容时，已不是「已成交」（取预填内容时是提示条） | 这一单已经不是「已成交」，不能建项目 | This deal is no longer won, so a project can't be created. |
| 已经有项目（提示条） | 这一单已经有项目了，已为你打开 | This deal already has a project. Opened it for you. |
| 保存时，或取预填内容时，找不到这一单（取预填内容时是提示条） | 找不到这一单，或你没有权限查看 | Deal not found, or you don't have access to it. |
| 取预填内容、打开项目或客户时，其他失败（提示条） | 暂时打不开，请再试一次 | Couldn't open it. Please try again. |
| 网址里的项目找不到（提示条） | 这个项目不存在或已删除 | This project doesn't exist or was deleted. |
| 网址里的客户打不开（提示条） | 找不到这位客户，或你没有权限查看 | Contact not found, or you don't have access to it. |
| 项目详情来源 | 来自商机：{{标题}}　[状态]　客户：{{客户名}}（没有标题时省去标题） | From deal: … / Customer: … |
