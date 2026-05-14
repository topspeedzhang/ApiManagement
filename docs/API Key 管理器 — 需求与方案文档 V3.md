# API Key 管理器 — 需求与方案文档 V3

> 状态：✅ 已确认，可进入实现阶段
> 日期：2026-05-07
> 版本说明：V3 在 V2 基础上根据用户实际场景澄清，**大幅简化**。明确本工具是「个人 API Key 资产管理仪表盘」，不是 Agent 运行时凭据系统。
> 变更标记：本文档中由 Claude 在 V3 阶段修改/新增的内容标记为 **【Claude V3 更新】**。

---

## 一、项目定位（【Claude V3 更新】重新定义）

> **一个本地加密的 API Key 资产管理仪表盘。核心价值是「让用户不再忘记自己有哪些 Key、能不能用、配给谁用了」。**

### 核心用户

工具的主用户是**人**，不是 Agent。
Agent 集成是辅助查询接口，**不参与运行时 Key 释放**。

### 真实使用场景

1. 我手上 Key 太多了，需要一个地方集中查看
2. 这个 Key 还能用吗？过期了吗？被限流了吗？
3. 这个 Key 我之前给哪些 Agent / 项目用了？
4. 我新接了个项目要用 OpenAI Key，我有哪个 Key 还能用？
5. 哪些 Key 快过期了？要不要轮换？

### **不是**这些场景

- ❌ Agent 在运行时通过 MCP 查询并取得 OpenAI / Anthropic 模型 Key（这类 Key 在 Agent 自己的设置里配置，不会运行时取）
- ❌ 替代 dotenv / direnv 的项目级环境变量注入工具
- ❌ 团队级 Secret 管理平台（不做协作、不做同步）
- ❌ 调用代理 / 凭据代理（不做 proxy_only 模式）

---

## 二、用户需求

### 2.1 核心需求（P0）

| # | 需求 | 说明 |
|---|------|------|
| N1 | 记录 API Key 基本信息 | 名称、Key 值、所属服务、有效期、scope、备注 |
| N2 | 分类管理 | 按服务类型分类，支持自定义分类 |
| N3 | 自定义字段 | 不同分类可以有不同字段模板，每个字段可填说明 |
| N4 | 仪表盘统一查阅 | Dashboard 一目了然：总数、即将过期、失效、按分类聚合 |
| N5 | 健康检查 | 一键 Ping 对应服务，验证 Key 是否有效 |
| N6 | 过期提醒 | 红黄绿状态标识，即将过期 Top 列表，可选系统通知 |
| N7 | Agent / 项目绑定标签 | 手动给每个 Key 打多个标签，记录"已配给谁用了" |
| N8 | 数据安全 | 加密存储，主密码保护，完全本地 |
| N9 | 导入导出 | JSON / CSV / .env 格式，分级安全策略 |

### 2.2 次要需求（P1）

| # | 需求 | 说明 |
|---|------|------|
| N10 | MCP 只读接口 | 让 Claude / 其他 Agent 能查询 metadata，**永不返回明文** |
| N11 | 审计日志 | 记录所有读取、修改、健康检查操作 |

### 2.3 【Claude V3 更新】暂不做（V2 / V3 后再考虑）

| # | 内容 | 原因 |
|---|------|------|
| X1 | API 调用统计 | 大部分服务不开放 Usage API，强行做覆盖面太窄 |
| X2 | 跨设备同步 | 安全复杂度高，V1 不做 |
| X3 | Windows / Linux 支持 | V1 仅 macOS |
| X4 | Agent 运行时取明文 + 弹窗确认 | 真实场景不需要，去掉托盘应用与原生弹窗 |
| X5 | Per-Agent Token / proxy_only | 简化为单一只读 Token |

---

## 三、自定义字段需求详述

不同服务的 Key 有不同的附加属性，用户需要能够自定义字段：

