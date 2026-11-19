# 微信小程序快速登录

## 后端配置

复制 `backend/.env.example` 为 `backend/.env`，填写：

```dotenv
WECHAT_APP_ID=你的小程序 AppID
WECHAT_APP_SECRET=微信公众平台后台的 AppSecret
AUTH_TOKEN_SECRET=至少 32 位随机字符串
APP_ENV=production
```

`WECHAT_APP_SECRET` 和 `AUTH_TOKEN_SECRET` 只放在后端服务器，不能写进小程序代码或提交 Git。

后端通过 `jscode2session` 换取 OpenID，并签发自己的 Bearer 令牌。微信 `session_key` 不会返回给前端。

## 小程序配置

1. 将 `frontend/src/services/api.ts` 的 `VITE_API_BASE_URL` 配置为 HTTPS API 域名。
2. 在微信公众平台配置 request 合法域名和 socket 合法域名。
3. socket 域名必须支持 `wss://`，API 域名必须支持 `https://`。
4. 发布前删除开发环境中遗留的本地地址和测试令牌。

小程序首次请求业务接口时会自动调用 `wx.login`，令牌保存于本地 Storage；登录接口失败时前端会提示用户重试。

## 数据库

首次启动会自动创建 `users` 表，并给 `practice_records` 增加 `user_id` 字段。生产环境必须保证 `backend/data`（或部署配置指定的数据目录）对后端进程可写，并定期备份 `yanlian.db` 与录音目录。

开发环境允许无令牌请求以便 H5 联调；将 `APP_ENV` 设为 `production` 后，训练记录、统计、录音和实时通话都必须携带有效令牌。
