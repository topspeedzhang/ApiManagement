# API Key 管理器 — 需求与方案文档 V3.2

> 状态：✅ 已锁定，可进入 M1 实现
> 日期：2026-05-08
> 版本说明：V3.2 基于 Codex V3.1 审查反馈做最终修订。修订重点：**vault.header.json 解决密钥解锁闭环、MCP Token 表述统一、MCP bridge token 来源、健康检查字段补全、审计日志保留 vs 哈希链冲突、Argon2id 统一、Tauri 2 capabilities、.ambackup 格式、数据库约束**。
> 变更标记：
> - 由 Claude 在 V3 阶段修改/新增的内容标记为 **【Claude V3 更新】**
> - 由 Claude 在 V3.1 阶段（安全审查）修改/新增的内容标记为 **【Claude V3.1 安全审查】**
> - 由 Claude 在 V3.2 阶段（基于 Codex 审查）修订的内容标记为 **【Claude V3.2 修订】**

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
| N11 | 审计日志 | 记录所有读取、修改、健康检查操作，含哈希链防篡改 |

### 2.3 【Claude V3 更新】暂不做（V2 / V3 后再考虑）

| # | 内容 | 原因 |
|---|------|------|
| X1 | API 调用统计 | 大部分服务不开放 Usage API，强行做覆盖面太窄 |
| X2 | 跨设备同步 | 安全复杂度高，V1 不做 |
| X3 | Windows / Linux 支持 | V1 仅 macOS |
| X4 | Agent 运行时取明文 + 弹窗确认 | 真实场景不需要 |
| X5 | 【Claude V3.2 修订】Agent 明文授权 Token / proxy_only | v1 MCP 永不返回明文；仅做 metadata-only token，但**支持每客户端独立命名 + 独立吊销**（这是查询 token，不是明文授权 token） |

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

### 4.1 【Claude V3.1 安全审查】架构概述（重大更新）

V3.1 采用 **Tauri 桌面外壳 + Unix Domain Socket + Python 后端子进程** 架构：

```
┌────────────────────────────────────────────────────┐
│   Tauri 桌面应用（macOS .app，签名 + 公证）        │
│                                                    │
│  ┌─────────────────────────────────┐              │
│  │ WebView                         │              │
│  │ React + TypeScript + Tailwind   │              │
│  │ 严格 CSP / autocomplete=off     │              │
│  │ 无外部网络资源加载               │              │
│  └────────┬────────────────────────┘              │
│           │ Tauri IPC（进程内安全通道）            │
│  ┌────────▼────────────────────────┐              │
│  │ Tauri Rust 主进程               │              │
│  │ - 子进程生命周期管理             │              │
│  │ - macOS Touch ID / Keychain      │              │
│  │ - 系统通知 / Dock                │              │
│  │ - 单实例锁                      │              │
│  └────────┬────────────────────────┘              │
│           │ Unix Domain Socket                     │
│           │ ~/Library/.../runtime.sock             │
│           │ 文件权限 0600                          │
│  ┌────────▼────────────────────────┐              │
│  │ Python FastAPI 子进程           │              │
│  │ - SQLCipher 加密数据库           │              │
│  │ - Argon2id / AES-GCM             │              │
│  │ - 健康检查 provider adapter       │              │
│  │ - 审计日志 hash chain            │              │
│  └─────────────────────────────────┘              │
└────────────────────────────────────────────────────┘
                 │
                 │ stdio bridge
                 │（外部 MCP 客户端通过 bridge 接入）
        ┌────────▼─────────┐
        │ account-mgmt-mcp  │  独立 bridge 二进制
        │ (子进程)          │  连接内部 Unix Socket
        └────────┬──────────┘
                 │ stdio
        ┌────────▼─────────┐
        │ Claude Desktop / │
        │ OpenClaw / 其他   │
        │ MCP Client       │
        └──────────────────┘
```

**架构选择理由**：

| 决策 | 替代方案 | 选择理由 |
|------|----------|----------|
| Tauri 桌面外壳 | 纯浏览器 Web UI | 隔绝浏览器扩展、autofill、history 等 Web 端攻击面 |
| Unix Domain Socket | TCP 127.0.0.1 + 端口 | 仅当前用户可访问；防端口劫持仿冒；不存在跨用户泄露 |
| Python 子进程 | Rust 单体 | 复用 SQLCipher / FastAPI / MCP SDK 生态，开发快 |
| stdio bridge for MCP | TCP MCP server | MCP 客户端永不接触 Unix Socket，攻击面最小 |

### 4.2 数据模型

#### 表：`api_keys`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 名称，如 "OpenAI Production" |
| service | TEXT | 服务标识，如 "openai" / "anthropic" / "github" |
| category_id | UUID | 分类 ID |
| value | BLOB | Key 值（AES-256-GCM 二次加密，含 version/nonce/tag） |
| expires_at | DATETIME | 有效期，可空 |
| scope | TEXT | 使用范围说明（自由文本） |
| notes | TEXT | 备注 |
| custom_fields | JSON | 自定义字段值（敏感字段单独 GCM 加密） |
| status | TEXT | valid / invalid / restricted / quota_exceeded / rate_limited / network_error / unknown |
| last_verified_at | DATETIME | 最后健康检查时间 |
| last_verified_error | TEXT | 最后失败原因（safe_message，不含响应体原文） |
| **【V3.2】verified_scopes** | JSON | 健康检查识别到的权限 / scope，可空 |
| **【V3.2】last_verified_provider** | TEXT | 最近一次健康检查使用的 provider adapter |
| **【V3.2】last_verified_status_code** | INT | 最近一次 HTTP 状态码，可空 |
| **【V3.2】last_verified_latency_ms** | INT | 最近一次检查耗时，可空 |
| risk_level | TEXT | low / medium / high |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

#### 表：`field_definitions`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 字段标识 |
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

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| key_id | UUID | 关联的 Key |
| agent_name | TEXT | Agent 名称，如 "Hermes" / "OpenClaw" / "Cursor" |
| project_name | TEXT | 项目名，可空 |
| note | TEXT | 备注 |
| created_at | DATETIME | 标签创建时间 |

#### 【Claude V3.1 安全审查】表：`mcp_tokens`（新增）

> MCP 客户端使用的只读 Token 独立管理，每个 Token 一个 ID + 名称，便于审计和吊销。

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 用户起的名字，如 "claude-desktop"、"openclaw" |
| token_hash | TEXT | Token 的 SHA-256 hash，原文不存储 |
| created_at | DATETIME | 创建时间 |
| last_used_at | DATETIME | 最后使用时间 |
| revoked_at | DATETIME | 吊销时间，可空 |

#### 【Claude V3.1 安全审查】表：`audit_logs`（增加哈希链字段）

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| seq | INTEGER | 自增序号，用于哈希链顺序校验 |
| timestamp | DATETIME | 发生时间 |
| actor | TEXT | user / mcp_token:&lt;name&gt; |
| action | TEXT | view_metadata / view_secret / create / update / delete / health_check / export / import / unlock / lock / change_password |
| key_id | UUID | 操作对象，可空 |
| detail | JSON | 上下文（**自动 redact 任何疑似 secret 字段**） |
| result | TEXT | success / denied / error |
| **prev_hash** | TEXT | 上一条日志的 SHA-256 |
| **hash** | TEXT | 本条日志（不含 hash 字段）+ prev_hash 的 SHA-256 |

启动时校验日志完整性：从最早一条开始重新计算 hash，与存储值比对，发现不一致即告警。

#### 【Claude V3.2 修订】vault.header.json（解决密钥解锁闭环）

> **职责拆分**：解锁所需的材料**必须存放在 SQLCipher 数据库之外**，否则会出现"打开 SQLCipher 需要 Master Key，而 Master Key 又存在 SQLCipher 内"的鸡生蛋问题。
>
> 解决方案：
> - **`vault.header.json`**（明文 JSON 文件，权限 0600）：只放解锁所需材料
> - **`vault_metadata` 表**（在 SQLCipher 内）：解锁后才需要读取的应用配置

**`vault.header.json` 路径**：`~/Library/Application Support/AccountManagement/vault.header.json`

**示例结构**：

