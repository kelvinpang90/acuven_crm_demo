# 「我的账号」与改密码的视觉稿

> 状态：**已确认**（Kelvin 2026-12-20，原话「都按建议，批准」，PR kelvinpang90/acuven_crm_demo#325）。流程、接口与规则以 [change-password.md](../../change-password.md) 为准，这里只管外观与文案。

![手机](reference/phone.png)

![桌面](reference/desktop.png)

| 画板（`boards/*.html`，断网也能用浏览器打开） | 画的是什么 |
|---|---|
| `account-desktop`、`account-desktop-en` | 桌面：侧栏底部的头像那一块是入口；英文 |
| `account-desktop-slim` | 桌面：侧栏收起时，入口只剩头像；这张是管理员 |
| `account-phone`、`account-phone-en` | 手机：底部最后一格「我的」；非管理员只有退出登录 |
| `account-phone-admin` | 手机：管理员多一行「系统设置」 |
| `demo-desktop`、`demo-phone` | 演示账号：只有说明，没有表单 |
| `state-errors`、`state-errors-phone` | 填得不合规则，提示写在对应的框下面 |
| `state-wrong` | 当前密码不对，带剩余次数 |
| `state-locked`、`state-unsure` | 试错太多次（红）、没收到回应（黄），写在表单上方 |
| `users-demo-refused`、`users-demo-refused-phone` | 用户管理：改演示账号被拒，弹出现有样式的提示；这一页其他地方照现状，画板只画个大概 |
| `state-saving` | 提交中：框与按钮都不能动 |
| `state-saved`、`state-saved-phone` | 改好了（绿），三个框清空 |

## 照着做时的规则

- 颜色、圆角、按钮与输入框都是项目现有的（`tailwind.config.js`、`index.css`）；`account.css` 只是为了画板能单独打开，前端用 Tailwind 类名写，不引入这个文件。新加的只有黄色提示。
- 内容最宽 560 像素、靠左；宽度小于 768 像素时用手机版，与现有的 `useBreakpoint` 一致。
- 侧栏与底部导航照现状，只改画板里画出的入口。
- 画板里的姓名、邮箱都是编的；除了浏览器自带的效果，画板上的按钮点了没有反应。

## 文案

| 位置 | 中文 | 英文 |
|---|---|---|
| 页标题、侧栏入口的提示 | 我的账号 | My account |
| 手机底部最后一格 | 我的 | Me |
| 表单标题、按钮 | 修改密码 | Change password |
| 表单说明 | 改好之后，其他设备上的登录会全部退出，这里不用重新登录。 | Your other devices will be signed out. You will stay signed in here. |
| 三个框 | 当前密码／新密码／再输入一遍新密码 | Current password / New password / New password again |
| 新密码下面的提示 | 至少 8 个字符 | At least 8 characters |
| 眼睛按钮（读屏） | 显示密码／隐藏密码 | Show password / Hide password |
| 提交中 | 正在修改… | Changing… |
| 没填 | 请填写这一项 | Fill this in |
| 太短 | 新密码至少要 8 个字符 | The new password needs at least 8 characters |
| 太长 | 新密码太长，请缩短一些 | The new password is too long. Make it shorter. |
| 含不能用的字符 | 新密码里有不能用的字符 | The new password has a character that can't be used |
| 与当前相同 | 新密码不能与当前密码相同 | The new password must differ from the current one |
| 两遍不一致 | 两次输入的新密码不一致 | The two new passwords don't match |
| 当前密码不对 | 当前密码不对，还可以再试 {{remaining}} 次 | Wrong current password. Tries left: {{remaining}} |
| 锁定 | 试错次数太多，请 10 分钟后再试。 | Too many wrong tries. Try again in 10 minutes. |
| 别处刚改过 | 密码刚在别处改过，这次没有改成。 | The password was just changed somewhere else, so this change was not made. |
| 没收到回应、5xx、认不出的错误 | 没有收到回应，不确定有没有改成。请用新密码重新登录试试。 | No reply, so we can't tell if it changed. Try signing in again with the new password. |
| 成功 | 密码已修改，其他设备上的登录已退出。 | Password changed. Your other devices are signed out. |
| 演示账号 | 演示账号不能改密码。这个账号的密码公开给所有访客使用。 | Demo accounts can't change their password. This password is public for every visitor. |
| 用户管理的提示 | 演示账号的密码、邮箱、角色与启用状态不能改 | Demo accounts' password, email, role and status can't be changed |
| 手机上的两行 | 系统设置／退出登录 | Settings / Logout |
