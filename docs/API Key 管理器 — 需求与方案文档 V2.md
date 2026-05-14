# **API Key 管理器 — 需求与方案文档 (V2)**

**状态：** 待评审  
**日期：** 2026-05-07  
**更新说明：** 本版本在 V1 基础上增加了竞品分析及针对“多 Agent 共享”场景的优化逻辑。**\[加粗部分为 Gemini 更新内容\]**

## ---

**一、项目背景与目标**

### **背景**

开发者和 AI 使用者通常需要管理大量来自不同平台的 API Key。这些 Key 分散在 .env 文件、备忘录中，存在查阅效率低、有效期不透明、明文存储风险高等问题。

### **项目目标**

构建一个本地优先、安全加密的 API Key 管理工具，解决上述问题。

## ---

**二、用户需求**

### **2.1 核心需求**

| \# | 需求 | 说明 |
| :---- | :---- | :---- |
| N1 | 记录 API Key 基本信息 | 名称、Key 值、所属服务、有效期、使用范围、备注 |
| N2 | 分类管理 | 按服务类型分类，支持自定义分类 |
| N3 | 自定义字段 | 用户可以自定义字段及字段说明，不同分类可以有不同的字段模板 |
| N4 | 方便查阅 | 搜索、筛选、Key 值隐藏显示 |
| N5 | 方便导入 | 支持从 JSON、CSV、.env 文件批量导入 |
| N6 | 供 AI Agent 使用 | 提供结构化接口（如 MCP），AI Agent 可按需查询获取 Key |
| **N8** | **\[Gemini 更新\] 多 Agent 映射跟踪** | **记录同一个 Key 被分配给了哪些具体的 Agent 或项目，解决“时间长了忘记用途”的问题。** |
| **N9** | **\[Gemini 更新\] 健康检查 (Ping)** | **支持一键调用对应服务的验证接口（如 /models），快速确认 Key 是否依然有效或欠费。** |

## ---

**三、系统设计**

### **3.1 架构概述**

* **后端：** Python (FastAPI)  
* **数据库：** SQLite (使用 SQLCipher 加密)  
* **前端：** React \+ Tailwind CSS  
* **接口：** REST API \+ MCP (Model Context Protocol)

### **3.2 数据模型 (更新后)**

**\[Gemini 更新\]：** 数据库模型需额外包含以下逻辑以支持多 Agent 管理：

* **api\_keys 表：** 增加 last\_verified\_at (最后验证时间) 和 status (有效/失效/受限)。  
* **agent\_bindings 表 (新增)：** 记录 key\_id 与 agent\_name 的关联，以及该 Agent 的最后访问时间。  
* **audit\_logs 表：** 记录每次通过 API/MCP 获取明文的 timestamp, agent\_id 和 reason。

## ---

**六、\[Gemini 更新\] 竞品分析与差异化定位**

为了明确本项目在开源生态中的位置，以下是与 GitHub 现有热门方案的对比：

| 项目名称 | 定位 | AI 集成 | 优势/劣势 |
| :---- | :---- | :---- | :---- |
| **KeePassXC** | 通用密码管理 | 无 (仅靠复制) | 安全性极高，但无法存储 API 语义信息（如速率限制、模型列表）。 |
| **Agent Vault** | HTTP 凭据代理 | 自动拦截注入 | 防止 Agent 拿明文效果好，但缺乏“资产管理”和“多 Agent 备注”功能。 |
| **Infisical** | 企业级 Secret 管理 | SDK/CLI 集成 | 功能强大，但对个人用户太重，通常需要 Docker 部署。 |
| **本方案** | **个人 AI 资产知识库** | **原生 MCP \+ 语义元数据** | **轻量本地化，侧重于让 Agent 理解 Key 的用途及多 Agent 映射。** |

### **差异化核心卖点 (USP)**

1. **语义化理解：** 现有的 Key 管理器只是“盒子”，你的方案是“说明书”。AI Agent 不仅能拿到 Key，还能通过元数据知道怎么用它。  
2. **人在回路 (HITL) 安全：** 针对个人场景，Agent 获取明文时可弹出本地 UI 确认，平衡了自动化与安全性。

## ---

**七、【Codex 更新】需求补充与关键决策**