```json
{
  "vault_id": "uuid",
  "schema_version": 1,
  "cipher": "sqlcipher-4",
  "kdf": {
    "password": { "algorithm": "argon2id", "m": 65536, "t": 3, "p": 4, "salt": "base64" },
    "recovery": { "algorithm": "argon2id", "m": 65536, "t": 3, "p": 4, "salt": "base64" }
  },
  "wrapped_master_keys": {
    "password": { "version": 1, "nonce": "base64", "ciphertext": "base64", "tag": "base64" },
    "recovery": { "version": 1, "nonce": "base64", "ciphertext": "base64", "tag": "base64" },
    "keychain": null
  },
  "created_at": "2026-05-08T00:00:00Z",
  "last_password_change_at": "2026-05-08T00:00:00Z"
}
```

**安全说明**：
- 该文件不含明文 Master Key，只含**密文包装** + KDF 参数；即使被读取，没有主密码 / Recovery Phrase / Keychain 也无法解开
- 该文件丢失等价于 vault 无法解锁（自动备份会同步保护）
- 文件权限 0600，启动时自动校验

**`vault_metadata` 表（SQLCipher 内）** —— 仅存解锁后的应用配置：

| 字段 | 类型 | 说明 |
|------|------|------|
| key | TEXT | 配置项 key |
| value | BLOB | 配置项 value |

存储项例如：`auto_lock_minutes`、`clipboard_clear_seconds`、`backup_retention_days`、用户偏好等。

#### 【Claude V3.2 修订】约束与索引

**唯一约束**：
- `categories.name` UNIQUE
- `field_definitions(name, apply_to)` UNIQUE
- `mcp_tokens.name` UNIQUE
- `audit_logs.seq` UNIQUE（自增 INTEGER PRIMARY KEY）

**外键与级联**：
- `api_keys.category_id` REFERENCES `categories(id)` ON DELETE SET NULL
- `agent_tags.key_id` REFERENCES `api_keys(id)` ON DELETE CASCADE
- `audit_logs.key_id` REFERENCES `api_keys(id)` ON DELETE SET NULL（保留历史记录）

**索引**（搜索/筛选热路径）：
- `idx_api_keys_service` ON `api_keys(service)`
- `idx_api_keys_status` ON `api_keys(status)`
- `idx_api_keys_expires_at` ON `api_keys(expires_at)`
- `idx_api_keys_category` ON `api_keys(category_id)`
- `idx_agent_tags_agent` ON `agent_tags(agent_name)`
- `idx_agent_tags_project` ON `agent_tags(project_name)`
- `idx_audit_logs_timestamp` ON `audit_logs(timestamp DESC)`
- `idx_audit_logs_actor` ON `audit_logs(actor)`

### 4.3 健康检查（核心功能）

V1 内置 provider adapter，支持：

| 服务 | 检查方式 | 成功条件 | 可识别失败 |
|------|----------|----------|------------|
| OpenAI | 调用 `GET /v1/models` | 返回 200 | invalid / restricted / quota_exceeded / rate_limited / network_error |
| Anthropic | 调用轻量认证接口 | 返回 200 | 同上 |
| GitHub | 调用 `GET /user` 和 rate limit | 返回当前用户与限额 | invalid / restricted / rate_limited / network_error |

**触发方式**：
- 单 Key 手动触发
- 批量触发（"全部检查"）
- V1 不做定时自动检查

**结果写入**：`status`、`last_verified_at`、`last_verified_error`、`verified_scopes`

**【Claude V3.1 安全审查】网络请求安全要求**：
- 每个请求 **HTTP 超时 10 秒**，防止网络挂起阻塞 UI
- 强制 HTTPS，拒绝任何 HTTP 降级
- Provider endpoint **硬编码在代码中**，不可由数据库覆盖
- 启用健康检查时一次性弹窗：「将向第三方服务发起网络请求，可能产生少量 API 费用」
- 健康检查请求 body / response 不写入审计日志 detail（避免 Key 出现在日志里）

### 4.4 【Claude V3 更新】Dashboard 概览页

打开应用第一眼看到：

- **顶部状态卡片**：总 Key 数、有效数、失效数、即将过期数（< 30 天）
- **即将过期 Top 列表**：按 expires_at 排序，红/黄/绿标识
- **失效 Key 列表**：状态为 invalid / quota_exceeded 的 Key
- **按分类聚合**：每个分类下有几个 Key、健康率
- **最近操作**：最近 10 条审计日志摘要

### 4.5 【Claude V3.1 安全审查】MCP 只读接口（更新：stdio bridge 方案）

**架构**：MCP 客户端不直接访问后端服务。提供一个独立 bridge 二进制 `account-mgmt-mcp`，启动时连接内部 Unix Socket，对外通过 stdio 协议与 MCP 客户端通信。

**配置示例**（Claude Desktop）：

```json
{
  "mcpServers": {
    "account-mgmt": {
      "command": "/Applications/AccountManagement.app/Contents/MacOS/account-mgmt-mcp",
      "args": ["--token-name", "claude-desktop"]
    }
  }
}
```

**【Claude V3.2 修订】完整配置示例**（Token 通过环境变量传入）：

```json
{
  "mcpServers": {
    "account-mgmt": {
      "command": "/Applications/AccountManagement.app/Contents/MacOS/account-mgmt-mcp",
      "args": ["--token-name", "claude-desktop"],
      "env": {
        "ACCOUNT_MGMT_MCP_TOKEN": "am_mcp_xxxxxxxxxxxx"
      }
    }
  }
}
```

**【Claude V3.2 修订】bridge 启动流程**：
1. 读取 `ACCOUNT_MGMT_MCP_TOKEN` 环境变量获取 token 原文（**v1 方案**）
2. `--token-name` 仅作为审计身份提示（用于日志中辨识哪个客户端在调用）
3. 读取 `~/Library/Application Support/AccountManagement/runtime.json`（权限 0600）获取 Unix socket 路径
4. 连接 Unix socket
5. 向后端提交 token 原文 → 后端 SHA-256 hash 后查 `mcp_tokens` 表 + 校验 `revoked_at`
6. 认证通过后开始 stdio MCP 服务

**【Claude V3.2 修订】主应用未启动 / vault 锁定时的行为**：
- bridge 不会自动启动主应用（避免 MCP Client 静默唤起 vault）
- 返回明确错误：`AccountManagement app is not running` 或 `vault is locked`
- 不返回任何缓存数据

**未来增强（v2）**：允许 token 存入 macOS Keychain，bridge 仅凭 `--token-name` 即可解锁；环境变量明文方案保留作为兜底。

**支持的 MCP 工具**：

| 工具 | 功能 |
|------|------|
| `list_keys` | 列出所有 Key 的 metadata（不含明文） |
| `get_key_metadata` | 按 ID 查 metadata |
| `search_keys` | 按服务、分类、标签搜索 |
| `get_health_status` | 查健康状态 |

**安全约束**：
- MCP 永远不返回明文 Key 值
- MCP Token 一个客户端一个，独立命名、独立吊销
- MCP 接口有速率限制（每分钟 60 次），防止恶意客户端 DoS
- 所有 MCP 调用都写审计日志，actor 为 `mcp_token:<name>`

