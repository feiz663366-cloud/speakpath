# 前端回归

在 `frontend/` 执行，Node 22+、先 `npm ci`。

- `npm test`：使用现有 TypeScript 编译器和 Node test，直接执行生产纯函数；覆盖胶囊兜底、日期轮换、报告模式/长度规则和激活守卫。
- `npm run typecheck`：检查 TS 源码；跳过第三方声明内部检查，Vue 模板由构建验证。
- `npm run build:mp-weixin`：实际交付包。
- `npm run build:h5` 后执行 `npm run test:e2e`：仅用于浏览器回归。静态服务自动创建和关闭，后端请求用 fixture，不写真实用户数据库。Windows 默认探测 Chrome/Edge；也可设 `E2E_CHROME` 指定浏览器路径。其他系统先 `npx playwright-core install chromium`。
- `npm run test:mp`：微信开发者工具模拟器回归。先构建 mp 包、在工具中登录并开启「设置 → 安全 → 服务端口」，设置 `WECHAT_DEVTOOLS_CLI` 为 `cli.bat` 的绝对路径；或设置 `MP_AUTOMATION_WS` 连接已开启的自动化会话。使用独立验收项目/会话运行，避免打断日常调试。网络用 fixture，原有 token 会恢复；缺开发者工具连接时明确返回失败。

微信测试仍需补真机登录、授权、录音与音频播放验收。`test:mp` 不自动提交或上传小程序。
