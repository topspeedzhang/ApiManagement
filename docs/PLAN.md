# API Key 管理器 — 需求与方案文档

> 状态：待评审  
> 日期：2026-05-07

---

## 一、项目背景与目标

### 背景

开发者和 AI 使用者通常需要管理大量来自不同平台的 API Key（OpenAI、AWS、GitHub、各类 SaaS 服务等）。这些 Key 分散在 `.env` 文件、备忘录、浏览器书签中，存在以下问题：

- 难以统一查阅，找 Key 效率低
- 有效期不透明，Key 过期才发现
- 不同 Key 的附加信息（scope、org_id、region 等）没有地方记录
- AI Agent 使用 Key 时没有结构化接口，只能靠人工复制粘贴
- 明文存储在文件中，安全隐患大

### 项目目标

构建一个**本地优先、安全加密的 API Key 管理工具**，解决上述问题。

---

## 二、用户需求

### 2.1 核心需求

| # | 需求 | 说明 |
|---|------|------|
| N1 | 记录 API Key 基本信息 | 名称、Key 值、所属服务、有效期、使用范围、备注 |
| N2 | 分类管理 | 按服务类型分类（如 AI 服务、云服务、支付服务等），支持自定义分类 |
| N3 | 自定义字段 | 用户可以自定义字段及字段说明，不同分类可以有不同的字段模板 |
| N4 | 方便查阅 | 搜索、筛选、Key 值隐藏显示 |
| N5 | 方便导入 | 支持从 JSON、CSV、.env 文件批量导入 |
| N6 | 供 AI Agent 使用 | 提供结构化接口，AI Agent 可按需查询获取 Key |
| N7 | 数据安全 | 加密存储，主密码保护，不上传任何服务器 |

### 2.2 自定义字段需求详述

不同服务的 API Key 有不同的附加属性，用户需要能够自定义字段：

- **字段类型**：文本、数字、日期、URL、下拉选项
- **作用范围**：可以设置为全局字段，或只对特定分类生效
- **字段说明**：每个字段可以填写说明，方便自己或 AI Agent 理解字段含义
- **举例**：
  - AI 服务分类 → 自定义字段：`rate_limit`（每分钟请求数）、`model_list`（可用模型）、`org_id`
  - 云服务分类 → 自定义字段：`region`（地区）、`account_id`（账号 ID）
  - 支付服务分类 → 自定义字段：`webhook_secret`、`test_mode`（是否测试环境）

### 2.3 AI Agent 使用需求详述

AI Agent（如 Claude）在执行任务时经常需要调用第三方 API，目前只能靠人工提供 Key。本工具需要：

- 提供只读接口，Agent 可按服务名、分类查询获取 Key
- Agent Token 权限隔离，只读，无法修改数据
- 支持 MCP 协议（Claude 原生集成）
- 返回结构化数据，包含 Key 的使用范围和自定义字段说明

### 2.4 安全需求详述

- 数据**完全本地存储**，不依赖任何云服务
- Key 值**加密存储**，即使数据库文件被拷走也无法读取
- 使用**主密码**解锁，密码不落盘
- 支持**自动锁定**（一段时间无操作后锁定）
- 访问接口需要**鉴权**，防止本机其他进程访问

---

## 三、技术方案

### 3.1 架构选型

**选择：本地 Web 服务（Local Web Service）**

```
本地服务（Python + FastAPI）
├── SQLCipher 加密数据库（SQLite + AES-256）
├── REST API        → 监听 127.0.0.1，需 Token 鉴权
├── Web UI          → React，日常查阅和编辑
├── CLI             → 导入/导出操作
└── MCP Server      → 供 Claude / 其他 AI Agent 调用
```

**选择本地 Web 服务而非桌面应用的原因：**

- AI Agent 可以直接通过 HTTP / MCP 调用，无需额外适配层
- 可通过 SSH 隧道跨设备访问（未来扩展）
- 开发成本低，前后端分离，迭代快

**安全性说明：**

服务只监听 `127.0.0.1`（本机回环地址），不监听 `0.0.0.0`，外部网络物理上无法直接访问，安全性等同于本地桌面应用。