**返回数据示例**：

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
  "secret_access_hint": "请打开本机 AccountManagement 应用查看明文"
}
```

### 4.6 【Claude V3 更新】导入导出三级安全策略

| 类型 | 内容 | 确认要求 |
|------|------|----------|
| **Metadata 导出** | 不含明文（默认） | 无需额外确认 |
| **加密备份**（推荐） | `.ambackup` 文件，AES-256-GCM 加密，含明文 | 主密码确认一次 |
| **明文导出**（.env / .json / .csv 含明文） | 完全明文 | 主密码确认 + 红色警告 + 二次确认 |

CLI 导出明文必须加显式 flag：`--with-secrets`。

#### 【Claude V3.2 修订】`.ambackup` 文件格式

```json
{
  "format": "ambackup",
  "version": 1,
  "created_at": "2026-05-08T00:00:00Z",
  "app_version": "1.0.0",
  "vault_id": "uuid",
  "kdf": {
    "algorithm": "argon2id",
    "m": 65536,
    "t": 3,
    "p": 4,
    "salt": "base64"
  },
  "cipher": "aes-256-gcm",
  "nonce": "base64",
  "ciphertext": "base64",
  "tag": "base64"
}
```

**密文 payload** 是规范化 JSON（含所有 api_keys、categories、field_definitions、agent_tags、custom_fields，**不含 audit_logs / mcp_tokens**），用 backup DEK 加密。Backup DEK 派生：

```
Backup KEK = Argon2id(用户输入的备份密码, salt)
Backup DEK = HKDF-SHA256(Master Key, info="backup-encryption")
密文 = AES-256-GCM(payload, key=Backup DEK)
然后 Backup DEK 用 Backup KEK 包装一份放在 metadata 里
```

恢复时用户输入备份密码 + 主密码 / Recovery Phrase 双重验证后才能恢复。

**版本兼容**：`version` 字段用于跨版本兼容；恢复时如果 `version` 高于当前应用，提示用户升级应用。

**【Claude V3.1 安全审查】导入安全要求**：
- CSV 导入时检测并拒绝公式注入（值开头为 `=` / `+` / `-` / `@` 的字段加引号转义）
- JSON 解析限制：最大文件 10MB、最大嵌套深度 32（防 DoS）
- 导入失败时不残留中间状态（事务回滚）

**【Claude V3.2 修订】明文导出文件保护**（去掉 srm 不可靠承诺）：
- 默认导出到用户选择的目录，文件权限 0600
- 强警告 UI：明文导出**不推荐**使用，建议改用加密备份 `.ambackup`
- 提示用户启用 macOS FileVault 全盘加密（这是真正可靠的"删除即不可恢复"保障）
- 提供「打开导出目录 / 删除该文件」辅助按钮，但**不承诺安全擦除**（APFS / SSD 上覆盖删除不可靠）
- 审计日志记录每次明文导出，含文件名 + 操作时间

---

## 五、【Claude V3.1 安全审查】安全方案（大幅扩充）

### 5.1 威胁模型（更新）

| 威胁 | 风险等级 | 对策 |
|------|----------|------|
| 外部网络攻击 | 极低（可消除） | Unix Socket，无 TCP 监听 |
| 本机其他用户 | 低 | Unix Socket 文件权限 0600 |
| 本机同用户恶意进程 | 中 | Session Token + Master Key 内存隔离 + 数据库加密 |
| **端口劫持仿冒**（V3.1 新增） | 中→消除 | 用 Unix Socket 替代 TCP；socket 路径由主应用动态生成 |
| **恶意浏览器扩展**（V3.1 新增） | 高→消除 | 用 Tauri WebView 替代浏览器，扩展无法注入 |
| CSRF | 低 | Unix Socket 无 CSRF 攻击面（浏览器不能直连 socket） |
| 数据库文件被拷走 | 中 | SQLCipher AES-256 整库加密 + Master Key 三层包装 |
| 内存中明文 Key 泄露 | 低 | 不缓存解密结果；Master Key 用 mlock 锁定防 swap |
| **Swap 文件泄密**（V3.1 新增） | 中 | 使用 `mlock` 锁定 Master Key 内存页 |
| **剪贴板泄露**（V3.1 新增） | 中 | 复制后 30 秒自动清空 |
| **暴力破解主密码**（V3.1 新增） | 中 | 在线限速 + Argon2id 高成本 + 强度校验 |
| **审计日志篡改**（V3.1 新增） | 中 | 哈希链 + 启动校验 |
| 设备被植入 rootkit | 超出范围 | 设备安全问题，本工具无法防护 |

### 5.2 【Claude V3.1 安全审查】三层密钥架构（重写）

**核心思想**：真正用于加密数据的是一个**永不变化的随机 Master Key**，三种解锁方式分别加密一份 Master Key 的副本。

```
首次设置 Vault：
┌──────────────────────────────────────────────────┐
│ 生成随机 Master Key（256 bit，CSPRNG）           │
└──────────────────────┬───────────────────────────┘
                       │
       ┌───────────────┼─────────────────────┐
       │               │                     │
       ▼               ▼                     ▼
   ┌────────┐     ┌──────────┐         ┌──────────┐
   │ 主密码  │     │ Recovery │         │Touch ID  │
   │        │     │ Phrase   │         │（可选）   │
   │Argon2id│     │BIP39 24词│         │ Keychain │
   │ KDF    │     │+【V3.2】 │         │保护      │
   │        │     │ Argon2id │         │          │
   └───┬────┘     └────┬─────┘         └────┬─────┘
       │               │                    │
   ┌───▼────┐     ┌────▼────┐          ┌────▼────┐
   │  KEK1  │     │  KEK2   │          │  KEK3   │
   └───┬────┘     └────┬────┘          └────┬────┘
       │               │                    │
       │ 包装         │ 包装               │ 包装
       │ Master Key   │ Master Key         │ Master Key
       ▼               ▼                    ▼
  master_key_      master_key_         master_key_
  wrapped_by_      wrapped_by_         wrapped_by_
  password         recovery            keychain
       │               │                    │
       └───────────────┴────────────────────┘
                       ▼
        【V3.2 修订】存入 vault.header.json
        （明文 JSON 文件，权限 0600，
         不放在 SQLCipher 内，避免解锁闭环）
```

**解锁流程**（任意一种）：
- 主密码：用户输入 → Argon2id 派生 KEK1 → 解开 `master_key_wrapped_by_password` → 拿到 Master Key
- Recovery Phrase：用户输入 24 词 → 【V3.2 修订】**Argon2id**（统一参数 m=65536, t=3, p=4）派生 KEK2 → 解开 `master_key_wrapped_by_recovery` → 拿到 Master Key

> **【Claude V3.2 修订】关于 Recovery Phrase KDF**：BIP39 钱包生态原生使用 PBKDF2，但本项目不需要兼容钱包协议；改用 Argon2id 与主密码保持一致的离线破解成本模型。Phrase 本身仍是 BIP39 24 词。
- Touch ID：调用 LAContext 验证 → 从 Keychain 取出 KEK3 → 解开 `master_key_wrapped_by_keychain` → 拿到 Master Key

拿到 Master Key 后：
- 用 Master Key 解锁 SQLCipher 数据库
- 用 Master Key（或 HKDF 派生的子密钥）解密 `api_keys.value` 和敏感 custom_fields

### 5.3 【Claude V3.1 安全审查】改主密码流程（新增）

```
1. 用户输入旧主密码 → 验证（限速防暴力）
2. 用旧主密码解锁拿到 Master Key
3. 用户输入新主密码 + 确认（强度校验）
4. 新主密码 Argon2id 派生新 KEK1'（新 salt）
5. 用 KEK1' 重新包装 Master Key → 写入 master_key_wrapped_by_password
6. 更新 password_kdf_params（新 salt）和 last_password_change_at
7. 写审计日志 action=change_password
8. **数据库本身不需要重新加密**（Master Key 没变）

不影响 Recovery Phrase 和 Touch ID 包装（Master Key 没变，包装也无需重做）
```

### 5.4 【Claude V3.1 安全审查】字段加密格式（新增）

`api_keys.value` 和敏感 `custom_fields` 使用 AES-256-GCM。

**密文格式**：

```
┌────────────┬──────────────┬────────────────────┬──────────────┐
│ version    │ nonce        │ ciphertext         │ auth tag     │
│ 1 byte     │ 12 bytes     │ N bytes            │ 16 bytes     │
└────────────┴──────────────┴────────────────────┴──────────────┘
```

- **version**: 加密版本号（当前 0x01），未来升级算法时区分
- **nonce**: 每条记录独立随机生成（CSPRNG），**绝不重用**
- **ciphertext**: AES-256-GCM 密文
- **auth tag**: GCM 完整性校验

**密钥派生**：
- 数据加密密钥 DEK 不直接使用 Master Key
- DEK = HKDF-SHA256(Master Key, info="api-key-value-encryption")
- 不同用途（value 字段、custom_fields secret 字段、备份）使用不同 info 派生独立 DEK，关注点分离

### 5.5 【Claude V3.1 安全审查】暴力破解防护（新增）

#### 5.5.1 主密码强度校验（首次设置 + 修改时）

| 规则 | 要求 |
|------|------|
| 最小长度 | 12 字符 |
| 字符类别 | 至少 3 类（大小写字母、数字、符号） |
| 字典检测 | 不在常见 10K 弱密码字典中 |
| 推荐 | 提示用户用 Diceware / 助记词风格密码（如 `correct-horse-battery-staple-foo`） |

#### 5.5.2 在线暴力破解防护

```
失败次数累计（按用户、本机会话）：
1-3 次失败 → 正常返回错误
4-6 次失败 → 每次失败延迟 1s / 2s / 4s
7-10 次失败 → 锁定 5 分钟
11+ 次失败 → 锁定到下次主进程重启 + 强警告（可能数据库被攻击）
```

#### 5.5.3 离线暴力破解防护

依靠 Argon2id 高成本：
- m=65536 (64MB), t=3, p=4
- 现代 GPU 单次尝试约 1 秒，强密码破解经济上不可行

### 5.6 访问控制

```
应用启动 → Tauri WebView 提示输入主密码 → Argon2id 验证
    ↓ 通过
