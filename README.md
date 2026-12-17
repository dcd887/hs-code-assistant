# 税则通 - 商品编码与税率查询工具

微信小程序，输入商品名称即可查询 HS 编码（海关商品编号）、对应品目的进口关税与增值税。数据整理自财政部《中华人民共和国进出口税则（2026）》公开出版物，覆盖全部 8,972 个税则号列。本工具为**纯检索工具**：不含 AI 生成、问答或大模型调用。

> ![在线预览](docs/screenshots/preview.png)

## 功能

- 商品名称模糊搜索，返回最匹配的 HS 编码（含真实匹配度，见下）
- 显示对应品目的进口关税、增值税、综合税率
- 展示所引用的税则号列与品目条文位置
- 历史查询记录（仅存本机）
- 一键复制 HS 编码 / 复制归类依据检索报告

### 关于「匹配度」

匹配度由检索相关度换算（命中字段数、命中片段长度、是否命中品目号），范围 0.55–0.99；
预置表条目为人工核对的精确命中，标注 0.99。它**不是归类正确率**。
未命中（相关度低于阈值）时不返回编码，而是提示补充材质/用途/加工工艺。

## 技术架构

```
微信小程序（前端，WXML/WXSS/JS）
    ↓ HTTPS（callContainer / 云托管）
FastAPI 后端（Python，纯本地检索，无外部模型调用）
    ↓
本地税则数据库（JSON，8,972 条 + 1,228 品目描述）
```

## 目录结构

```
hs-code-ai-assistant/
├── data/
│   ├── hs_codes_full.json           # 完整税则数据库（8,972条，含 meta 版本信息）  ※ 实际运行路径为 backend/data/
│   ├── hs_codes.json                # 精选常见商品（60条）
│   └── 海关商品归类知识库_2026.md    # 知识库文档
├── backend/
│   ├── main.py                      # FastAPI 后端（检索 + 限流 + CORS 白名单）
│   ├── requirements.txt
│   └── data/                        # 运行时实际加载的数据（单一数据源）
├── mcp/
│   └── hs_code_server.py            # MCP 工具服务器（可选）
├── tooling/                         # 数据迁移与验证脚本（见 tooling/README）
├── miniprogram/                     # 微信小程序前端
│   ├── pages/
│   │   ├── index/                   # 首页（搜索）
│   │   ├── result/                  # 结果页
│   │   ├── history/                 # 历史记录
│   │   └── about/                   # 关于页
│   ├── app.js / app.json / app.wxss
│   └── project.config.json
├── Dockerfile                       # 微信云托管部署
├── DEPLOY.md                        # 部署指南
└── README.md
```

## 快速开始

### 1. 安装后端依赖

```bash
cd backend
python -m venv .venv
.venv\Scripts\activate
pip install -r requirements.txt
```

### 2. 启动后端

```bash
cd backend
uvicorn main:app --host 0.0.0.0 --port 8000
```

无需任何密钥：后端不再持有大模型 API Key。（历史版本的 `.env` 中的 `LLM_*` 变量已无用，可删除。）

可选环境变量：

| 变量 | 默认 | 说明 |
|---|---|---|
| `ALLOW_ORIGINS` | `https://servicewechat.com,https://mp.weixin.qq.com` | CORS 白名单，逗号分隔；`*` 表示通配（此时自动关闭 credentials） |
| `RATE_LIMIT_MAX` | `120` | 每 IP 每分钟请求上限 |

### 3. 微信小程序

1. 用微信开发者工具打开 `miniprogram/` 目录
2. AppID: `wxb044bbb96b2b11a7`
3. 开发阶段在 `app.js` 中配置 `apiBase` 为后端地址
4. 详情 → 本地设置 → 勾选「不校验合法域名」

## API 接口

### POST /api/classify

商品归类检索。请求体 `description` 长度 1–200（服务端强制）。

**请求：**
```json
{ "description": "智能手机" }
```

**响应：**
```json
{
  "status": "success",
  "mode": "preset",
  "recommendations": [
    {
      "hs_code": "8517.1300",
      "name": "移动电话",
      "confidence": 0.99,
      "confidence_pct": 99,
      "match_score": 100.0,
      "reason": "蜂窝网络或其他无线网络的移动电话",
      "basis": "依据：8517.13条文——移动电话，包括智能手机",
      "tax": {
        "import_tariff": "0%",
        "vat_rate": "13%",
        "comprehensive_rate": "13.0%"
      }
    }
  ],
  "disclaimer": "本结果基于常见商品预置归类，仅供参考，不构成申报依据，最终申报责任由申报主体承担。最终归类以海关核定为准。"
}
```

### GET /api/hs/{hs_code}
查询指定 HS 编码详情（有限流）。

### GET /api/categories
获取商品类别列表（有限流）。

### GET /
服务与数据版本信息（`version`、`data.records`、`data.meta`），用于确认线上跑的是哪一版数据。

### POST /api/classify/ai
**已下线**，固定返回 `410 Gone`。个人主体小程序不得提供 AI 问答（深度合成）能力；服务端不再持有大模型密钥，也不向第三方发送用户输入。

## 数据来源

- 财政部《中华人民共和国进出口税则（2026）》（公开出版物，1492页，8,972个税则号列）

数据文件带 `meta` 段（数据集版本、生效日期、条数、非零税率条数、来源说明、`recovered_fields` 修复记录）。
本工具为个人开发的查询辅助工具，**非海关官方产品**。

## 部署

详见 [DEPLOY.md](./DEPLOY.md)（微信云托管 + Docker）。

## 免责声明

本工具为个人开发的查询辅助工具，非海关官方产品。查询结果仅供参考，不构成正式报关依据，实际归类以海关核定为准。

## 数据字段的已知缺口（2026-11-22 审计）

- **监管条件（supervision）未收录**：8972 条全部为空，字段为占位符。需要监管条件时请查税则原文，不要依赖本库此字段。
- **description 尾部有解析残留**：2985 条（33.3%）的 description 以税率数字结尾（如 `改良种用 0`），为早期解析脚本残留，不影响 name 与税率字段。
- **data/ 下的旧副本已归档**：见 `data/_legacy/说明.md`。运行时不读该目录。