### 3.2 数据模型

#### 核心表：`api_keys`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 名称，如 "OpenAI Production" |
| service | TEXT | 服务商，如 "OpenAI" |
| category | TEXT | 分类，如 "AI服务"、"云服务" |
| value | BLOB | Key 值（AES-256 单独加密） |
| expires_at | DATETIME | 有效期，可为空 |
| scope | TEXT | 使用范围说明 |
| notes | TEXT | 备注 |
| custom_fields | JSON | 自定义字段的值（key-value） |
| created_at | DATETIME | 创建时间 |
| updated_at | DATETIME | 更新时间 |

#### 字段定义表：`field_definitions`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 字段标识，如 "org_id" |
| label | TEXT | 显示名，如 "Organization ID" |
| field_type | TEXT | text / number / date / url / select |
| options | JSON | select 类型的选项列表 |
| is_required | BOOL | 是否必填 |
| apply_to | TEXT | global（全局）或特定分类名 |
| description | TEXT | 字段说明（供人和 AI 理解） |
| sort_order | INT | 显示顺序 |

#### 分类表：`categories`

| 字段 | 类型 | 说明 |
|------|------|------|
| id | UUID | 主键 |
| name | TEXT | 分类名称 |
| description | TEXT | 分类说明 |
| icon | TEXT | 图标标识 |
| sort_order | INT | 排序 |

### 3.3 安全方案

#### 威胁模型

| 威胁 | 风险等级 | 对策 |
|------|----------|------|
| 外部网络攻击 | 极低（可消除） | 只绑定 127.0.0.1，外部物理不可达 |
| 本机恶意进程访问 localhost | 中 | 会话 Token 鉴权 + 数据库加密 |
| CSRF（恶意网页通过浏览器发请求） | 中 | 严格 CORS + CSRF Token |
| 数据库文件被拷走 | 中 | AES-256 加密，主密码不落盘 |
| 内存 dump 获取明文 Key | 低 | 按需解密，用完立即清除 |
| 设备被植入 rootkit | 超出范围 | 设备安全问题，本工具无法防护 |

#### 加密方案

```
用户主密码
    ↓ Argon2id 派生（参数：m=65536, t=3, p=4）
加密密钥（仅驻留内存，不落盘）
    ↓
SQLCipher 整库加密（AES-256-CBC）
    +
api_keys.value 字段额外单独加密一层（防止数据库被整体访问时 Key 泄露）
```

#### 访问控制流程

```
启动服务 → 提示输入主密码 → Argon2id 验证
    ↓ 通过
生成临时 Session Token（UUID v4，存内存，不写磁盘）
    ↓
所有 API 请求 Header 必须携带：Authorization: Bearer <token>
    ↓
超过 N 分钟无操作 → 自动锁定
Token 失效，内存加密密钥清除，需重新输入主密码解锁
```

#### Token 权限分级

| Token 类型 | 权限 | 用途 |
|------------|------|------|
| 管理 Token | 读 + 写 + 删除 | 人工通过 Web UI 使用 |
| Agent Token | 只读 | AI Agent 查询使用 |

Agent Token 泄露只能读取数据，无法修改或删除。

#### CORS 防护

```python
# 只允许本地 UI origin，拒绝所有其他来源（防止恶意网页 CSRF 攻击）
allow_origins = ["http://127.0.0.1:3000"]
```

### 3.4 技术栈

| 层次 | 技术选型 | 理由 |
|------|----------|------|
| 后端服务 | Python 3.11+ / FastAPI | 开发快，生态好，原生支持 async |
| 数据库 | SQLite + SQLCipher | 本地文件型，无需独立数据库服务，AES-256 加密 |
| 密钥派生 | Argon2id | 抗 GPU 暴力破解，业界推荐 |
| 字段加密 | PyCryptodome | Key 值二次加密 |
| Web UI | React + TypeScript + TailwindCSS | 现代前端，类型安全 |
| CLI | Click（Python） | 导入导出操作 |
| AI 集成 | MCP SDK（Python） | Claude 原生集成协议 |

---

## 四、功能列表