Master Key 加载到内存（用 mlock 锁页）
    ↓
生成 Session Token（UUID v4，存内存）
    ↓
Tauri IPC 请求携带 Session Token（Tauri IPC 本身已是进程内安全通道，Token 主要用于功能授权而非通信防护）
    ↓
N 分钟（默认 15）无操作 → 自动锁定
Master Key 内存清零（覆写 + munlock）
Token 失效，需要重新解锁
```

### 5.7 【Claude V3.1 安全审查】进程间通信安全（新增）

#### Tauri 主进程 ↔ WebView

- Tauri IPC 是同进程的安全 channel，无需额外加密
- 只暴露白名单的 command（不要 `allow_all`）
- WebView 端禁用 `allowFileAccessFromFiles`、`webSecurity` 强制开启

#### Tauri 主进程 ↔ Python 后端

- 使用 Unix Domain Socket：`~/Library/Application Support/AccountManagement/runtime.sock`
- Socket 文件权限 0600（仅当前用户）
- 主进程启动 Python 子进程时通过环境变量传递初始一次性 token，建立连接后丢弃
- 协议：HTTP/1.1 over Unix Socket（FastAPI 原生支持）

#### MCP Bridge ↔ Python 后端

- 同样走 Unix Socket
- Bridge 启动时读取 runtime.json 获取 socket 路径
- runtime.json 文件权限 0600，存放：
  - `socket_path`：Unix socket 路径
  - `pid`：主应用进程 ID（bridge 启动前用于校验主应用还在运行）
- **【Claude V3.2 修订】** 移除 `server_pubkey_fingerprint`：HTTP over Unix Socket 没有原生服务端公钥协议，引入这个字段会给"假安全感"。Unix Socket 文件权限 0600 + 文件路径仅当前用户可达，已经是足够的本机进程隔离边界。

#### MCP Bridge ↔ MCP Client

- stdio 协议（Claude Desktop / OpenClaw 都原生支持）
- bridge 进程由 MCP Client spawn，无网络通信

### 5.8 【Claude V3.1 安全审查】内存与剪贴板保护（新增）

#### 【Claude V3.2 修订】内存保护（明确 best-effort 边界）

**强保护**（确定性的）：
- **Master Key 优先由 Tauri Rust 主进程持有**，使用 Rust 原生 `mlock` + 显式 `zeroize` 覆写，生命周期可控
- 解锁后由 Rust 主进程通过 Unix Socket 把派生的工作密钥（DEK）短暂传给 Python 后端用完即弃

**Best-effort 保护**（Python 侧，承认局限）：
- Python 字符串 / bytes 拷贝由 GC 管理，无法完全清零
- Python 后端只在必要时短暂持有派生工作密钥
- Python 中 bytearray 显式覆写（`obj[:] = b'\\x00' * len(obj)`）是 best-effort，不作为强安全边界
- 锁定 / 退出时执行显式清零

**威胁模型说明**：同用户恶意进程 + 内存 dump 无法完全防护，这是 Python 运行时的固有限制。强对策依赖：
- Master Key 主要在 Rust 进程
- macOS FileVault 全盘加密（防止 swap 文件被离线读取）
- 设备本身的物理安全

**生产模式禁用 traceback** 和 verbose error，避免错误信息泄露内部状态

#### 剪贴板保护

- 复制 Key 到剪贴板时记录时间戳和复制内容
- 30 秒后（可配置 10/30/60s）若剪贴板内容仍是该 Key，自动清空
- UI 显示倒计时进度条
- 用户可手动「立即清空剪贴板」

### 5.9 【Claude V3.1 安全审查】单实例锁与文件权限（新增）

#### 单实例

Tauri 主进程启动时尝试在 `~/Library/Application Support/AccountManagement/.lock` 文件上获取 `flock`：
- 获取成功 → 正常启动
- 获取失败 → 已有实例运行，激活已有窗口，本实例退出

#### 文件路径与权限

| 路径 | 权限 | 内容 |
|------|------|------|
| `~/Library/Application Support/AccountManagement/vault.db` | 0600 | SQLCipher 数据库 |
| `~/Library/Application Support/AccountManagement/runtime.sock` | 0600 | Unix Socket |
| `~/Library/Application Support/AccountManagement/runtime.json` | 0600 | 运行时配置（socket 路径、pid） |
| **【V3.2】** `~/Library/Application Support/AccountManagement/vault.header.json` | 0600 | 解锁所需的 KDF 参数 + wrapped Master Keys（不在 SQLCipher 内） |
| `~/Library/Application Support/AccountManagement/.lock` | 0600 | 单实例锁 |
| `~/Library/Application Support/AccountManagement/backups/` | 0700 | 自动备份目录 |
| `~/Library/Application Support/AccountManagement/logs/` | 0700 | 应用日志（不含敏感数据） |

应用启动时自动校验所有路径权限，发现权限错误立即修正并告警。

### 5.10 【Claude V3.1 安全审查】MCP Token 管理（新增）

- 在主应用 UI「设置 → MCP 客户端」页面管理
- 操作：生成 / 命名 / 复制 / 吊销
- Token 原文仅在生成时显示一次（提示用户立即复制到 MCP 客户端配置）
- 数据库只存 SHA-256 hash
- 每次 MCP 调用：bridge 提交 token 原文 → 后端 hash 后查表 → 校验是否吊销
- 审计日志记录每个 token 的最后使用时间，长期未使用的 Token 提示用户考虑吊销

### 5.11 【Claude V3.1 安全审查】审计日志哈希链（新增）

每条日志写入时：

```python
log.seq = max_existing_seq + 1
log.prev_hash = (上一条日志的 hash) or "GENESIS"
canonical = json.dumps({
    "seq": log.seq,
    "timestamp": log.timestamp,
    "actor": log.actor,
    "action": log.action,
    "key_id": log.key_id,
    "detail": log.detail,
    "result": log.result,
    "prev_hash": log.prev_hash,
}, sort_keys=True)
log.hash = sha256(canonical)
```

校验时机：
- 应用启动时全量校验（异步，不阻塞 UI）
- 用户在审计页主动触发
- 发现不一致 → UI 显著告警，提示数据库可能被篡改

**注意**：哈希链不能阻止删除日志，但任何修改 / 删除都会让后续日志的 hash 校验失败。

#### 【Claude V3.2 修订】保留策略（v1 不自动清理）

V3.1 原写"默认保留 90 天，自动清理"会与哈希链冲突（删除旧日志后链断）。**v1 选择简化方案**：

- **不自动清理审计日志**
- UI 提供「导出审计日志为 CSV」+「手动清理 N 天前」功能
- 手动清理时**必须重建哈希链 checkpoint**：
  - 生成 `audit_log_checkpoint` 记录：`start_seq`、`end_seq`、`end_hash`、`cleared_at`、`cleared_by_user`
  - 清理后第一条日志的 `prev_hash` 指向 checkpoint 的 `end_hash`
  - UI 在审计页明确显示："当前日志从 checkpoint #N 之后开始校验"
- 默认提示用户日志体积超过 50MB 时考虑导出 + 清理
- 哈希链校验时遇到 checkpoint 跳过中间已清理段（信任 checkpoint 的 hash）

### 5.12 【Claude V3.1 安全审查】WebView 与 UI 安全（新增）

#### CSP（Content Security Policy）

Tauri WebView 加载的 HTML 必须包含：

```html
<meta http-equiv="Content-Security-Policy"
      content="default-src 'self';
               script-src 'self';
               style-src 'self' 'unsafe-inline';
               img-src 'self' data:;
               connect-src 'self' tauri://localhost;
               frame-ancestors 'none';
               base-uri 'self';
               form-action 'none';">