- **字段类型**：text / number / date / url / select / **secret**（敏感字段，二次加密）
- **作用范围**：全局，或仅对特定分类生效
- **字段说明**：每个字段可填说明，方便人和 Agent 理解
- **示例**：
  - AI 服务分类 → `org_id`、`rate_limit`、`model_list`
  - 云服务分类 → `region`、`account_id`
  - 支付服务分类 → `webhook_secret`（标记为 secret）、`test_mode`

---

## 四、系统设计

### 4.1 架构概述

```
本地服务（Python + FastAPI，监听 127.0.0.1）
├── SQLCipher 加密数据库（SQLite + AES-256）
├── REST API        → Web UI 调用，需 Token 鉴权
├── MCP Server      → 仅返回 metadata，永不返回明文
└── CLI             → 导入 / 导出 / 健康检查批量触发

Web UI（React + TypeScript + TailwindCSS）
├── Dashboard       → 总览、状态、即将过期 Top
├── Key 列表 / 详情  → 增删改查、健康检查、绑定标签
├── 字段定义 / 分类管理
├── 审计日志
└── 设置             → 主密码、Recovery Phrase、Touch ID、自动锁定
```

**架构选择理由**：
- 后端 / 前端分离，开发快，迭代灵活
- 服务只监听 `127.0.0.1`，外部网络物理不可达
- 不需要托盘应用、不需要原生弹窗（真实场景不需要运行时确认）

### 4.2 数据模型

#### 表：`api_keys`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 名称，如 "OpenAI Production" |
| service | TEXT | 服务标识，如 "openai" / "anthropic" / "github" |
| category_id | UUID | 分类 ID |
| value | BLOB | Key 值（AES-256 二次加密） |
| expires_at | DATETIME | 有效期，可空 |
| scope | TEXT | 使用范围说明（自由文本） |
| notes | TEXT | 备注 |
| custom_fields | JSON | 自定义字段值（敏感字段单独加密） |
| status | TEXT | valid / invalid / restricted / quota_exceeded / rate_limited / network_error / unknown |
| last_verified_at | DATETIME | 最后健康检查时间 |
| last_verified_error | TEXT | 最后失败原因 |
| risk_level | TEXT | low / medium / high |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

#### 表：`field_definitions`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 字段标识，如 "org_id" |
| label | TEXT | 显示名 |
| field_type | TEXT | text / number / date / url / select / secret |
| options | JSON | select 类型的选项 |
| is_required | BOOL | 是否必填 |
| is_secret | BOOL | 是否敏感字段（敏感则二次加密） |
| apply_to | TEXT | global 或具体 category_id |
| description | TEXT | 字段说明（供人和 Agent 理解） |
| sort_order | INT | 显示顺序 |

#### 表：`categories`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 分类名 |
| description | TEXT | 分类说明 |
| icon | TEXT | 图标标识 |
| sort_order | INT | 排序 |

#### 表：`agent_tags`（【Claude V3 更新】手动标签）

> **设计说明**：V3 把 V2 的 `agent_bindings` 简化为「手动标签」。一个 Key 可以打多个 Agent 标签，标签由用户手动维护，记录"我把这个 Key 配给了哪些 Agent / 项目"。

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| key_id | UUID | 关联的 Key |
| agent_name | TEXT | Agent 名称，如 "Hermes" / "OpenClaw" / "Cursor" |
| project_name | TEXT | 项目名，可空 |
| note | TEXT | 备注，如"EduApp 项目用，2026-04 配置" |
| created_at | DATETIME | 标签创建时间 |

一个 Key 对应多条 `agent_tags` 记录，UI 上展示为多个标签。

#### 表：`audit_logs`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| timestamp | DATETIME | 发生时间 |
| actor | TEXT | user / mcp_agent |
| action | TEXT | view_metadata / view_secret / create / update / delete / health_check / export / import |
| key_id | UUID | 操作对象，可空 |
| detail | JSON | 上下文信息（IP、User-Agent、reason 等） |
| result | TEXT | success / denied / error |