> 内容来源：本章节由 Codex 根据 2026-05-07 的需求讨论补充，供后续 AI / 人工评审参考。  
> 当前决策：v1 优先做 macOS 本地版本；Windows / Linux 暂作为后续扩展方向。

### **7.1 v1 平台范围：先做 macOS**

v1 建议明确只承诺 macOS 本机体验，原因是：

* macOS 有成熟的 Keychain / Touch ID / 本地通知 / 托盘能力，适合先验证“本地安全确认 + Agent 读取”的核心闭环。
* 跨平台打包、系统凭据库、原生确认弹窗、开机自启等问题会显著增加首版复杂度。
* 架构上仍应保留跨平台抽象，避免后续支持 Windows / Linux 时重写核心逻辑。

v1 推荐平台边界：

* **支持：** macOS 本机、127.0.0.1 本地服务、Web UI、MCP Server、REST API、本地加密数据库。
* **暂不承诺：** Windows、Linux、移动端、多设备同步、云同步、团队协作。

### **7.2 Agent 明文 Key 获取策略**

Agent 可以查询 Key 的元数据，但默认不应直接获得明文 Key。

推荐安全策略：

1. **metadata 查询默认允许：** Agent 可查询服务名、用途、scope、有效期、字段说明、是否存在可用 Key，但不返回明文值。
2. **明文 Key 获取必须确认：** Agent 请求明文时，需要本地用户确认。
3. **确认方式可配置：** 支持主密码二次验证、短 PIN、Touch ID、系统 Keychain 授权或一次性确认按钮。
4. **高风险 Key 强制确认：** 生产环境、支付、云平台 root/admin 权限类 Key 应强制每次确认。
5. **低风险 Key 可设临时授权：** 允许“仅本次”“5 分钟”“15 分钟”“本次会话”这类短时授权。
6. **所有明文释放必须审计：** 记录 agent、项目、key、reason、授权方式、授权时长、timestamp。

不建议每次明文读取都重新输入主密码。更合理的模型是：启动时用主密码解锁 vault；高风险操作再用 Touch ID / PIN / 主密码进行二次确认。

### **7.3 多 Agent 定义与身份模型**

本项目中的“多 Agent”不是指多个用户，而是指多个本地 AI 工具或开发工具，例如：

* Hermes Agent
* OpenClaw
* VSCode / VSCode 插件
* Claude Desktop / Claude Code
* Codex
* 未来其他本地 Agent 客户端

建议不要只记录 `agent_name`，而是建立更完整的 Agent 身份模型：

| 字段 | 说明 |
| :---- | :---- |
| agent_id | 本地生成的 Agent 唯一 ID |
| agent_app | Agent 应用名称，如 Hermes、OpenClaw、VSCode |
| agent_version | Agent 或插件版本，可选 |
| project_name | 当前项目名称 |
| workspace_path | 当前工作目录，用于区分同一 Agent 在不同项目中的访问 |
| session_id | 一次会话 ID，可选 |
| token_id | 使用的 Agent Token |
| permission_policy | metadata_only / require_confirm / allow_secret / proxy_only |
| created_at | 绑定创建时间 |
| last_accessed_at | 最近访问时间 |
| revoked_at | 吊销时间，可为空 |
| human_note | 用户备注，如“给 OpenClaw 的 EduApp 项目使用” |

对应地，`agent_bindings` 表应记录 key 与 agent/project 的关系，而不是只记录 key 与 agent 名称的关系。

### **7.4 Agent 获取明文 Key 的交互流程**

推荐流程如下：

1. Agent 调用 MCP / REST 查询 metadata，例如：“是否有 OpenAI production key？”
2. 系统返回 metadata：存在可用 Key、用途、scope、限制、是否需要确认，但不返回明文。
3. Agent 发起明文请求，并必须提交 `reason`，例如：“需要调用 OpenAI models 接口验证模型列表”。
4. 本地 UI 弹出确认窗口，显示：
   * 请求方：Hermes / OpenClaw / VSCode 等
   * 项目：project_name / workspace_path
   * 请求的 Key：name / service / category / scope
   * 请求原因：reason
   * 风险级别：低 / 中 / 高
   * 授权选项：允许一次、允许 5 分钟、允许 15 分钟、仅 metadata、拒绝、永久拒绝该 Agent