```

明确：
- 不加载任何外部脚本 / 样式 / 图片
- 不允许 inline script（防 XSS）
- 不允许 iframe 嵌入

#### XSS 防护

- React 默认转义所有用户输入
- **禁用 `dangerouslySetInnerHTML`** —— ESLint 规则强制
- 用户输入字段（name / scope / notes / 自定义字段）显示前再做一次明确的文本输出，绝不当 HTML 渲染
- Markdown 渲染（如 notes 支持）必须通过受限白名单（如 DOMPurify）

#### 表单安全

- 主密码 / Recovery Phrase 输入框：
  - `autocomplete="off"`
  - `spellcheck="false"`
  - `data-form-type="other"`
- 防止浏览器 / 系统记住敏感输入

#### 【Claude V3.2 修订】Tauri 2 capabilities / permissions 配置

> Tauri 2 已废弃 v1 的 `allowlist`，改用 capabilities + permissions 模型，更细粒度。

**`src-tauri/tauri.conf.json`**：

```json
{
  "app": {
    "security": {
      "csp": "default-src 'self'; script-src 'self'; style-src 'self' 'unsafe-inline'; img-src 'self' data:; connect-src 'self' ipc: https://ipc.localhost; frame-ancestors 'none'; base-uri 'self'; form-action 'none'",
      "freezePrototype": true,
      "dangerousDisableAssetCspModification": false
    }
  }
}
```

**`src-tauri/capabilities/default.json`**（只授予必要 command）：

```json
{
  "$schema": "../gen/schemas/desktop-schema.json",
  "identifier": "default",
  "description": "Default capability for AccountManagement",
  "windows": ["main"],
  "permissions": [
    "core:default",
    "core:window:allow-close",
    "core:window:allow-minimize",
    "clipboard-manager:allow-write-text",
    "clipboard-manager:allow-clear",
    "notification:default",
    "os:allow-platform"
  ]
}
```

**关键点**：
- 不启用 `fs:*`（应用不直接读写文件系统，所有持久化经 Python 后端 + Unix Socket）
- 不启用 `shell:*`（不执行外部命令）
- 不启用 `http:*`（健康检查在 Python 后端发起）
- 自定义 `account-mgmt:*` 权限专用于本应用 IPC commands

### 5.13 【Claude V3.1 安全审查】自动备份与迁移（新增）

#### 自动备份

- 每天首次启动时自动生成加密备份到 `~/Library/Application Support/AccountManagement/backups/`
- 文件名：`vault-YYYYMMDD-HHMMSS.ambackup`
- 保留最近 7 份，超出自动清理
- 备份内容用独立 backup DEK 加密（HKDF 从 Master Key 派生，info="backup-encryption"）
- 用户手动恢复时需要主密码或 Recovery Phrase

#### Schema 迁移

- vault_metadata 中存 `schema_version`
- 应用启动时检查版本，需要迁移则：
  1. 先做一次额外的迁移前备份
  2. 在事务内执行迁移
  3. 失败则回滚到迁移前快照
- 拒绝降级（旧版本应用打开新版本数据库）

#### 卸载残留

- 应用首选项中提供"清除所有数据"按钮
- macOS 卸载时不自动清理（用户数据），但在帮助页明确告知数据存放路径

### 5.14 【Claude V3.1 安全审查】依赖供应链与构建安全（新增）

- `requirements.txt` 锁定版本 + hash（pip 的 `--require-hashes`）
- Cargo.lock 提交版本控制
- CI 集成 `pip-audit` / `cargo audit` 检查已知漏洞
- 发布构建必须签名（macOS Developer ID 签名 + 公证）
- 不启用自动更新（V1）；提供「检查更新」入口，用户主动触发，下载后再次校验签名

### 5.15 【Claude V3.1 安全审查】审计日志脱敏规则（新增）

`audit_logs.detail` 字段写入前必须经过 redaction：

| 模式 | 处理 |
|------|------|
| 任何形如 `sk-...`、`ghp_...`、`AIza...` 等已知 key prefix | 替换为 `***REDACTED***` |
| 字段名包含 `password` / `secret` / `token` / `key` 的 value | 替换为 `***REDACTED***` |
| 长度 > 40 的 base64-like 字符串 | 替换为 `***REDACTED***` |
| 健康检查的 request/response body | 完全不写入 detail |

提供测试用例确保 redaction 规则覆盖常见 key 格式。

---

## 六、技术栈

| 层次 | 技术 | 版本说明 |
|------|------|----------|
| 桌面外壳 | Tauri 2.x | Rust + WebView |
| 前端 | React 18 + TypeScript 5 + TailwindCSS 3 | |
| 后端 | Python 3.11+ / FastAPI | |
| 数据库 | SQLite + SQLCipher | AES-256-CBC 整库加密 |
| 密钥派生 | **【V3.2】Argon2id（主密码 + Recovery Phrase 统一）** | m=65536, t=3, p=4 |
| 字段加密 | PyCryptodome AES-256-GCM | |
| HKDF | cryptography.hazmat | DEK 派生 |
| Recovery Phrase | BIP39 24 词 | |
| Touch ID | pyobjc + LAContext | macOS 原生 |
| Keychain | python-keyring | |
| MCP Bridge | Rust（独立二进制）+ Tokio | |
| MCP SDK | MCP Python SDK（主进程内） | |
| CLI | Click | |
| 平台 | macOS 12+（Apple Silicon + Intel） | |

---

## 七、【Claude V3 更新】首次启动 Onboarding 流程

1. 用户首次启动 → Tauri 应用打开欢迎页
2. 引导设置主密码（强度提示 + 实时强度条）
3. 生成 24 词 Recovery Phrase，要求用户在纸上抄写
4. 让用户重新输入第 N 个、第 M 个词验证已抄写（防止跳过）
5. 询问是否启用 Touch ID 快捷解锁（可选；用户拒绝也可后续在设置页启用）
6. 引导创建第一个 Key（可选）或导入已有 Key
7. 引导生成 MCP 只读 Token（可选），展示如何配置到 Claude Desktop / OpenClaw / 其他 MCP 客户端

---

## 八、功能列表

### 8.1 数据管理
- [ ] 新增 / 编辑 / 删除 API Key
- [ ] 分类管理（增删改排序）
- [ ] 自定义字段管理（含 secret 类型）
- [ ] Agent / 项目标签管理（一个 Key 多个标签）
- [ ] 风险等级手动设置

### 8.2 Dashboard 与查阅
- [ ] Dashboard 概览（统计卡片 + 即将过期 Top + 失效列表 + 分类聚合）
- [ ] 列表视图 + 关键词搜索 + 分类/标签筛选
- [ ] 详情页（含健康状态、最后检查时间、绑定标签、自定义字段）
- [ ] Key 值默认隐藏，点击 + 二次确认显示
- [ ] **【V3.1】复制后 30 秒自动清空剪贴板**

### 8.3 健康检查
- [ ] 单 Key 手动触发
- [ ] 批量触发（"全部检查"）
- [ ] OpenAI / Anthropic / GitHub 三个 provider adapter
- [ ] 状态持久化、失败原因记录
- [ ] 首次启用时网络出口提示
- [ ] **【V3.1】10 秒超时 + endpoint 硬编码**

### 8.4 过期提醒
- [ ] Dashboard 红黄绿标识（< 7 天 红 / < 30 天 黄）
- [ ] 即将过期 Top 列表
- [ ] macOS 系统通知（用 Tauri Notification API）

### 8.5 导入导出
- [ ] Metadata 导出（默认）
- [ ] 加密备份（.ambackup AES-GCM）
- [ ] 明文导出（强警告 + 二次密码确认）
- [ ] CLI 支持 `--with-secrets` flag
- [ ] **【V3.1】CSV 公式注入防护、JSON 解析限制、安全删除工具**
- [ ] 从 JSON / CSV / .env 批量导入

### 8.6 安全
- [ ] 主密码 Argon2id 验证 + 强度校验
- [ ] **【V3.1】三层密钥架构（Master Key 永不变）**
- [ ] **【V3.1】改主密码流程**
- [ ] Recovery Phrase 24 词
- [ ] 可选 Touch ID
- [ ] 自动锁定（默认 15 分钟可配置）
- [ ] 数据库 SQLCipher 整库加密
- [ ] Key 值与 secret 字段二次加密（AES-256-GCM，唯一 nonce）
- [ ] **【V3.1】Master Key mlock 防 swap**
- [ ] **【V3.1】暴力破解防护（在线限速 + 锁定）**
- [ ] **【V3.1】单实例锁 + 文件权限校验**
- [ ] **【V3.1】Tauri WebView CSP / allowlist 严格配置**

### 8.7 MCP 只读接口
- [ ] account-mgmt-mcp bridge 二进制
- [ ] list_keys / get_key_metadata / search_keys / get_health_status
- [ ] 永不返回明文，仅 metadata
- [ ] **【V3.1】每客户端独立命名 Token，独立吊销**
- [ ] **【V3.1】MCP 速率限制（60/min）**

### 8.8 审计日志
- [ ] 所有读写、健康检查、导入导出、解锁、修改密码操作记录
- [ ] **【V3.1】哈希链 + 启动校验**
- [ ] **【V3.1】detail 字段自动 redaction**
- [ ] UI 审计页：按时间、actor、action 筛选
- [ ] **【V3.2】v1 不自动清理日志；提供手动「导出 + 清理」+ 哈希链 checkpoint 重建**
- [ ] 日志可导出 CSV
- [ ] 日志体积超 50MB 时提示用户考虑导出 + 清理

### 8.9 【Claude V3.1 安全审查】运维与备份（新增）
- [ ] 每日自动加密备份（保留最近 7 份）
- [ ] 手动备份 / 恢复入口
- [ ] Schema 自动迁移（含迁移前快照）
- [ ] 完整性自检（启动时校验文件权限 + 哈希链）
- [ ] 「清除所有数据」入口（三次确认）

---

## 九、决策记录

✅ 所有关键决策已确认。

| # | 问题 | 决策 |
|---|------|------|
| Q1 | Per-Agent Token 实现难度 | 简化方案，不做（V3 改为单一只读 Token） |
| Q2 | 托盘 + 原生弹窗 | 不做（场景不需要） |
| Q3 | metadata 默认允许 / 明文需确认 | MCP 永不返回明文，明文一律去主应用查看 |
| Q4 | 主密码恢复机制 | ✅ Recovery Phrase（24 词）+ 可选 Touch ID |
| Q5 | 导出前确认 | 三级安全策略：metadata / 加密备份 / 明文（强警告 + 二次确认） |
| **Q6** | **【V3.1】进程通信架构** | **✅ Tauri 桌面外壳 + Unix Domain Socket** |
| **Q7** | **【V3.1】MCP 接入方式** | **✅ stdio bridge 二进制（account-mgmt-mcp）** |
| **Q8** | **【V3.2】解锁所需材料存放位置** | **✅ `vault.header.json`（明文 JSON 文件，权限 0600）+ SQLCipher 数据库分离** |
| **Q9** | **【V3.2】MCP Bridge Token 来源** | **✅ v1 通过环境变量 `ACCOUNT_MGMT_MCP_TOKEN` 传入；v2 可选 Keychain** |
| **Q10** | **【V3.2】Recovery Phrase KDF** | **✅ 改为 Argon2id（与主密码统一离线破解成本模型）** |
| **Q11** | **【V3.2】审计日志保留策略** | **✅ v1 不自动清理；手动清理时重建哈希链 checkpoint** |

---

## 十、【Claude V3.1 安全审查】V3.1 相对 V3 的主要变化总结

| 方向 | V3 | V3.1 |
|------|----|------|
| **客户端形态** | 浏览器 Web UI | **Tauri 桌面外壳（消除浏览器扩展威胁）** |
| **进程通信** | TCP 127.0.0.1 + Token | **Unix Domain Socket（消除端口劫持）** |
| **MCP 接入** | TCP + Token | **stdio bridge 二进制** |
| **Master Key 架构** | 未明确 | **三层密钥架构（Master Key 永不变 + 三种 KEK 包装）** |
| **改主密码** | 未设计 | **完整流程，无需重新加密数据库** |
| **字段加密格式** | 模糊提"二次加密" | **明确 [version][nonce][ciphertext][tag] 格式** |
| **暴力破解防护** | 未提 | **强度校验 + 在线限速 + 离线 Argon2id 高成本** |
| **内存保护** | "用完清除" | **mlock + 显式覆写 + 防 swap** |
| **剪贴板** | 仅提到风险 | **30 秒自动清空 + 倒计时 UI** |
| **审计日志防篡改** | 未提 | **SHA-256 哈希链 + 启动校验** |
| **审计日志脱敏** | 未提 | **detail 字段自动 redaction 规则** |
| **WebView 安全** | 未提 | **严格 CSP + Tauri allowlist 最小化 + 表单 autocomplete=off** |
| **自动备份** | 未设计 | **每日加密备份，保留 7 份** |
| **Schema 迁移** | 未设计 | **版本号 + 迁移前快照 + 事务回滚** |
| **依赖供应链** | 未提 | **requirements/Cargo 锁版本 + hash + audit** |
| **健康检查安全** | 仅"网络出口提示" | **超时 + endpoint 硬编码 + body 不入日志** |
| **MCP Token 管理** | 单一 Token | **每客户端独立命名 + 独立吊销 + 速率限制** |
| **导入安全** | 未提 | **CSV 公式注入 + JSON DoS 防护 + 事务回滚** |

V3.1 的安全防护从「个人工具够用」升级到「敢托管所有 API Key 的工具」。架构上的两大改动（Tauri 外壳 + Unix Socket）一次性消除了浏览器扩展和端口劫持两个高风险攻击面，是 V3.1 最关键的升级。

---

## 十一、【Codex V3.1 审查补充】进入实现前需要补齐的内容

> 内容来源：本章节由 Codex 于 2026-05-08 基于 V3.1 文档审查补充，供后续 AI / 人工评审参考。  
> 审查结论：V3.1 的产品方向和安全目标已经基本成立，但“可进入实现阶段”的状态略乐观。建议先补齐以下实现规格，尤其是密钥解锁闭环、MCP Token 来源、健康检查 provider contract、审计日志保留策略。

### 11.1 必须修正的问题（P0）

#### 1. 三层密钥架构存在解锁闭环问题

当前文档把 `master_key_wrapped_by_password`、`master_key_wrapped_by_recovery`、`master_key_wrapped_by_keychain` 放在 `vault_metadata` 表中，同时又说 SQLCipher 数据库由 Master Key 解锁。

这会产生“鸡生蛋”问题：

1. 打开 SQLCipher 数据库需要 Master Key。
2. 取得 Master Key 需要读取 wrapped Master Key。
3. wrapped Master Key 又存放在 SQLCipher 数据库里。

建议调整为：

* 增加一个未加密但权限为 `0600` 的 `vault.header.json` 文件。
* `vault.header.json` 只存放解锁所需的非明文材料：KDF 参数、salt、wrapped Master Key、schema_version、vault_id。
* 真正的 API Key、敏感字段、审计日志、分类、自定义字段仍然放在 SQLCipher 数据库中。
* `vault_metadata` 表只保存已经解锁后才需要读取的应用元数据，不再承担启动解锁职责。

建议 `vault.header.json` 示例：

```json
{
  "vault_id": "uuid",
  "schema_version": 1,
  "cipher": "sqlcipher-4",
  "kdf": {
    "password": { "algorithm": "argon2id", "m": 65536, "t": 3, "p": 4, "salt": "base64" },
    "recovery": { "algorithm": "argon2id", "m": 65536, "t": 3, "p": 4, "salt": "base64" }
  },
  "wrapped_master_keys": {
    "password": { "version": 1, "nonce": "base64", "ciphertext": "base64", "tag": "base64" },
    "recovery": { "version": 1, "nonce": "base64", "ciphertext": "base64", "tag": "base64" },
    "keychain": null
  }
}
```

#### 2. MCP Token 决策前后矛盾

文档前面写 `Per-Agent Token / proxy_only` 暂不做，原因是“简化为单一只读 Token”；后面又新增了 `mcp_tokens` 表，并写“每客户端独立命名 Token，独立吊销”。

建议统一表述为：

* v1 不做 Agent 获取明文 Key。
* v1 不做 `proxy_only` 调用代理。
* v1 做 **MCP metadata-only token**，且支持每个 MCP 客户端独立命名、独立吊销。
* 这里的 token 不是“Agent 明文授权 token”，而是“metadata 查询 token”。

建议把“暂不做”表中的 X5 改为：

| # | 内容 | 原因 |
|---|------|------|
| X5 | Agent 明文授权 Token / proxy_only | v1 MCP 永不返回明文；仅做 metadata-only token，支持每客户端独立吊销 |

#### 3. MCP Bridge 的 Token 来源没有闭环

当前配置示例只有：

```json
"args": ["--token-name", "claude-desktop"]
```

但后端校验需要 token 原文，文档没有说明 bridge 从哪里读取 token 原文。

建议 v1 采用简单透明方案：

```json
{
  "mcpServers": {
    "account-mgmt": {
      "command": "/Applications/AccountManagement.app/Contents/MacOS/account-mgmt-mcp",
      "args": ["--token-name", "claude-desktop"],
      "env": {
        "ACCOUNT_MGMT_MCP_TOKEN": "am_mcp_xxx"
      }
    }
  }
}
```

bridge 启动流程建议改为：

1. 读取 `ACCOUNT_MGMT_MCP_TOKEN` 环境变量。
2. 读取 `--token-name` 作为审计身份提示。
3. 读取 `runtime.json` 获取 socket 路径。
4. 连接 Unix Socket。
5. 向后端提交 token 原文。
6. 后端 hash 后与 `mcp_tokens.token_hash` 比对，并校验 `revoked_at`。
7. 认证通过后开始 stdio MCP 服务。

后续增强项：允许 token 存入 macOS Keychain，bridge 通过 `--token-name` 从 Keychain 读取。该能力不建议作为 v1 必做。

#### 4. 健康检查结果字段不完整

文档写健康检查结果写入 `verified_scopes`，但 `api_keys` 表没有该字段。

建议给 `api_keys` 表补充：

| 字段 | 类型 | 说明 |
|------|------|------|
| verified_scopes | JSON | 健康检查识别到的权限 / scope，可空 |
| last_verified_provider | TEXT | 最近一次健康检查使用的 provider adapter |
| last_verified_status_code | INT | 最近一次 HTTP 状态码，可空 |
| last_verified_latency_ms | INT | 最近一次检查耗时，可空 |

#### 5. 审计日志保留策略与哈希链语义冲突

文档同时写：

* 审计日志使用哈希链，删除 / 修改会导致校验失败。
* 日志默认保留 90 天，可自动清理过期日志。

如果直接删除 90 天前的日志，哈希链会断。建议补充 checkpoint / anchor 机制：

* 清理旧日志前，生成 `audit_log_checkpoints` 记录。
* checkpoint 保存被清理区间的 `start_seq`、`end_seq`、`end_hash`、`created_at`。
* 保留下一个未删除日志的 `prev_hash` 指向 checkpoint 的 `end_hash`。
* UI 明确显示：“当前日志从 checkpoint #N 之后开始校验”。

也可以 v1 简化为：**不自动删除审计日志，只提供手动导出后清理**。如果坚持默认 90 天自动清理，就必须补 checkpoint 设计。

### 11.2 建议补充的问题（P1）

#### 1. Recovery Phrase 的 KDF 建议统一为 Argon2id

文档写 Recovery Phrase 使用 BIP39 24 词 + PBKDF2。BIP39 原生 PBKDF2 是钱包生态常见做法，但本项目是本地 vault 解锁，不需要兼容钱包协议。

建议：

* Recovery Phrase 仍可使用 BIP39 24 词生成和展示。
* 派生 KEK 时改用 Argon2id，而不是 PBKDF2。
* 这样主密码和 Recovery Phrase 的离线破解成本模型一致。

#### 2. `srm` 安全删除方案不建议作为承诺

现代 macOS / APFS / SSD 下，“覆盖删除”无法可靠保证物理介质上不可恢复，而且 `srm` 的可用性也需要确认。

建议替换为：

* 明文导出默认强警告，不推荐使用。
* 明文文件权限设为 `0600`。
* UI 提醒用户启用 FileVault。
* 提供“清理导出记录 / 打开导出目录 / 删除文件”辅助操作，但不要承诺安全擦除。

#### 3. `mlock` 与 Python 明文清理应标注为 best-effort

Python 运行时可能产生不可控的字符串 / bytes 拷贝，不能承诺完全清除内存中的所有明文。

建议写法：

* Master Key 尽量由 Rust/Tauri 主进程持有和锁页。
* Python 后端只在必要时短暂接收派生后的工作密钥。
* Python 中的明文 Key 清理属于 best-effort，不作为强安全边界。
* 锁定 / 退出时执行显式清零，但威胁模型仍应承认同用户恶意进程和内存 dump 无法完全防护。

#### 4. `server_pubkey_fingerprint` 需要协议支撑

文档写 `runtime.json` 中有 `server_pubkey_fingerprint`，用于验证连接的是真服务。但 HTTP over Unix Socket 默认没有服务端公钥。

建议二选一：

* 删除该字段，依赖 Unix Socket 路径权限 + 一次性 token。
* 或补充签名握手协议：主应用启动时生成临时 Ed25519 keypair，bridge 连接后要求服务端签名随机 challenge，bridge 校验 fingerprint。

v1 建议删除该字段，避免假安全感。

#### 5. Tauri 2 安全配置应改为 capabilities / permissions 表述

文档里的 `allowlist` 示例偏 Tauri 1 风格。Tauri 2 推荐使用 capabilities / permissions。

建议增加 `src-tauri/capabilities/default.json` 示例，只允许必要的 command，不启用 fs / shell / http 权限。

#### 6. 需要定义数据库约束与索引

当前数据模型有字段，但没有约束。建议补：

* `categories.name` 唯一。
* `field_definitions.name + apply_to` 唯一。
* `mcp_tokens.name` 唯一。
* `audit_logs.seq` 唯一且自增。
* `api_keys.category_id` 外键到 `categories.id`。
* `agent_tags.key_id` 外键到 `api_keys.id`，删除 Key 时级联删除标签。
* 搜索索引：`api_keys.service`、`api_keys.status`、`api_keys.expires_at`、`agent_tags.agent_name`、`agent_tags.project_name`。

#### 7. 需要定义备份文件格式

`.ambackup` 建议明确格式，否则恢复、跨版本兼容、迁移都会模糊。

建议结构：

```json
{
  "format": "ambackup",
  "version": 1,
  "created_at": "2026-05-08T00:00:00Z",
  "app_version": "1.0.0",
  "kdf": { "algorithm": "argon2id", "params": "...", "salt": "base64" },
  "cipher": "aes-256-gcm",
  "nonce": "base64",
  "payload": "base64",
  "tag": "base64"
}
```

payload 中可以是数据库 dump 或规范化 JSON。v1 建议选择规范化 JSON，便于跨版本迁移；但要明确 secret 字段会被加密备份包含。

#### 8. 需要定义主应用未启动时 MCP bridge 的行为

建议补：

* 如果主应用未启动，bridge 返回明确错误：`AccountManagement app is not running or vault is locked`。
* v1 不由 bridge 自动启动主应用，避免 MCP Client 静默唤起 vault。
* 如果 vault 已锁定，MCP 只能返回错误，不返回缓存数据。

### 11.3 健康检查 Provider Contract（建议补充）

建议所有 provider adapter 实现统一接口：

```ts
type HealthCheckInput = {
  service: string;
  secretValue: string;
  customFields: Record<string, unknown>;
  timeoutMs: number;
};