### 4.3 健康检查（核心功能）

V1 内置 provider adapter，支持：

| 服务 | 检查方式 | 成功条件 | 可识别失败 |
|------|----------|----------|------------|
| OpenAI | 调用 `GET /v1/models` | 返回 200 | invalid / restricted / quota_exceeded / rate_limited / network_error |
| Anthropic | 调用轻量认证接口 | 返回 200 | 同上 |
| GitHub | 调用 `GET /user` 和 rate limit | 返回当前用户与限额 | invalid / restricted / rate_limited / network_error |

**触发方式**：
- 单 Key 手动触发（详情页"立即检查"按钮）
- 批量触发（CLI 或 UI"全部检查"）
- V1 不做定时自动检查（避免无意产生费用 / 触发风控）

**结果写入**：`status`、`last_verified_at`、`last_verified_error`、`verified_scopes`（可选）

**网络出口提示**：用户首次启用健康检查时弹出明确告知"将向第三方服务发起网络请求，可能产生少量费用"。

### 4.4 【Claude V3 更新】Dashboard 概览页

打开 Web UI 第一眼看到：

- **顶部状态卡片**：总 Key 数、有效数、失效数、即将过期数（< 30 天）
- **即将过期 Top 列表**：按 expires_at 排序，红/黄/绿标识
- **失效 Key 列表**：状态为 invalid / quota_exceeded 的 Key
- **按分类聚合**：每个分类下有几个 Key、健康率
- **最近操作**：最近 10 条审计日志摘要

### 4.5 【Claude V3 更新】MCP 只读接口（简化）

**设计原则**：MCP 永不返回明文。需要明文时，用户必须打开 Web UI 手动登录查看。

支持的 MCP 工具：

| 工具 | 功能 |
|------|------|
| `list_keys` | 列出所有 Key 的 metadata（不含明文） |
| `get_key_metadata` | 按 ID 查 metadata |
| `search_keys` | 按服务、分类、标签搜索 |
| `get_health_status` | 查健康状态 |

返回数据示例：

```json
{
  "id": "uuid",
  "name": "OpenAI Production",
  "service": "openai",
  "category": "AI 服务",
  "scope": "gpt-4, gpt-3.5",
  "expires_at": "2026-12-31",
  "status": "valid",
  "last_verified_at": "2026-05-01T10:00:00Z",
  "agent_tags": ["Hermes-EduApp", "Cursor-个人"],
  "custom_fields": {
    "org_id": { "value": "org-xxx", "description": "Organization ID" },
    "rate_limit": { "value": "10000/min", "description": "每分钟请求上限" }
  },
  "secret_value": null,
  "secret_access_url": "http://127.0.0.1:8742/keys/uuid"
}
```

`secret_value` 永远是 `null`，`secret_access_url` 是给 Agent 提示用户的链接，让用户自己打开浏览器登录后获取明文。

### 4.6 【Claude V3 更新】导入导出三级安全策略

| 类型 | 内容 | 确认要求 |
|------|------|----------|
| **Metadata 导出** | 不含明文（默认） | 无需额外确认 |
| **加密备份**（推荐） | `.backup` 文件，AES 加密，含明文 | 主密码确认一次 |
| **明文导出**（.env / .json / .csv 含明文） | 完全明文 | 主密码确认 + 红色警告 + 二次确认 |

CLI 导出明文必须加显式 flag：`--with-secrets`。

---

## 五、安全方案

### 5.1 威胁模型

| 威胁 | 风险等级 | 对策 |
|------|----------|------|
| 外部网络攻击 | 极低（可消除） | 只绑定 127.0.0.1 |
| 本机恶意进程访问 localhost | 中 | Session Token 鉴权 + 数据库加密 |
| CSRF（恶意网页通过浏览器发请求） | 中 | 严格 CORS + CSRF Token |
| 数据库文件被拷走 | 中 | AES-256 加密，主密码不落盘 |
| 内存中明文 Key 泄露 | 低 | 本地服务侧不缓存解密后的明文，单次请求生命周期内即销毁 |
| 设备被植入 rootkit | 超出范围 | 设备安全问题，本工具无法防护 |

