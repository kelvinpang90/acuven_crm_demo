# 报价单的视觉稿

> 状态：**已确认**（Kelvin 2026-12-26，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#400）。流程、接口与规则以 [quotation.md](../../quotation.md) 为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

客户收到的 PDF（样张用本机的微软雅黑生成，上线用文泉驿微米黑，字形会略有不同）：

![PDF](reference/pdf.png)

草稿的 PDF，编号的位置印「草稿 DRAFT」：[pdf-draft.png](reference/pdf-draft.png)。

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `pipeline-desktop`、`contact-desktop`、`contact-phone` | 两处入口：每一单都有「报价单」，与「建项目 / 查看项目」同一行 |
| `list-desktop`、`list-phone`、`list-empty` | 一单的全部报价；还没有报价时 |
| `edit-desktop`、`edit-desktop-en`、`edit-phone` | 填写草稿，合计边填边算 |
| `edit-invalid`、`edit-invalid-phone` | 有栏目填错，不发请求 |
| `edit-failed`、`edit-failed-phone` | 没有保存成功 |
| `edit-changed`、`edit-changed-phone` | 别人已经改过或定稿 |
| `issue-desktop`、`issue-phone`、`issue-phone-en` | 定稿确认，默认勾选更新商机金额 |
| `issue-closed-deal` | 商机已成交或已流失，没有勾选框 |
| `issue-no-company` | 公司资料还没填 |
| `issued-desktop`、`issued-phone` | 已定稿，只读，可下载与复制 |
| `settings-desktop`、`settings-phone` | 设置里的公司资料；手机上导航移到上方横向滑动 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）；`quotation.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。
- 漏斗卡片与商机列表里的这一行分成左右两个链接：左边「报价单」，右边是现有的项目链接；没有项目链接时「报价单」占满整行。手机上至少 44px 高。
- 金额一律完整写出，两位小数加千分位，不缩写成 K 或 M；漏斗与客户详情里的商机金额照旧。数字靠右对齐。
- 有一栏填错时，错误写在那一栏下面，合计算不出来就显示「—」。
- 手机上项目每行一张卡片；总计与三个按钮固定在底部导航上方，「删除草稿」留在页面最下面。
- 新建而没保存过时，没有「删除草稿」。只剩一行时，不能再删行。
- 错误提示用 `role="alert"`，读屏能读到；每一行的删除按钮要有读屏文字。
- 手机上保存失败与「已经被改过」的提示在底部固定栏里、总计上方。
- 设置页手机版：导航在上方横向滑动，打开时滑到当前那一项；表单一栏。桌面不变。
- 列表最新的在最上面。
- 画板里的姓名、公司、地址、登记号与数字都是编的；按钮点了没有反应。

## 文案

| 位置 | 中文 | 英文 |
|---|---|---|
| 商机上的入口、列表标题 | 报价单 | Quotations |
| 列表按钮 | ＋ 新建报价 | + New quotation |
| 列表为空 | 这一单还没有报价 / 点「新建报价」，客户资料会自动带出。 | No quotations for this deal yet / Click "New quotation" and the customer details are filled in for you. |
| 状态 | 草稿、已定稿、已过期 | Draft, Issued, Expired |
| 填写页标题 | 报价草稿 | Draft quotation |
| 填写页按钮 | 看草稿 PDF、保存、定稿、删除草稿 | Preview PDF, Save, Issue, Delete draft |
| 折扣太大 | 折扣不能大于小计 | Discount can't exceed the subtotal |
| 必填的空着 | 必填 | Required |
| 数量 | 要大于 0，最多 999,999.99 | Must be above 0 and at most 999,999.99 |
| 单价 | 要在 0 到 9,999,999.99 之间 | Must be between 0 and 9,999,999.99 |
| 不是数字，或超过两位小数 | 请填数字，最多两位小数 | Enter a number with up to 2 decimals |
| 税率 | 要在 0 到 100 之间 | Must be between 0 and 100 |
| 有效天数 | 要在 1 到 365 之间 | Must be between 1 and 365 |
| 小计太大（写在小计下面） | 小计不能超过 9,999,999,999.99 | Subtotal can't exceed 9,999,999,999.99 |
| 满 50 行（「加一行」变灰，旁边写） | 最多 50 行 | Up to 50 lines |
| 保存失败 | 没有保存成功，请再试一次 | Not saved. Please try again. |
| 别人改过 | 这份报价已经被改过或定稿了。重新载入会丢掉你没保存的内容。/ 重新载入 | This quotation was changed or issued by someone else. Reloading discards your unsaved changes. / Reload |
| 定稿确认 | 见 `issue-desktop` | 见 `issue-phone-en` |
| 定稿成功（提示条） | 已定稿，编号 CQ-00012 | Issued as CQ-00012 |
| 定稿时商机已结束（提示条） | 已定稿。商机已经结束，金额没有改 | Issued. The deal is already closed, so its value was not changed. |
| 没有公司资料，管理员 | 报价单上要印公司名称。请先到设置里填好，再回来定稿。/ 去填公司资料 | The quotation needs your company name. Fill it in under Settings, then come back to issue. / Go to company profile |
| 没有公司资料，其他人 | 请找管理员在设置里填好公司资料。/ 知道了 | Ask an admin to fill in the company profile under Settings. / OK |
| 已定稿页按钮 | 下载 PDF、复制成新的一份 | Download PDF, Copy to new |
| 下载失败（提示条） | 暂时生成不了 PDF，请再试一次 | Couldn't create the PDF. Please try again. |
| 打不开（提示条） | 找不到这份报价，或你没有权限查看 | Quotation not found, or you don't have access to it. |
| 离开确认 | 有没保存的改动，确定离开？ | You have unsaved changes. Leave anyway? |
| 删除确认 | 删除这份草稿？删了不能恢复。 | Delete this draft? This can't be undone. |
| 设置页说明 | 印在报价单上。改了之后，已经定稿的报价不受影响。 | Printed on quotations. Issued quotations are not affected by later changes. |
| 设置页各栏 | 公司资料、公司名称、SST 登记号、地址、电话、邮箱、默认 SST 税率 %、默认条款 | Company profile, Company name, SST registration no., Address, Phone, Email, Default SST rate %, Default terms |
| 公司资料读取失败（写在页面里，不显示表单） | 暂时读不到公司资料，请刷新再试 | Couldn't load the company profile. Refresh to try again. |
| 列表打不开（提示条，回到漏斗页）：没有 deal 参数，或找不到商机 | 找不到这一单，或你没有权限查看 | Deal not found, or you don't have access to it. |
| 列表、单份或预填读取失败（提示条），不是找不到 | 暂时打不开，请再试一次 | Couldn't open this right now. Please try again. |
| 定稿失败（确认框里，按钮上方） | 没有定稿成功，请再试一次 | Not issued. Please try again. |
| 复制失败（提示条） | 没有复制成功，请再试一次 | Not copied. Please try again. |
| 删除草稿失败（提示条） | 没有删除成功，请再试一次 | Not deleted. Please try again. |
| 设置页保存成功、失败（提示条） | 已保存 / 没有保存成功，请再试一次 | Saved / Not saved. Please try again. |