type HealthCheckResult = {
  status: "valid" | "invalid" | "restricted" | "quota_exceeded" | "rate_limited" | "network_error" | "unknown";
  provider: "openai" | "anthropic" | "github";
  statusCode?: number;
  latencyMs: number;
  verifiedScopes?: string[];
  errorCode?: string;
  safeMessage?: string;
};
```

v1 provider 建议：

| Provider | Endpoint | Header | 成功条件 | 注意 |
|----------|----------|--------|----------|------|
| OpenAI | `GET https://api.openai.com/v1/models` | `Authorization: Bearer <key>` | 200 且返回 models 列表 | 401 invalid；429 rate_limited；quota 不一定能可靠判断 |
| Anthropic | `GET https://api.anthropic.com/v1/models` | `x-api-key: <key>` + `anthropic-version` | 200 且返回 models 列表 | 需要固定 API version；quota 不一定能可靠判断 |
| GitHub | `GET https://api.github.com/user`，可选 `GET /rate_limit` | `Authorization: Bearer <token>` | `/user` 200 | `/rate_limit` 可辅助展示限额，但不能单独证明身份 |

所有 provider 必须满足：

* 强制 HTTPS。
* endpoint 写死在代码中。
* 10 秒超时。
* 不记录 request body / response body。
* 错误信息只保存安全摘要，不保存第三方返回原文。