> 注：明文 Key 一旦通过 Web UI 复制到剪贴板，就脱离本工具的保护范围。剪贴板内容能被其他进程读取。

### 5.2 加密方案

```
用户主密码
    ↓ Argon2id 派生（m=65536, t=3, p=4）
Master Key（仅驻留内存，不落盘）
    ↓
SQLCipher 整库加密（AES-256-CBC）
    +
api_keys.value 字段额外二次加密
    +
custom_fields 中标记为 is_secret 的字段也二次加密
```

### 5.3 【Claude V3 更新】主密码恢复机制（已确认方案 C）

V3 确认方案：

| 机制 | 作用 | 用户体验 |
|------|------|----------|
| **Recovery Phrase（24 词助记词）** | 主要恢复手段。首次设置主密码时一次性显示，要求用户确认已抄写 | 像加密钱包一样，自行妥善保管纸质副本 |
| **Touch ID 快捷解锁**（可选） | 日常解锁不用每次输主密码；Master Key 经 Touch ID 包装存入 macOS Keychain | 体验顺滑 |

**未推荐邮件方案的原因**：邮件不是端到端加密，邮箱被攻破即所有 Key 泄露，且需要存 SMTP 凭据，引入新的"鸡生蛋"问题。

### 5.4 访问控制

```
启动服务 → Web UI 提示输入主密码 → Argon2id 验证
    ↓ 通过
生成 Session Token（UUID v4，存内存）
    ↓
API 请求 Header: Authorization: Bearer <token>
    ↓
N 分钟（默认 15）无操作 → 自动锁定，Token 失效，Master Key 清除
```

MCP 客户端使用单独的**只读 Token**，启动时由用户在 UI 生成并复制到 MCP 客户端配置中。该 Token 仅能调用 MCP metadata 接口，不能修改数据，不能取明文。

### 5.5 CORS

```python
allow_origins = ["http://127.0.0.1:3000"]  # 仅本地 UI
allow_credentials = True
allow_methods = ["GET", "POST", "PUT", "DELETE"]
```

---

## 六、技术栈

| 层次 | 技术 |
|------|------|
| 后端 | Python 3.11+ / FastAPI |
| 数据库 | SQLite + SQLCipher |
| 密钥派生 | Argon2id |
| 字段加密 | PyCryptodome（AES-256-GCM） |
| Recovery Phrase | BIP39 词表生成 24 词 |
| Touch ID 集成 | pyobjc + LAContext |
| Web UI | React + TypeScript + TailwindCSS |
| CLI | Click |
| MCP | MCP Python SDK |
| 平台 | macOS（V1 仅 macOS） |

---

## 七、【Claude V3 更新】首次启动 Onboarding 流程

1. 用户首次启动 → 浏览器打开 `http://127.0.0.1:3000`
2. 引导设置主密码（Argon2id 强度提示）
3. 生成 24 词 Recovery Phrase，要求用户在纸上抄写
4. 让用户重新输入第 N 个、第 M 个词验证已抄写
5. 询问是否启用 Touch ID 快捷解锁（可选）
6. 引导创建第一个 Key（可选）或导入已有 Key
7. 引导生成 MCP 只读 Token（可选），展示如何配置到 Claude Desktop / 其他 MCP 客户端

---

## 八、功能列表

### 8.1 数据管理
- [ ] 新增 / 编辑 / 删除 API Key
- [ ] 分类管理（增删改排序）
- [ ] 自定义字段管理（含 secret 类型）
- [ ] Agent / 项目标签管理（一个 Key 多个标签）
- [ ] 风险等级手动设置（覆盖默认推断）