5. 用户确认后，后端在授权窗口内释放明文 Key。
6. 系统写入 audit_logs。
7. 授权过期后，Agent 再次请求明文需要重新确认。

后续可考虑更安全的高级模式：Agent 永远不接触明文 Key，只拿到本地代理能力，由本地代理代替 Agent 注入 Key 调用第三方 API。但该模式实现复杂度较高，不建议作为 v1 必做。

### **7.5 健康检查 (Ping) 功能定义**

健康检查是指：工具使用某个 API Key 调用对应服务的低风险验证接口，判断该 Key 是否仍然可用。

典型例子：

| 服务 | 可能的验证方式 | 说明 |
| :---- | :---- | :---- |
| OpenAI | 调用 models/list | 验证 Key 是否有效、是否可访问模型列表 |
| Anthropic | 调用轻量模型/账号验证接口 | 验证 Key 是否有效 |
| GitHub | 调用 `/user` 或 rate limit 接口 | 验证 token 是否有效及权限范围 |
| Stripe | 调用 balance/account 查询 | 验证 Key 是否有效，注意区分 test/live |
| AWS | 调用 STS GetCallerIdentity | 验证凭据身份与权限 |

健康检查应更新：

* `status`：valid / invalid / restricted / quota_exceeded / rate_limited / network_error / unknown
* `last_verified_at`：最后验证时间
* `last_verified_error`：最近失败原因
* `verified_scopes`：检测到的权限范围，可选

v1 建议只做**手动触发健康检查**，不要一开始做定时自动检查，避免无意产生请求费用、触发风控或消耗额度。

### **7.6 Windows / Linux 后续支持的工作量**

如果后续支持 Windows / Linux，主要增加的不是业务逻辑，而是本地系统集成和打包复杂度。

需要补充的工作包括：

* **系统凭据库适配：** macOS Keychain、Windows Credential Manager / Windows Hello、Linux Secret Service / GNOME Keyring / KWallet。
* **本地确认方式：** Touch ID、Windows Hello、Linux 桌面环境确认能力差异较大。
* **安装包：** macOS `.app` / `.dmg`，Windows installer，Linux AppImage / deb / rpm。
* **SQLCipher 打包：** 不同平台的二进制依赖和 Python binding 安装方式不同。
* **后台服务与托盘：** 三个平台的后台启动、托盘菜单、开机自启实现不同。
* **本地通知：** 系统通知 API 不同。
* **路径与权限：** 配置目录、数据库目录、文件权限、锁文件机制不同。
* **浏览器与 localhost 行为：** 防火墙、CORS、端口占用、默认浏览器打开方式存在差异。
* **自动更新：** 跨平台自动更新机制需要单独设计。

难度判断：

* **只做 Web UI + Python 后端跨平台运行：中等。**
* **做完整桌面体验 + 系统级安全确认 + 托盘 + 安装包：偏高。**

因此建议：v1 先完成 macOS 版本，架构上抽象出 `CredentialStore`、`UserApprovalProvider`、`Notifier`、`AppPackaging` 等接口，后续再替换不同平台实现。

### **7.7 建议补充到数据模型的字段**

#### api_keys 表补充

| 字段 | 说明 |
| :---- | :---- |
| status | 当前状态：valid / invalid / restricted / unknown 等 |
| last_verified_at | 最近健康检查时间 |
| last_verified_error | 最近健康检查失败原因 |
| risk_level | low / medium / high，用于决定明文释放策略 |
| secret_access_policy | require_confirm / always_deny / session_allow / proxy_only |

#### agent_bindings 表补充

| 字段 | 说明 |
| :---- | :---- |
| agent_id | Agent 唯一 ID |
| key_id | 关联的 API Key |
| project_name | 项目名称 |
| workspace_path | 工作目录 |
| permission_policy | metadata_only / require_confirm / allow_secret / proxy_only |
| last_accessed_at | 最近访问时间 |
| revoked_at | 吊销时间 |
| human_note | 人工备注 |

#### audit_logs 表补充