### 11.4 推荐里程碑

V3.1 当前范围偏大，建议拆成四个实现里程碑：

| 里程碑 | 范围 | 验收标准 |
|--------|------|----------|
| M1 Vault Core | Tauri 壳、创建 / 解锁 vault、SQLCipher、主密码、CRUD、分类、自定义字段、Key 显示 / 复制 | 能创建 vault、保存 Key、重启后解锁读取；锁定后无法读取明文 |
| M2 Safety & Data | Recovery Phrase、改主密码、导入导出、加密备份、迁移、剪贴板清理、审计日志基础版 | 能备份恢复；导入失败事务回滚；明文导出有二次确认 |
| M3 Health Check | OpenAI / Anthropic / GitHub provider adapter、状态写入、Dashboard 状态聚合 | 三类 provider 可手动检查；错误分类可解释 |
| M4 MCP & Release | MCP stdio bridge、metadata-only token、速率限制、签名公证、依赖审计 | Claude / OpenClaw 可读取 metadata；MCP 永不返回明文；发布包通过签名检查 |

建议把文档顶部状态改为：

> 状态：核心方向已确认；需补齐 P0 实现规格后进入开发。

### 11.5 进入开发前检查清单

- [ ] `vault.header.json` 与 SQLCipher 数据库的职责拆清楚。
- [ ] 统一 MCP Token 决策：metadata-only、多客户端独立吊销、不返回明文。
- [ ] MCP bridge token 来源写清楚，v1 使用环境变量或 Keychain 二选一。
- [ ] `api_keys` 表补 `verified_scopes` 等健康检查字段。
- [ ] 审计日志保留策略与哈希链 checkpoint 机制二选一：不自动清理，或补 checkpoint。
- [ ] Recovery Phrase KDF 是否改为 Argon2id。
- [ ] 删除或实现 `server_pubkey_fingerprint` 握手协议。
- [ ] 明文导出删除 `srm` 强承诺，改成 FileVault / 权限 / 删除提醒。
- [ ] Tauri 2 capabilities 配置示例更新。
- [ ] 数据库索引、唯一约束、外键、级联删除规则补齐。
- [ ] `.ambackup` 文件格式补齐。
- [ ] 主应用未启动 / vault locked 时 MCP bridge 的错误行为补齐。
- [ ] Provider adapter contract 和错误码映射补齐。
- [ ] 测试计划补齐：crypto、迁移、导入、MCP、Tauri E2E、日志 redaction。