### 4.1 数据管理
- [ ] 新增 / 编辑 / 删除 API Key
- [ ] 分类管理（增删改排序）
- [ ] 自定义字段管理（定义字段名、类型、说明、作用范围）
- [ ] 有效期到期提醒（Web UI 标红 + 可选邮件提醒）

### 4.2 查询与展示
- [ ] 列表视图，支持关键词搜索
- [ ] 按分类筛选
- [ ] Key 值默认隐藏（显示为 `sk-****`），点击后显示完整值
- [ ] 一键复制 Key 值到剪贴板

### 4.3 导入导出
- [ ] 导出为 JSON / CSV / .env 格式
- [ ] 从 JSON / CSV 批量导入
- [ ] 加密备份导出（AES 加密的 .backup 文件，需要密码才能导入）

### 4.4 AI Agent 接口
- [ ] REST API：按服务名、分类查询 Key（只读 Token）
- [ ] MCP Server：Claude 原生集成，支持自然语言查询
- [ ] 返回数据包含 Key 的 scope、自定义字段及其 description，方便 Agent 理解如何使用

### 4.5 安全
- [ ] 主密码解锁 + Argon2id 验证
- [ ] 自动锁定（默认 15 分钟，可配置）
- [ ] 会话 Token 管理（可手动吊销）
- [ ] 数据库 AES-256 加密（SQLCipher）
- [ ] Key 值字段二次加密

---

## 五、待确认问题

1. **多设备同步**：是否需要？（会显著增加安全复杂度，建议 v2 再考虑）
2. **自动锁定时间**：默认 15 分钟是否合适？
3. **Agent 写权限**：MCP Server 是否允许 Agent 自动更新 Key（如 Key 轮换）？
4. **移动端**：Web UI 是否需要适配手机？
5. **到期提醒方式**：仅 Web UI 标红，还是需要系统通知 / 邮件？

---

## 六、开源项目调研与方案建议

> 内容来源：本章节由 Codex 根据 GitHub 开源项目调研与方案分析补充，供后续 AI / 人工评审参考。  
> 调研日期：2026-05-07  
> 结论：GitHub 上已有大量 Secret / API Key / 环境变量管理工具，但尚未看到与本项目完全重合的方案。现有项目多偏向团队级 Secret 平台、项目级环境变量注入、系统 Keychain 存储，或特定 AI 工具的 Key Vault。本项目更适合定位为：**面向个人开发者和 AI Agent 的本地 API Key 知识库**。

### 6.1 相近开源项目