### 8.2 Dashboard 与查阅
- [ ] Dashboard 概览（统计卡片 + 即将过期 Top + 失效列表 + 分类聚合）
- [ ] 列表视图 + 关键词搜索 + 分类/标签筛选
- [ ] 详情页（含健康状态、最后检查时间、绑定标签、自定义字段）
- [ ] Key 值默认隐藏，点击 + 二次确认显示

### 8.3 健康检查
- [ ] 单 Key 手动触发
- [ ] 批量触发（"全部检查"）
- [ ] OpenAI / Anthropic / GitHub 三个 provider adapter
- [ ] 状态持久化、失败原因记录
- [ ] 首次启用时网络出口提示

### 8.4 过期提醒
- [ ] Dashboard 红黄绿标识（< 7 天 红 / < 30 天 黄）
- [ ] 即将过期 Top 列表
- [ ] 可选 macOS 系统通知（用 osascript 或 pync）

### 8.5 导入导出
- [ ] Metadata 导出（默认）
- [ ] 加密备份（.backup AES）
- [ ] 明文导出（强警告 + 二次密码确认）
- [ ] CLI 支持 `--with-secrets` flag
- [ ] 从 JSON / CSV / .env 批量导入

### 8.6 安全
- [ ] 主密码 Argon2id 验证
- [ ] Recovery Phrase 24 词
- [ ] 可选 Touch ID
- [ ] 自动锁定（默认 15 分钟可配置）
- [ ] 数据库 SQLCipher 整库加密
- [ ] Key 值与 secret 字段二次加密
- [ ] Session Token + MCP 只读 Token 分离

### 8.7 MCP 只读接口
- [ ] list_keys / get_key_metadata / search_keys / get_health_status
- [ ] 永不返回明文，仅 metadata
- [ ] 单独 MCP Token，可吊销

### 8.8 审计日志
- [ ] 所有读写、健康检查、导入导出操作记录
- [ ] UI 审计页：按时间、actor、action 筛选
- [ ] 日志保留策略：默认保留 90 天，可配置；自动清理过期日志
- [ ] 日志可导出 CSV

---

## 九、待确认问题

✅ 所有关键决策已确认。

| # | 问题 | 决策 |
|---|------|------|
| Q1 | Per-Agent Token 实现难度 | 简化方案，不做（V3 改为单一只读 Token） |
| Q2 | 托盘 + 原生弹窗 | 不做（场景不需要） |
| Q3 | metadata 默认允许 / 明文需确认 | MCP 永不返回明文，明文一律去 Web UI 登录查看 |
| Q4 | 主密码恢复机制 | ✅ Recovery Phrase（24 词）+ 可选 Touch ID（方案 C） |
| Q5 | 导出前确认 | 三级安全策略：metadata / 加密备份 / 明文（强警告 + 二次确认） |

---

## 十、【Claude V3 更新】V3 相对 V2 的主要变化总结

| 方向 | V2 | V3 |
|------|----|----|
| 项目定位 | 个人 AI 资产知识库（含 Agent 运行时取 Key） | **个人 API Key 资产管理仪表盘**（Agent 不参与运行时取 Key） |
| 托盘应用 + 原生弹窗 | 必做 | **去掉** |
| Per-Agent Token + 分级权限 | 必做 | **简化为单一只读 Token** |
| metadata 默认 / 明文需确认 | 复杂的运行时确认流程 | **MCP 永不返回明文**，明文一律去 Web UI 看 |
| Agent 身份模型（agent_id / agent_app / workspace_path）| 必做 | **简化为手动标签 `agent_tags`** |
| API 调用统计 | 期望支持 | **V1 不做** |
| proxy_only | 保留字段 | **去掉** |
| 健康检查 | 可选功能 | **核心功能（P0）** |
| Dashboard 概览页 | 未明确 | **核心功能（P0）** |
| Recovery Phrase + Touch ID | 未确定 | **推荐方案** |

V3 的复杂度比 V2 降低约 40%，更贴合"工具是给人用的"这一真实定位。
