# 微信云托管部署指南

## 前置条件
- 小程序已完成微信认证（个人主体30元）
- 已开通微信云托管（免费额度足够MVP）

## 部署步骤

### 1. 开通云托管
1. 微信开发者工具 → 「云开发」→「云托管」
2. 按提示开通，选择「按量付费」（有免费额度，MVP阶段不花钱）
3. 创建服务，服务名：`hs-code-api`

### 2. 配置环境变量（可选）
后端不再持有任何大模型密钥，**部署不需要配置任何密钥**。
以下为可选调优项，不配则使用默认值：

| 变量名 | 默认值 | 说明 |
|---|---|---|
| ALLOW_ORIGINS | `https://servicewechat.com,https://mp.weixin.qq.com` | CORS 白名单，逗号分隔 |
| RATE_LIMIT_MAX | `120` | 每 IP 每分钟请求上限 |

> 注意：环境变量在云托管控制台配置，不要写进代码或Dockerfile。
> 若历史版本配置过 `LLM_API_KEY` / `LLM_BASE_URL` / `LLM_MODEL`，可以删除，代码已不再读取。

### 3. 部署
方式一（推荐）：微信开发者工具内上传
1. 开发者工具 → 云托管 → 服务管理 → 上传代码
2. 选择项目根目录（含Dockerfile）
3. 端口填8000
4. 等待构建部署（约3-5分钟）

方式二：CLI部署
```bash
npm install -g @cloudbase/cli
tcb login
tcb service deploy --name hs-code-api --source .
```

### 4. 获取访问地址
部署成功后，云托管会给一个默认域名，格式如：
`https://hs-code-api-xxxxxxx.ap-shanghai.run.tcloudbase.com`

### 5. 小程序端配置
修改 `miniprogram/app.js`：
```js
apiBase: 'https://hs-code-api-xxxxxxx.ap-shanghai.run.tcloudbase.com'
```

或者用 `wx.cloud.callContainer()` 直接调用（推荐，免域名配置）：
```js
wx.cloud.callContainer({
  path: '/api/classify',
  method: 'POST',
  data: { description },
  success: res => { ... }
})
```

### 6. 验证
访问 `https://你的域名/` 应返回（`version` 与数据 `meta` 都从代码单一来源读出，
可用于确认线上部署的到底是哪一版代码与哪一版数据）：
```json
{
  "status": "ok",
  "service": "税则通",
  "version": "1.1.0",
  "data": {
    "file": "hs_codes_full.json",
    "records": 8972,
    "non_zero_import_tariff": 6651,
    "meta": { "version": "2026.1", "effective_date": "2026-01-01", "...": "..." }
  }
}
```

## 免费额度
- 云托管：每月一定免费额度（GB-s、请求次数），MVP阶段足够
- 超出后按量付费，成本很低

## 回滚
云托管支持版本管理，出问题一键回滚到上一版本。