| 项目 | 定位 | 可借鉴点 | 与本项目差异 |
|------|------|----------|--------------|
| [Infisical](https://github.com/Infisical/infisical) | 开源团队级 Secret / 配置管理平台 | Dashboard、API、CLI、Secret Sync、版本、轮换、权限、审计、Secret Scanning | 功能重，面向团队/基础设施，不是轻量个人本地 API Key 知识库 |
| [envsecrets](https://github.com/envsecrets/envsecrets) | CLI-first 环境变量 Secret 管理 | E2E 加密、零知识、RBAC、Service Token、CI/CD 集成 | 偏云账号和多环境同步，本地 API Key 元数据管理能力弱 |
| [fnox](https://github.com/jdx/fnox) | 开发者本地/远程 Secret Provider 编排工具 | 支持 age、AWS/GCP/Azure、1Password、Bitwarden、Infisical、Vault、OS Keychain、KeePass；可 `exec` 注入环境变量 | CLI/config 驱动，重点是运行程序时加载 secrets，不是可视化整理 API Key 资产 |
| [gabfl/vault](https://github.com/gabfl/vault) | Python CLI 密码管理器 | SQLCipher 加密 SQLite、字段二次加密、自动锁定、JSON 导入导出 | 通用密码 CLI，无 Web UI、REST API、MCP、自定义字段模板、Agent 权限模型 |
| [MCPProxy / mcpproxy-go](https://mcpservers.org/servers/smart-mcp-proxy/mcpproxy-go) | MCP 代理与配置层 Secret 管理 | 使用 OS-native keyring，支持 `${keyring:secret_name}` 占位符注入 MCP Server 配置 | 解决 MCP 配置中的 secret 注入，不负责 API Key 分类、有效期、scope、字段说明等资产管理 |
| [vault-mcp](https://github.com/rccyx/vault-mcp) | HashiCorp Vault 的 MCP Server | MCP 工具映射 Vault 读写、权限可依赖 Vault policy | 依赖 HashiCorp Vault，部署重，面向企业 Secret Backend |
| [ClawAPI](https://github.com/Gogo6969/clawapi) | OpenClaw 的模型切换与 API Key Vault | macOS Keychain、本地 App、AI Provider Key 管理、Provider 健康检查、请求审计 | 绑定 OpenClaw/macOS/模型 Provider，不是通用 API Key 管理器，也不是 MCP 查询型资料库 |

### 6.2 市场/产品定位判断

现有工具大多解决的是：

1. **应用运行时如何安全获得环境变量**：如 fnox、envsecrets、Infisical CLI。
2. **团队如何集中管理和同步 secrets**：如 Infisical、Vault、Passbolt。
3. **MCP Server 如何安全读取配置中的 token**：如 MCPProxy。
4. **某个具体 AI 客户端如何保存模型 Provider Key**：如 ClawAPI。

本项目应该避免直接进入“通用 Secret 平台”赛道，因为该方向已有成熟项目，且会迅速引入团队权限、审计、部署、同步、CI/CD、K8s、轮换等复杂需求。

更合适的定位是：

> **一个本地优先、安全加密、面向个人开发者和 AI Agent 的 API Key 知识库。**  
> 它不仅保存 Key，还保存 Key 的服务、用途、scope、有效期、自定义字段、使用说明，并通过受控接口让 AI Agent 在需要时理解和读取。

这个定位的核心差异不是“更安全地存 secret”，而是：

- 让人更容易查阅和维护大量 API Key。
- 让 AI Agent 能理解 Key 的使用上下文，而不是只拿到一串字符串。
- 让 Key 的释放可被权限、范围和交互确认约束。

### 6.3 本项目应保留的差异化能力

#### 1. API Key 专用信息模型

不要只做 `KEY=value` 存储。应保留以下结构化字段：

- 服务商：OpenAI、Anthropic、AWS、GitHub、Stripe 等
- 分类：AI 服务、云服务、支付服务、数据库、监控等
- 使用范围：生产、测试、个人、某项目、某组织
- 有效期 / 到期提醒
- scope / permission 说明
- 备注和使用说明
- 自定义字段：如 `org_id`、`region`、`model_list`、`rate_limit`、`webhook_secret`、`test_mode`

这是区别于大多数 Secret Manager 的关键。

#### 2. 自定义字段模板 + 字段说明

自定义字段不只是 UI 表单能力，还应服务于 Agent 理解。

建议字段定义包含：

- 字段名：机器可读，如 `org_id`
- 显示名：人类可读，如 `Organization ID`
- 类型：text / number / date / url / select / boolean
- 作用范围：global 或某个 category/service
- 字段说明：告诉用户和 Agent 这个字段是什么、何时使用
- 是否敏感：决定是否默认隐藏、是否允许 Agent 读取

#### 3. Agent 只读接口，但必须细粒度授权

“只读”不等于低风险。API Key 一旦被 Agent 读到，就等同于具备调用第三方服务的能力。

建议 Agent Token 至少支持：

- 限定可访问的分类或服务
- 限定是否返回明文 Key
- 限定是否返回敏感自定义字段
- 支持只返回 metadata，不返回 secret value
- 支持短期 token / 一次性 token
- 记录 Agent 查询日志

推荐把 Agent 查询分成两层：

1. **metadata 查询**：默认允许，返回服务、用途、scope、字段说明、是否有可用 Key，但不返回明文 Key。
2. **secret 释放**：高风险操作，需要更高权限 token，或由用户在 UI 中确认后短时间开放。

#### 4. 本地优先，暂缓团队协作

v1 应明确不做：

- 多用户团队权限
- 云同步
- 组织级审计
- Secret 自动轮换
- K8s / Terraform / CI/CD 集成
- 邮件提醒
- Agent 写权限

这些能力会把项目推向 Infisical / Vault 的方向，显著增加复杂度。

### 6.4 技术方案调整建议

#### 存储与加密

当前 `SQLCipher 整库加密 + value 字段二次加密` 方案可以保留，但建议评估实现复杂度。

推荐 v1 方案：

1. 首选 SQLCipher 整库加密，保证数据库文件被拷走后不可读。
2. API Key value 字段可继续二次加密，但要明确二次加密的密钥派生和 nonce/tag 存储方式。
3. 不自行设计加密协议，优先使用成熟库和标准 AEAD 算法。
4. 主密码只用于派生本地 vault key，不落盘。
5. 可选支持 OS Keychain 保存“解锁辅助凭据”，但默认仍使用主密码。

需要注意：SQLCipher 在 Python 环境和跨平台打包上可能有安装成本，后续实现前应先做技术 spike。

#### 后端接口

REST API 建议按权限拆分：

- `/api/unlock`：主密码解锁
- `/api/keys`：管理端 CRUD
- `/api/keys/search`：管理端搜索
- `/api/agent/metadata`：Agent 查询可用 Key 的说明，不返回明文
- `/api/agent/secret`：Agent 请求读取明文 Key，高权限或需确认
- `/api/tokens`：Token 创建、吊销、权限范围管理
- `/api/audit-logs`：查看读取日志

MCP Server 不建议直接暴露所有 REST 能力。v1 可以只提供：

- `search_api_keys`
- `get_api_key_metadata`
- `request_api_key_secret`

其中 `request_api_key_secret` 应清楚标记为敏感操作。

#### Web UI

v1 UI 应聚焦高频工作流：

- 解锁 vault
- 添加 / 编辑 API Key
- 搜索和筛选
- 查看 key metadata
- 点击显示 / 复制明文 Key
- 管理分类
- 管理字段模板
- 创建 Agent Token
- 查看 Agent 访问日志

不要把 v1 做成 SecretOps 平台。

### 6.5 建议的 v1 范围

#### v1 必做

- 本地加密数据库
- 主密码解锁
- API Key CRUD
- 分类管理
- 自定义字段定义与填写
- 搜索 / 筛选
- Key 默认隐藏、点击显示、复制
- JSON / CSV / `.env` 导入
- JSON 加密备份导出
- 自动锁定
- 管理 Token 与 Agent Token
- Agent metadata 查询
- Agent secret 查询的权限控制
- 基础 MCP Server
- Agent 访问日志

#### v1 暂不做

- 云同步
- 多设备同步
- 多用户协作
- 邮件提醒
- 系统通知
- Secret 自动轮换
- Agent 写权限
- CI/CD secret 注入
- K8s / Terraform / 云平台同步
- 浏览器插件

### 6.6 推荐的产品原则

1. **本地优先**：默认不上传，不依赖云服务。
2. **解释优先**：每个 Key 不只保存值，还保存人和 Agent 能理解的使用上下文。
3. **最小释放**：Agent 默认只拿 metadata，明文 Key 释放必须可控、可审计、可撤销。
4. **轻量优先**：避免做团队级 SecretOps 平台。
5. **安全保守**：使用成熟加密组件，不自创协议，不默认长期暴露明文 Key。
6. **可迁移**：支持标准 JSON/CSV/.env 导入导出，避免用户被锁死。

### 6.7 对当前方案的结论

当前方案方向成立，但建议把项目描述从“API Key 管理器”进一步收敛为：

> **本地 API Key 知识库 + Agent 安全读取层。**

这样可以避开成熟 Secret Manager 的正面竞争，同时强化本项目最独特的价值：

- API Key 的结构化元数据
- 自定义字段及字段说明
- 面向 AI Agent 的可理解查询
- 明文 Key 的受控释放
- 本地加密和自动锁定

下一步建议先做一个 v1 技术验证版本，验证三件事：

1. SQLCipher / 本地加密数据库在目标平台上的安装与打包可行性。
2. Web UI 解锁、搜索、显示/复制 Key 的基础体验是否顺畅。
3. MCP Server 能否在不默认暴露明文 Key 的前提下，稳定返回 metadata 并按权限请求 secret。