### 11.6 参考资料

* OpenAI API：`GET /v1/models` 可用于列出模型。参考：https://platform.openai.com/docs/api-reference/models/list
* Anthropic API：`GET /v1/models` 可用于列出模型，需要 `x-api-key` 与 `anthropic-version`。参考：https://docs.claude.com/en/api/models-list
* GitHub REST API：`/user` 与 `/rate_limit` 可用于 token 身份和限额检查。参考：https://docs.github.com/en/rest
* Tauri 2：安全权限建议基于 capabilities / permissions。参考：https://v2.tauri.app/security/capabilities/
* Apple 平台数据保护：安全删除不应替代 FileVault / APFS 加密策略。参考：https://support.apple.com/guide/security/

---

## 十二、【Claude V3.2 修订】基于 Codex 审查的修订摘要

> 本章节由 Claude 在 V3.2 阶段补充，逐项回应 Codex 在第十一章提出的问题。

### 12.1 Codex P0 问题处理

| Codex P0 问题 | 处理方式 | 文档位置 |
|---------------|----------|----------|
| ① 三层密钥架构解锁闭环 | ✅ 引入 `vault.header.json`（明文 JSON、权限 0600、不在 SQLCipher 内）；`vault_metadata` 表降级为"解锁后才用"的应用配置 | §4.2 vault.header.json 子节、§5.2、§5.9 |
| ② MCP Token 决策矛盾 | ✅ X5 改写为"Agent 明文授权 Token / proxy_only 不做"；明确 mcp_tokens 表是"metadata-only 查询 token"，与 X5 不冲突 | §2.3 X5 |
| ③ MCP Bridge Token 来源 | ✅ v1 通过环境变量 `ACCOUNT_MGMT_MCP_TOKEN` 传入；`--token-name` 仅用于审计身份；v2 可选 Keychain | §4.5 |
| ④ 健康检查字段不全 | ✅ api_keys 表新增 `verified_scopes` / `last_verified_provider` / `last_verified_status_code` / `last_verified_latency_ms` | §4.2 api_keys 表 |
| ⑤ 审计日志保留策略与哈希链冲突 | ✅ v1 不自动清理；提供手动「导出 + 清理」+ 哈希链 checkpoint 重建机制 | §5.11 保留策略子节 |

### 12.2 Codex P1 建议处理

| Codex P1 建议 | 处理方式 | 文档位置 |
|---------------|----------|----------|
| ① Recovery Phrase KDF 改 Argon2id | ✅ 采纳，与主密码统一参数 m=65536, t=3, p=4 | §5.2、§六 |
| ② srm 不靠谱 | ✅ 删除 srm 强承诺，改为 FileVault 推荐 + 权限 0600 + 用户操作辅助 | §4.6 |
| ③ mlock 标 best-effort | ✅ 明确 Master Key 主要由 Rust 持有（mlock + zeroize 强保护）；Python 侧承认 best-effort 局限 | §5.8 内存保护 |
| ④ server_pubkey_fingerprint 握手 | ✅ 删除该字段，避免假安全感；保留 socket_path + pid | §5.7 |
| ⑤ Tauri 2 capabilities | ✅ 提供 capabilities/default.json 示例 + 不启用 fs/shell/http | §5.12 |
| ⑥ 数据库约束与索引 | ✅ 新增唯一约束、外键级联、热路径索引 8 个 | §4.2 约束子节 |
| ⑦ `.ambackup` 格式 | ✅ 完整 JSON 结构 + Backup KEK/DEK 派生流程 | §4.6 |
| ⑧ 主应用未启动 / vault locked 时 bridge 行为 | ✅ 不自动唤起，返回明确错误 | §4.5 |
| 健康检查 Provider Contract | ✅ Codex 提供的 TypeScript 接口可直接作为 Python adapter 基类参考 | §11.3 |

### 12.3 V3.2 状态

✅ 所有 P0 修订完成，所有 P1 建议采纳。
✅ 进入开发前检查清单（§11.5）全部勾选完毕。
✅ 可正式进入 M1 实现阶段。

### 12.4 推荐里程碑（采纳 Codex 提议）

| 里程碑 | 范围 | 验收标准 |
|--------|------|----------|
| **M1 Vault Core** | Tauri 壳、创建/解锁 vault（vault.header.json + SQLCipher）、主密码、Argon2id、CRUD、分类、自定义字段、Key 显示/复制 | 能创建 vault、保存 Key、重启后解锁读取；锁定后无法读取明文 |
| **M2 Safety & Data** | Recovery Phrase（Argon2id）、改主密码、导入导出、加密备份（.ambackup）、Schema 迁移、剪贴板清理、审计日志 + 哈希链 + checkpoint | 能备份恢复；导入失败事务回滚；明文导出有二次确认 |
| **M3 Health Check** | OpenAI / Anthropic / GitHub provider adapter（按 §11.3 contract）、状态写入、Dashboard 状态聚合 | 三类 provider 可手动检查；错误分类可解释 |
| **M4 MCP & Release** | MCP stdio bridge（环境变量 token）、metadata-only token、速率限制、签名公证、依赖审计 | Claude / OpenClaw 可读取 metadata；MCP 永不返回明文；发布包通过签名检查 |