| 字段 | 说明 |
| :---- | :---- |
| id | 日志 ID |
| timestamp | 发生时间 |
| agent_id | 请求 Agent |
| key_id | 请求的 Key |
| action | metadata_query / secret_request / secret_granted / secret_denied / health_check |
| reason | Agent 提交的请求原因 |
| approval_method | button / pin / password / touch_id / keychain |
| grant_duration_seconds | 授权时长 |
| result | success / denied / expired / error |

### **7.8 【Codex 更新】已确认决策**

> 内容来源：本小节由 Codex 根据用户对 5 个待确认问题的反馈更新。

1. **明文 Key 释放确认方式：** v1 先做密码输入确认。密码可以是 macOS 系统密码，也可以是本工具自己的主密码。实现时建议优先支持本工具主密码；macOS 系统密码 / Keychain 授权可作为 macOS 原生体验增强项。
2. **Agent 临时免确认策略：** 允许用户配置“本次会话内无需重复确认”。建议支持按 Key、Agent、项目维度设置授权窗口，例如仅本次、5 分钟、15 分钟、本次会话。
3. **健康检查支持范围：** v1 按 Codex 建议，优先支持 OpenAI、Anthropic、GitHub 三类服务；其他服务后续通过 provider adapter 扩展。
4. **proxy_only 模式：** 按 Codex 建议，v1 设计上保留 `proxy_only` 策略字段，但不作为首版必须实现。该模式表示 Agent 永远拿不到明文 Key，只能通过本地代理完成第三方 API 调用。
5. **高风险 Key 判定：** 按 Codex 建议，系统根据服务类型、环境、scope 做默认推断，同时允许用户手动修改。示例：AWS root/admin、Stripe live、生产环境 Key、带写权限或删除权限的 GitHub Token 默认标记为高风险。

### **7.9 【Codex 更新】实现决策**

> 内容来源：本小节由 Codex 根据用户对后续细化问题的反馈更新。

1. **macOS 密码确认方式：** v1 先做本工具主密码确认，不强依赖 macOS 系统密码。macOS Keychain / 系统密码 / Touch ID 后续作为原生体验增强项接入。
2. **健康检查处理方式：** v1 采用 provider adapter 设计，为 OpenAI、Anthropic、GitHub 分别实现独立检查器。健康检查默认手动触发，不自动定时执行。
3. **`proxy_only` 模式处理方式：** v1 只在数据模型和权限策略中保留 `proxy_only` 字段，不在 UI 中暴露为可选功能，避免用户误以为已实现。后续实现本地代理注入能力后再开放 UI。
4. **高风险 Key 规则处理方式：** v1 使用可配置规则表，不把规则硬编码散落在业务逻辑里。系统内置默认规则，用户可以手动覆盖单个 Key 的风险等级。

#### 健康检查 v1 建议规则

| 服务 | 检查方式 | 成功条件 | 常见失败分类 |
| :---- | :---- | :---- | :---- |
| OpenAI | 调用模型列表接口 | 返回可用模型列表或 200 响应 | invalid、restricted、quota_exceeded、rate_limited、network_error |
| Anthropic | 调用轻量认证/模型能力接口 | 返回 200 或可识别的账号/模型能力响应 | invalid、restricted、quota_exceeded、rate_limited、network_error |
| GitHub | 调用 `/user` 或 rate limit 接口 | 返回当前 token 对应用户或 rate limit 信息 | invalid、restricted、rate_limited、network_error |

健康检查结果统一写入：

* `status`
* `last_verified_at`
* `last_verified_error`
* `verified_scopes`（如果服务接口可返回权限信息）

#### 高风险 Key 默认规则建议

| 条件 | 默认风险等级 |
| :---- | :---- |
| service 为 AWS，且 scope 包含 root/admin/iam/write/delete | high |
| service 为 Stripe，且环境为 live / production | high |
| service 为 GitHub，且 scope 包含 repo/admin/write/delete/workflow | high |
| service 为 OpenAI / Anthropic，且环境为 production 或用途为自动化 Agent 调用 | medium |
| Key 无有效期、无 scope 说明、无备注 | medium |
| test/dev/sandbox 环境且只读权限 | low |

用户可在 UI 中手动把风险等级改为 low / medium / high；手动设置优先级高于系统默认推断。

