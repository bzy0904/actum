# Actum（拾念）—— AI 个人决策与行动陪伴平台技术案例

| 项 | 内容 |
| --- | --- |
| 项目名称 | Actum（中文名：拾念） |
| 线上体验 | <https://actum-production.up.railway.app> |
| GitHub | <https://github.com/bzy0904/actum> |
| 技术栈 | Vue 3 + TypeScript + Vite 8 / FastAPI + SQLAlchemy 2 + Alembic / MySQL / DeepSeek / SSE / Docker + Railway |
| 开发周期 | 2026-11-18 起，真实开发仓库 109 次提交，发布快照另建独立历史 |
| 当前状态 | 已完成公网部署；未通过生产安全审计、备份恢复与性能验收 |

> 本文以代码事实为主要依据，文档与代码冲突处会明确标注。凡无法从仓库证据核实的内容，均标记「待确认」。开发过程中大量使用 AI 辅助编码，后文第 9 节如实区分了各个角色的贡献。

---

## 1. 项目概述

### 1.1 一句话定位

拾念是一个帮助人「想清楚再行动」的 AI 决策陪伴应用：把模糊的犹豫拆成可以判断的问题，再把明确的选择落成可追踪的行动。

### 1.2 产品理念

产品有一条不可让渡的原则，写在 PRD 的设计原则里，也写进了工程规则文件：

> AI 可以给出明确倾向和建议，最终决定由用户作出；只有用户明确操作，才创建行动、保存决定或沉淀成长记录。

这条原则不是文案装饰，它直接决定了三处实现：

1. 三种 AI 模式的分析接口**都不写数据库**，`POST /decisions/quick` 连 `db` 依赖都没有。
2. 行动只能由前端的显式点击创建（`DeepTalkView.vue:399 submitAction`、`ImpulseView.vue:570 submitAction`）。
3. 成长卡片必须挂在一条已完成的行动上，数据库层用唯一约束 `uq_growth_cards_source_todo` 保证“一行动一卡片”，模型无法凭空授予。

### 1.3 目标用户与核心痛点

| 用户类型 | 典型困境 | 对应手段 |
| --- | --- | --- |
| 犹豫者 | 普通选择也反复想 | Quick：即时倾向 + 理由 + 下一步 |
| 完美主义者 | 担心选错，持续搜集信息 | Quick 澄清 / Deep 缩小问题、明确决策条件 |
| 容易冲动的人 | 短期兴奋盖过长期影响 | Impulse：暂停、成本、替代方案、冷静期 |
| 长期纠结者 | 项目、关系、目标难以取舍 | Deep：多轮对话 + 阶段性总结 |

### 1.4 MVP 目标与边界

MVP 只验证一件事：**用户是否愿意在犹豫时回来使用**。因此主动排除了社交社区、排行榜、积分、复杂命运动画、自动替用户执行外部操作、多 Agent 协作。

同时必须承认边界：当前版本**没有**密码找回、邮箱验证、账号注销、完整数据导出、自动提醒；Quick 确认后**不创建待办**；没有通用的手动创建行动页面。

---

## 2. 产品功能与业务流程

### 2.1 主流程

```mermaid
flowchart TD
    A["首页输入问题"] --> B{"选择决策模式"}
    B -->|Quick| C["POST /decisions/quick"]
    B -->|Deep| D["POST /ai/deep/reply（SSE）"]
    B -->|Impulse| E["POST /decisions/impulse-review/stream（SSE）"]

    C --> F["倾向 / 理由 / 下一步 / 风险提示"]
    F --> G["仅页面反馈：不写库、不建行动"]

    D --> H["多轮对话 + 阶段性总结"]
    H --> I["用户主动保存总结快照"]
    I --> J["POST /decisions"]
    H --> K["用户确认下一步"]

    E --> L["动机 / 成本 / 未知信息 / 替代方案 / 冷静期"]
    L --> M["四选一确认：采纳 / 修改 / 设冷静期 / 仍执行"]

    K --> N["POST /todos"]
    M --> N
    N --> O["我的行动：状态流转、进展记录、编辑删除"]
    O --> P["完成并沉淀"]
    P --> Q["我的成长：成长卡片 + 历史决定回看"]
```

### 2.2 三种模式的差异（代码事实）

| 维度 | Quick | Impulse | Deep |
| --- | --- | --- | --- |
| 适用场景 | 低风险、需要快速方向 | 长期、昂贵、难以逆转的决定 | 纠结较久、因素多的选择 |
| 请求 | 普通 JSON | 普通 JSON + SSE 两版 | SSE（开场/回复）+ 普通 JSON（总结） |
| 是否流式 | 否 | 是，分节流式 | 开场与回复流式 |
| AI 输出 | 倾向、理由、下一步、风险、澄清问题 | 确认语、动机、成本、未知、替代、冷静期 | 自然语言对话；总结为结构化 JSON |
| 写库 | **不写** | **分析不写**，确认后建 Todo | **草稿不写**；可保存总结快照、可转 Todo |
| 澄清 | 可选 | 最多一轮，第二轮禁止再澄清 | 多轮 |
| 服务端入口 | `services/ai.py:376 generate_quick_ai` | `:478 generate_impulse_ai` / `:649 open_impulse_stream` | `:828 generate_deep_ai` / `:927 open_deep_stream` |

Quick 不落库有专门的回归测试：`backend/tests/test_isolation.py::QuickDoesNotPersistTests` 直接断言 `db.added == []`、`commits == 0`、`statements == []`。

### 2.3 我的行动与我的成长

- **我的行动**（`frontend/src/views/ActionsView.vue`）：列表与筛选、五种状态流转（`todo / doing / done / paused / dropped`）、四字段编辑（标题、目标、下一步、截止日期）、删除、进展记录、完成后沉淀成长卡片。编辑走乐观锁，冲突不会被静默覆盖。
- **我的成长**（`frontend/src/views/GrowthView.vue`）：并发拉取三份数据（已完成行动、成长卡片、历史决定），支持卡片的新增、编辑、删除，以及历史 Deep 决定记录的只读查看与删除。

### 2.4 账号能力

用户名注册（邮箱可选）、登录、登出、登录态恢复、匿名数据认领。未登录访问 Quick/Deep/Impulse/行动/成长一律 401 `AUTH_REQUIRED`（`test_auth.py::AiRequiresLoginTests`）。

### 2.5 明确未实现（不包装）

Quick 转待办、手动创建行动页、密码找回、邮箱验证、账号注销、完整数据导出、自动提醒、历史决定筛选、阶段复盘模板。移动端有基础响应式媒体查询，但**未纳入首版验收范围**。

### 2.6 文档与代码的已知差异

| 差异点 | 文档口径 | 代码事实 |
| --- | --- | --- |
| 登录 | PRD 阶段 0 记录“首版匿名，不做登录” | 已实现注册登录，迁移 `0005_users_auth` |
| Quick 建待办 | PRD 4.2 要求“把建议转为待办” | 未实现，README 已如实标注 |
| 迁移编号 | TECH 决策表记录“已执行 0001–0004” | 实际存在 `0005_users_auth`，TECH 未同步 |
| 部署方案 | TECH 仍列为“待确认” | README 已记录 Railway 部署完成 |
| `result_source` | TECH 契约写 `ai` | `services/decision.py:29` 硬编码 `mock`（未修 bug） |

---

## 3. 系统技术架构

### 3.1 总览

```mermaid
flowchart LR
    subgraph Browser["浏览器"]
        UI["Vue 3 SPA<br/>Vue Router History 模式"]
    end

    subgraph Container["Railway 应用服务（单容器）"]
        MW["中间件<br/>CORSMiddleware + RequestContextMiddleware"]
        API["FastAPI 路由 /api/v1"]
        SVC["Service 层<br/>业务 / AI / 会话"]
        STATIC["静态托管<br/>/assets + SPA 回退"]
        MW --> API --> SVC
    end

    subgraph Data["数据与外部依赖"]
        DB[("MySQL")]
        AI["DeepSeek API"]
    end

    UI -->|"fetch 同源 /api/v1 + Cookie"| MW
    UI -->|"页面与静态资源"| STATIC
    SVC -->|"SQLAlchemy + PyMySQL"| DB
    SVC -->|"AsyncOpenAI"| AI
```

### 3.2 前端

- Vue 3.5 + TypeScript + Vite 8 + Vue Router 4.6，History 模式（`src/router/index.ts:20`）。
- 八个页面：首页、Quick、Deep、Impulse、我的行动、我的成长、登录、注册。
- 状态管理**不使用 Pinia**，用 `src/composables/` 下的模块级单例 ref（`useAuth`、`useTodoStore`）。
- API 层统一 `BASE_PATH = '/api/v1'`（`src/api/http.ts:6`），`credentials: 'include'`，前端不保存任何 token。
- 401 处理不靠拦截器注入跳转，而是派发自定义事件 `shinian:auth-required`，由 `App.vue` 统一清理并跳登录页。

### 3.3 后端分层

| 层 | 目录 | 职责 |
| --- | --- | --- |
| 路由 | `app/api/` | 参数绑定、依赖注入、统一响应；不堆业务逻辑 |
| 校验 | `app/schemas/` | Pydantic 模型，AI 输出结构也用 Pydantic 严格校验 |
| 业务 | `app/services/` | 事务、幂等、隔离、AI 调用、会话 |
| 模型 | `app/models/` | SQLAlchemy 表定义与 CHECK 约束 |
| 基础设施 | `app/core/` | 配置、数据库、异常、中间件、统一响应 |

中间件顺序是刻意设计的：先加 `RequestContextMiddleware`，后加 `CORSMiddleware`（`main.py:33-42`）。FastAPI 中后添加的中间件位于外层，因此 CORS 会先执行，保证异常响应也带 CORS 头，否则前端会把 500 误判成“网络错误”。

### 3.4 数据库与迁移

MySQL + SQLAlchemy 2 + Alembic，五次迁移构成单链：`0001_initial → 0002_progress → 0003_decisions → 0004_growth_cards → 0005_users_auth`。

### 3.5 AI 与通信

DeepSeek Chat Completions（`AsyncOpenAI` 客户端），普通请求返回 JSON，两处长响应走 SSE。

### 3.6 部署

根目录单个 `Dockerfile` 两阶段构建，Railway 自动识别，服务 + 平台托管 MySQL。仓库内**没有** `railway.json`、`nixpacks.toml`、`Procfile`，也**没有 CI 配置**。

### 3.7 为什么是单服务同源托管

前端把 API 地址写死为同源相对路径 `/api/v1`，这带来一个硬约束：前后端必须同域，否则请求会打到前端域名上 404。

面对它有三种方案：

| 方案 | 代价 |
| --- | --- |
| 前端加 rewrite 代理到后端域名 | 需要额外配置，且 Cookie 跨站仍受 `SameSite` 限制 |
| 前端引入 `VITE_API_BASE_URL` 做跨域 | 需要改代码 + 配置 CORS + 验证 `SameSite=Lax` 跨站行为 |
| **后端托管 dist，一个服务** | 只需不到 20 行静态托管代码，Cookie 天然同站 |

选择第三种。代价是前后端耦合发布：改前端也要重新构建镜像。对一个单人维护、页面数量固定的项目，这个代价明显小于跨域与 Cookie 的长期风险。

---

## 4. 核心技术设计与实现

### 4.1 用户认证与 Session

#### 密码哈希

不引入 `bcrypt` / `passlib`，直接用标准库 `hashlib.scrypt`（`services/auth.py:65-106`，`hash_password` / `verify_password`）：

- 参数：`N=2^14`、`r=8`、`p=1`，16 字节随机盐，派生 32 字节。
- 存储格式：`scrypt$n$r$p$salt_hex$hash_hex`，参数随哈希一起保存，便于将来调参而不破坏旧数据。
- 校验用 `hmac.compare_digest` 常量时间比较；解析失败一律返回 `False`，不抛异常（避免通过异常差异探测格式）。

#### 服务端 Session，而不是 JWT

关键决策：登录态存在服务端表 `anonymous_sessions`，Cookie 里只放一个随机 token。

- token 由 `secrets.token_urlsafe(32)` 生成，**数据库只存 `sha256(token)`**，即使库被读走也无法反推出可用凭据。
- Cookie 属性（`core/middleware.py:35-43`）：`HttpOnly`、`SameSite=Lax`、`path=/`、有效期 90 天；`Secure` 由 `SESSION_COOKIE_SECURE` 显式控制，未设置时按 `APP_ENV == "production"` 自动开启。
- 这样做的收益：登出可以做到**立即失效**（`deletion_requested_at`），不像 JWT 只能等过期；换账号可以轮换 token。

#### 滑动续期

会话不是固定 90 天到期，而是“活跃就续”：

- 每次请求 `ensure_session()` 检查剩余有效期，若 ≤ 45 天则续到 90 天（判断在 `services/session.py:99-104`，续期在 `_renew_or_replace` `:55-81`）。
- 续期在 `SELECT ... FOR UPDATE` 行锁内完成，锁后重新取时间再判断，避免并发请求把有效期反复推错。
- `last_seen_at` 只在距上次 ≥ 1 小时时更新，避免每个请求都产生一次写。

#### 匿名数据认领

产品允许“先体验、后注册”。注册或登录时，把当前匿名会话下**尚未归属账号**的数据认领过来：

```mermaid
sequenceDiagram
    participant B as 浏览器
    participant A as FastAPI
    participant S as anonymous_sessions
    participant T as todos / decisions / growth_cards

    B->>A: POST /auth/register（Origin 校验 + 参数校验）
    A->>A: scrypt 生成 password_hash
    A->>T: UPDATE ... SET user_id=新用户 WHERE session_id=? AND user_id IS NULL
    A->>S: 轮换 token 并绑定 user_id（同一事务）
    A-->>B: 200 + Set-Cookie（HttpOnly / Lax / Secure）
```

注意认领条件里的 `user_id IS NULL`：它保证不会把别的账号的数据抢过来。这条 SQL 有测试守护（`test_auth.py::ClaimTests::test_claim_only_touches_unowned_rows_of_current_session`）。

### 4.2 多用户数据隔离

隔离不是靠“记得加条件”，而是四层叠加：

```mermaid
flowchart TD
    R["请求 + Cookie"] --> S["会话表反查 user_id"]
    S -->|"未登录"| X["401 AUTH_REQUIRED"]
    S -->|"已登录"| Y["Service 层强制拼接 user_id 条件"]
    Y --> Z{"记录属于当前用户？"}
    Z -->|"是"| OK["返回数据"]
    Z -->|"否"| NF["404 NOT_FOUND<br/>不暴露资源是否存在"]
```

**第一层：字段归属。** `todos`、`decisions`、`growth_cards`、`anonymous_sessions` 都有可空 `user_id` 外键，`ondelete=RESTRICT`。

**第二层：查询强制条件。** 每个 service 函数的查询都显式带 `user_id`，例如：

- `services/todo.py:275 patch_todo`：条件为 `Todo.id + Todo.user_id + Todo.expires_at`。
- `services/growth_card.py:190 _find_by_id`：`id + user_id` 双条件。
- `services/decision.py:198 list_decisions`：列表同样带 `user_id`。

**第三层：`progress` 用复合外键代管。** 进展记录表没有 `user_id`，它靠 `(todo_id, session_id)` 复合外键挂在行动上；访问进展前必须先确认行动属于当前用户（`services/progress.py:196 list_progress`）。这样避免了“给每张子表都冗余一个 user_id”的一致性风险。

**第四层：越权语义统一为 404。** 跨账号访问返回 `TODO_NOT_FOUND` / `GROWTH_CARD_NOT_FOUND` / `DECISION_NOT_FOUND`，而不是 403——403 会泄露“这条记录存在”。403 只保留给 Origin 校验。

**幂等键作用域也随账号调整。** 0005 迁移把唯一键从 `(session_id, client_request_id)` 改成 `(user_id, client_request_id)`。原因是同一浏览器换账号后，旧会话级唯一键会让 B 账号的重放请求命中 A 账号的记录。这个切换有专门测试：`test_isolation.py::test_progress_replay_cannot_read_previous_account_in_same_session`。

**前端也有一层隔离。** 账号切换时内存缓存必须立刻作废：

- `useTodoStore.ts:43-54 clearAccountCache()` 清空列表、进展、在途请求标记，并让 `cacheGeneration += 1`。
- 每个异步写操作开始前记下 `generation`，返回后校验，不一致直接丢弃，防止“A 账号的慢响应覆盖 B 账号的界面”。
- Deep 草稿按账号分命名空间：`shinian.deep.draft.v1:user:<id>` 与 `shinian.deep.draft.v1:anonymous`（`utils/deepDraft.ts:17-21`）。

### 4.3 三种 AI 决策模式

三种模式不是三套系统，而是**同一个“问—答—确认”骨架上的三种节奏**。

**Quick：只给方向，不留痕。**
请求 `POST /decisions/quick`，返回倾向、理由、下一步、风险提示，可能附带澄清问题。接口层没有数据库依赖，确认按钮只弹一句提示（`QuickDecisionView.vue:222 confirmDecision`）。设计理由是：低风险小事的“确认”只是情绪落定，不应污染行动列表。

**Impulse：先拦住，再让用户自己选。**
分析输出六个部分：确认语、动机、成本、未知信息、替代方案、冷静期。用户必须从四种动作里选一个，才可能产生行动：

| 动作 | 产生的行动 |
| --- | --- |
| 采纳建议 | 以替代方案为标题，下一步为执行动作 |
| 修改方案 | 用用户编辑后的标题与说明 |
| 设置冷静期 | 按建议天数算出到期日 |
| 仍要执行 | 保留用户原意，不写劝阻文案 |

结算逻辑集中在 `frontend/src/data/impulseTodoDraft.ts`（13 个测试覆盖）。

**Deep：把问题聊透，再由用户决定要不要落地。**
开场与回复走 SSE，多轮对话；阶段性总结返回结构化 JSON（倾向、理由、不确定项、下一步、阶段方案）。两个出口都是显式的：保存总结快照（`POST /decisions`）或把某个“下一步”转成行动。草稿只存在浏览器 localStorage，不是云端聊天记录。

**共同点：AI 输出永远不直接写库。** 三个分析接口都不接受数据库会话，写入只发生在用户确认后的 `POST /todos` 与 `POST /decisions`。

### 4.4 DeepSeek API 接入

**统一客户端。** 早期走第三方代理，后统一到 DeepSeek 官方（提交 `d00fdb1`），入口是 `services/ai.py:238-250 _get_deepseek_client()`：

- `max_retries=0`：失败就是失败，不静默重试放大费用。
- key / base_url / model 任一缺失，或 `AI_ENABLED=false`，直接 503 `AI_DISABLED`，且在**创建客户端之前**就抛出（有测试 `test_disabled_ai_raises_before_creating_client`）。

**超时与输出上限按模式分离**，不共用一个全局值：

| 模式 | 超时 | 输出上限 | 说明 |
| --- | --- | --- | --- |
| Quick | 30s | 800 tokens | JSON 模式 |
| Impulse（非流式） | 90s | 4096 tokens | 结构最复杂 |
| Impulse（流式） | 120s 总时限 + 15s 心跳 | 4096 tokens | 独立于全局 `AI_TIMEOUT_SECONDS` |
| Deep 开场/回复 | 30s | 300 tokens | 自然语言 |
| Deep 总结 | 30s | 1600 tokens | JSON 模式 |

**错误映射统一**，不让上游异常漏到前端：

| 上游情况 | 业务码 | HTTP |
| --- | --- | --- |
| `APITimeoutError` | `AI_TIMEOUT` | 504 |
| `APIConnectionError` / `APIStatusError` | `AI_UPSTREAM_ERROR` | 502 |
| 空正文 / 截断 / 结构非法 | `AI_INVALID_RESPONSE` | 502 |

**空响应诊断。** 这是后来补的重点：模型返回 200 但正文为空时，用户只会看到一个通用错误，无从定位。解决办法不是猜测原因，而是记录可观测且可脱敏的元数据：`request_id`、实际返回的模型、`finish_reason`、`content` 的类型与字符数、是否存在 `refusal` / `tool_calls`、`choices` 数量。

其中 `finish_reason=length` 单独归因为“内容被截断”，而不是“模型没话说”。日志脱敏用 `_diagnostic_identifier` 处理，敏感值替换为 `[redacted]`，并对换行注入做拦截。这部分有 19 个测试（`test_deep_empty_response.py`），其中 4 个专门验证“日志不泄露密钥/对话/Cookie”“不可信元数据不能注入日志”。

**遗留问题**：上游网络间歇性断连仍未解决，`AsyncOpenAI` 的 completion 对象不暴露上游 HTTP 状态码，因此无法区分限流与网络抖动——这一点如实保留为待观察项。

### 4.5 SSE 流式响应与 Impulse 增量 JSON 解析

这是全项目技术难度最高的部分。

#### 4.5.1 为什么“等完整 JSON 再解析”不行

Impulse 一次分析要输出 6 个部分，实测单次调用约 3 秒以上。如果等完整 JSON 回来再渲染，用户面对的是一个 3 秒以上的空白等待；而分节流式展示能让用户先看到“我理解你在纠结什么”，体验差异很大。

但流式与结构校验天然冲突：字段还没到齐，就不是合法 JSON，此时**不能**把半截内容当成结论展示。

#### 4.5.2 用“控制字段门控”解决冲突

方案是：只有控制字段（`needs_clarification`）确定之后，才允许发布正式分析事件。

```mermaid
flowchart LR
    A["模型增量文本"] --> B["增量 JSON 状态机<br/>栈式解析 + 字段路径追踪"]
    B --> C{"控制字段已确定？"}
    C -->|"否"| D["只缓存，不发布正式事件"]
    C -->|"是"| E{"needs_clarification？"}
    E -->|"true"| F["clarification_required"]
    E -->|"false"| G["分节事件 section_start / delta / complete"]
    G --> H{"整段通过业务校验？"}
    H -->|"是"| I["analysis_ready → analysis_complete → [DONE]"]
    H -->|"否"| J["error 事件（不发 [DONE]）"]
```

实现要点（`backend/app/services/impulse_json_stream.py`）：

1. **栈式解析**：逐字符推进，维护对象/数组栈与当前字段路径，能判断“这个字符串属于哪个字段、这个元素是否已闭合”。
2. **只发已闭合的完整元素**：数组元素没闭合不发 `section_complete`，避免渲染出半句话。
3. **重复键判非法**：在 `json.loads` 之前就检测到重复键，因为 Python 的 `json` 会静默取最后一个值，这会掩盖模型输出的结构问题。
4. **失败即熔断**：一旦解析失败，后续 `feed` / `finish` 全部拒绝，防止“错了一次之后继续勉强拼”。
5. **资源上限**：嵌套深度、单字符串长度、输入总长三重限制，防止异常输出拖垮进程。
6. **最终仍要过一遍业务校验**：流式产物在 `analysis_complete` 前必须能通过既有的 `_parse_impulse`（Pydantic `extra="forbid"`），流式路径不允许“绕过严格校验”。

**字段注入的边界也在这里落实**：`motives[].id`、`alternatives[].id`、`motives_note`、`result_source` 由后端注入，模型自己输出这些字段会被拒绝（`test_impulse_review.py::test_rejects_model_supplied_injected_fields`）。这是把“模型能说什么”和“系统规定什么”分开。

#### 4.5.3 前端如何消费 SSE

浏览器 `EventSource` 只支持 GET，而这两个接口是 POST，所以前端用 `fetch` + `response.body.getReader()` 自己解析（`frontend/src/api/impulseStream.ts`）。三个容易被忽略的细节：

- **跨 chunk 的中文多字节**：UTF-8 字符可能被切在两个 chunk 之间，必须用流式 `TextDecoder` 而不是逐块解码。
- **CRLF 归一**：`\r\n` 甚至 `\r` 都可能出现，甚至被切在帧边界上。
- **心跳注释帧**：`: heartbeat` 不是事件，必须跳过而不是当成空数据。

终态判定是双条件：**必须收到 `analysis_complete` 且其后收到 `[DONE]`**。只有 `[DONE]` 不算成功，提前 `[DONE]` 也要拒绝。这条规则来自一个真实风险：如果只按“流结束了”判断成功，那么服务端中途报错后直接关闭连接，前端会误以为拿到了完整结果。

服务端对应的保证是：错误一律发 `error` 事件后 `return`，**不发 `[DONE]`**。两端约定成对，才不会出“看起来成功但数据不全”的情况。

#### 4.5.4 事件一览

| 事件 | 含义 |
| --- | --- |
| `section_start` / `section_delta` / `section_complete` | 分节开始、增量、完成 |
| `mode` | 澄清态或正式分析态 |
| `clarification_required` | 需要用户补充信息 |
| `analysis_ready` | 结构已可用，供页面提前渲染 |
| `analysis_complete` | 正式结果确认（终态之一） |
| `[DONE]` | 正常结束标记（终态之二） |
| `error` | 流内失败，之后不会再有终态 |

### 4.6 数据持久化与数据库迁移

#### 六张业务表

注意：这是**六张业务表**，不含 Alembic 自己的 `alembic_version`。

| 表 | 关键设计 |
| --- | --- |
| `users` | `username`/`email` 唯一，`password_hash` 存 scrypt 串 |
| `anonymous_sessions` | `token_hash` 唯一；`user_id` 可空；`deletion_requested_at` 支持登出即失效 |
| `todos` | `version` 自增做乐观锁；`status` 五态 CHECK；`source_type` 四值 CHECK；唯一键 `(user_id, client_request_id)` |
| `progress` | 复合外键 `(todo_id, session_id)`；唯一键 `(todo_id, client_request_id)`；无 `user_id` |
| `decisions` | `result_json` 用 JSON 列；`mode` CHECK；`result_source` CHECK；唯一键 `(user_id, client_request_id)` |
| `growth_cards` | 唯一键 `source_todo_id`，保证一条行动只沉淀一张卡片 |

#### 五次迁移

| 迁移 | 内容 | 设计要点 |
| --- | --- | --- |
| `0001_initial` | `anonymous_sessions` + `todos` | 先把“匿名可用”做扎实 |
| `0002_progress` | `progress` | 用复合外键绑定行动 |
| `0003_decisions` | `decisions` | 决定快照与业务数据分离 |
| `0004_growth_cards` | `growth_cards` | 来源行动唯一 |
| `0005_users_auth` | `users` + 四表加 `user_id` + 换唯一键 | **改造型迁移**：不删列、不清数据、不重建表 |

`0005` 是最需要谨慎的一次：它要同时加外键、加索引、删旧唯一键、建新唯一键。`test_auth.py::UsersAuthMigrationTests` 对 upgrade 与 downgrade 的约束变更顺序都有断言（downgrade 必须先删外键再删依赖索引，否则 MySQL 会拒绝）。

#### 乐观锁与并发

```mermaid
sequenceDiagram
    participant U as 用户
    participant F as ActionsView
    participant A as FastAPI

    U->>F: 修改标题 / 目标 / 下一步 / 截止日期
    F->>A: PATCH /todos/{id}（If-Match: "3"）
    alt 版本匹配
        A->>A: UPDATE ... WHERE id=? AND user_id=? AND version=3
        A-->>F: 200 + 新 ETag "4"
    else 版本已变化
        A-->>F: 409 VERSION_CONFLICT
        F->>F: 保留用户输入，重新拉取列表
    end
    Note over F,A: 缺少 If-Match 返回 428
```

- 用强 ETag（`"3"` 这种带引号形式）+ `If-Match`，而不是自定义 header，符合 HTTP 语义。
- 更新语句本身带 `version` 条件，判断与写入在同一条 SQL 里，不存在“先读后写”的空窗。
- 前端在冲突时不覆盖用户输入，只刷新版本，避免“改了半天白改”。

#### 幂等与事务

- 创建类接口要求 UUID 形式的 `Idempotency-Key`，非法直接 422。
- 同键同内容 → 返回首次创建的资源；同键不同内容 → 409 `IDEMPOTENCY_CONFLICT`。内容指纹是 `sha256` 规范化 JSON（`services/decision.py:102-108`）。
- 并发插入撞唯一键（MySQL 1062）走与重放相同的分支，不会给用户报 500。
- 写路径统一按 `OperationalError` 的 1213（死锁）/1205（锁等待超时）重试 3 次，耗尽后 503。

---

## 5. 技术选型与架构权衡

### 5.1 Vue 3 + TypeScript，而不是 React

这个项目是表单与状态密集的页面集合：三个 AI 页面都有明确的状态机（empty/loading/ready/error/cancelled），大量条件渲染。

- Vue 的 `scoped CSS` 让 28 个 `.vue` 单文件组件的样式互不污染，`<script setup>` 让状态机写在页面内即可，不必拆成自定义 hook 再传引用。
- TypeScript 的主要收益不是“防错”，而是**接口契约**：后端字段 `next_action` 改成别的名字时，前端映射层（`api/todos.ts:43 toTodoItem`）会立刻编译报错。
- 没有选 React，主要原因是这个项目不存在复杂的跨组件状态共享需求，React 的生态优势在这里用不上。

### 5.2 不用 Pinia，用 composables

只有两类跨页状态：当前用户、行动列表 + 进展缓存。用一个模块级 `ref` 单例就够，省掉一层依赖。代价是**账号切换的缓存清理要自己写**，这部分后来确实成了 bug 来源（6.1 阶段专门修复），`cacheGeneration` 就是这次修复的产物。这是“少依赖”换来的真实成本，值得如实记录。

### 5.3 FastAPI，而不是 Django 或 Flask

- 需要的是“HTTP API + 严格校验”，不需要 Django 的 ORM 全家桶、模板、Admin。
- Pydantic 直接承担了 AI 输出的结构校验：`extra="forbid"` 一行就能拒绝模型多输出的字段，换成 Flask 需要手写大量校验。
- 原生 async 让 AI 调用与 SSE 不必引入线程池。
- 代价：没有内置迁移、没有内置认证，这些都要自己搭（本项目分别用了 Alembic 与自研 Session）。

### 5.4 MySQL，而不是 PostgreSQL 或 SQLite

- SQLite 的问题很具体：并发写会锁库，而这个项目有“同一用户多标签页编辑”的场景，需要行级锁与 `SELECT ... FOR UPDATE`。
- PostgreSQL 在约束表达力上更强（JSONB、更丰富的 CHECK），但个人项目的托管成本与熟悉度是现实因素。
- MySQL 的 JSON 列足够存决定快照，`CHECK` 约束（8.0 起生效）也够表达状态与来源枚举。
- 版本差异要说清楚：本地开发基线是 MySQL 8.0.27，Railway 线上实例版本与本地不同，**版本兼容性未做专门验收**。

### 5.5 SQLAlchemy + Alembic，而不是裸 SQL

- 需要显式事务边界：认领匿名数据 + 轮换 token 必须在同一事务里，否则会出现“token 换了但数据没认领”的半成品状态。
- 需要可审阅、可回滚的迁移：0005 这种改造型迁移如果没有 downgrade，一旦线上出问题就只能手工修库。
- 代价是所有 CHECK 约束、唯一键都要手写，代码量比用 ORM 自动建表大，但换来的是约束真的在数据库里生效，而不是只靠应用层判断。

### 5.6 SSE，而不是 WebSocket

- 决策场景是“一次请求、一段长响应、单向输出”，没有双向通信需求。
- SSE 走普通 HTTP，天然穿过大多数代理与 CDN，WebSocket 需要额外的 upgrade 支持。
- 代价：`EventSource` 只支持 GET，而本项目需要 POST 传问题文本，所以必须手写 reader 解析（见 4.5.3），这部分复杂度是 SSE 方案的真实代价。

### 5.7 单服务 Docker 部署，而不是前后端分开

见 3.7 的对比表。补充一点：分开部署时，`SameSite=Lax` 的 Cookie 在跨站请求中不会发送，注册登录会直接失效；而改成 `SameSite=None; Secure` 又会放宽 CSRF 面。同源部署把这个问题从根上消掉了。

---

## 6. 开发过程中遇到的关键难点

以下 1–8 是产品与代码层面的问题，第 9 条是开发环境问题，性质不同，分开记录。

### 6.1 Quick 中文矛盾意愿识别反复误判

- **问题背景**：用户输入“想买 X，但又觉得不必要”，前端需要判断是否存在“矛盾意愿”，据此决定是否提示暂停。
- **原因分析**：中文的“又”“但”既可能是转折，也可能是并列（“又快又好”）；宾语内部还会出现这些字（“但丁”“退却”）；时间前缀（“昨天想…今天又…”）会干扰判断。
- **解决方案**：放弃“一个正则打天下”，改成保守策略——只在明确的转折结构 + 双向意愿同时成立时才判定，拿不准一律回退为“不矛盾”。
- **技术实现**：规则沉淀为纯函数 `frontend/src/data/quickDecisionOutcome.ts`，用 34 个用例覆盖正向、兜底、防护、误识别、守卫五类。
- **验证结果**：`npm test` 全绿；后续 AI 接入后，这类语义判断整体交给模型，本地只保留结构校验。
- **经验总结**：自然语言的边界不适合用正则硬堆，规则越多误伤越多；能用模型做语义、用 schema 做结构，就不要在正则里赌。

### 6.2 AI 服务商从第三方代理切换到 DeepSeek 官方

- **问题背景**：Impulse 首次验收时出现超时与 502。
- **原因分析**：请求经第三方代理转发，代理层不稳定，且拿不到上游真实状态码，错误无法归因。
- **解决方案**：`d00fdb1` 统一到 DeepSeek 官方接口，三条模式共用一个客户端；旧的 `_get_client()` 保留为备用但无调用方。
- **技术实现**：`_get_deepseek_client()` 独立读取 `DEEPSEEK_*` 配置，`max_retries=0`，模型统一为 `deepseek-chat`。
- **验证结果**：2026-12-14 三模式全部真实验收通过；Impulse 流式做了 1 次真实调用，约 3.2 秒、397 个事件、无 `error` 事件。这条记录来自原始开发仓库的 `TASKS.md` 内部验收记录，**该文件未随 GitHub 快照公开**，所以在公开仓库里查不到原始出处。它只是单次真实调用记录，不是正式性能基准，也不代表当前线上性能。
- **经验总结**：多一层转发就多一层不可观测性；AI 链路的错误必须能看到上游状态，否则排查只能靠猜。

### 6.3 Impulse 严格 JSON 与流式输出的冲突

- **问题背景**：既要“边生成边展示”，又要“整段结构严格校验”，两者直接矛盾。
- **原因分析**：流式过程中 JSON 永远处于“语法不完整”状态，此时任何字段都可能是半截的。
- **解决方案**：控制字段门控 + 只发布已闭合元素 + 失败熔断 + 资源上限（详见 4.5.2）。
- **技术实现**：自研 `services/impulse_json_stream.py` 状态机，46 个测试覆盖逐字符喂入、跨 chunk 中文、代理对、重复键、嵌套上限等。
- **验证结果**：流式产物与整段 `json.loads` 结果一致；任何解析失败都不会产生 `analysis_ready`。
- **经验总结**：流式不是“把响应切开发送”，而是一套独立的数据契约；能边生成边校验，靠的是把“何时可信”显式建模。

### 6.4 Deep AI 空响应的诊断与日志脱敏

- **问题背景**：线上偶发“AI 没返回内容”，前端只能显示通用错误。
- **原因分析**：HTTP 200 + 空正文有多种成因（截断、拒答、上游异常），而 SDK 不暴露足够信息。
- **解决方案**：不做原因猜测，改为记录可观测元数据并脱敏；`finish_reason=length` 单独归类为“被截断”。
- **技术实现**：`services/ai.py:874-924` 的结构化 warning；`_diagnostic_identifier` 脱敏；换行注入拦截。
- **验证结果**：19 个测试，含“日志不含密钥/对话/Cookie”“不可信元数据不能注入日志”。
- **经验总结**：可观测性要在写代码时就设计，事后加日志往往已经丢了关键字段；而“记录”和“泄露”只差一个脱敏函数。

### 6.5 Quick 自动创建行动与产品原则冲突，最终回退

- **问题背景**：早期实现是 Quick 确认后把结果写入“我的行动”。
- **原因分析**：这违背“只有用户明确操作才创建行动”——Quick 的确认是情绪落定，不是执行承诺。
- **解决方案**：`4b5e34d` 移除自动写入，改为仅页面反馈。
- **技术实现**：`QuickDecisionView.vue:222 confirmDecision` 只弹提示；接口层本就没有数据库依赖。
- **验证结果**：`test_isolation.py::QuickDoesNotPersistTests` 断言零写入；README 同步声明“Quick 确认不创建待办”。
- **经验总结**：删除已实现的功能比新增更难，但原则优先；同时这也留下了一处 PRD 与实现不一致，需要诚实标注。

### 6.6 引入账号体系后，幂等键与数据隔离的调整

- **问题背景**：阶段 0 决策是“匿名优先，不做登录”，5.3 才引入账号。
- **原因分析**：原唯一键 `(session_id, client_request_id)` 在同一浏览器换账号后会串号。
- **解决方案**：0005 迁移把唯一键改为 `(user_id, client_request_id)`，并补前端缓存隔离。
- **技术实现**：`test_isolation.py` 24 项 + `todoStoreIsolation.test.ts` 5 项覆盖。
- **验证结果**：同会话换账号的重放请求返回 404，不再命中他人记录。
- **经验总结**：数据模型的后置变更成本远高于前置设计，尤其在唯一键这种“长在数据里”的约束上。

### 6.7 Todo 乐观锁与编辑冲突处理

- **问题背景**：两个标签页同时编辑同一条行动，后保存的会静默覆盖前一个。
- **原因分析**：无版本概念，更新语句不带前置条件。
- **解决方案**：`version` 自增 + `If-Match` 强 ETag；缺头 428、冲突 409。
- **技术实现**：`services/todo.py:275 patch_todo` 在 UPDATE 条件中带 `version`；前端 `useTodoStore.isVersionConflict()` 捕获后重拉。
- **验证结果**：`test_todo_edit.py` 10 项，含“冲突不写库”“他人不可编辑 404”“不可信 Origin 403”。
- **经验总结**：乐观锁的难点不在后端，而在前端“冲突后不能丢用户输入”。

### 6.8 首次 Railway 部署失败与同源托管方案

- **问题背景**：Railway 报 `Script start.sh not found` 与 `Railpack could not determine how to build the app`。
- **原因分析**：仓库根目录没有 `package.json`、`requirements.txt`、`Dockerfile`，Railpack 在 monorepo 根上无法判断入口。
- **解决方案**：新增两阶段 `Dockerfile`，并在 FastAPI 中挂载前端静态文件与 SPA 回退（方案取舍见 3.7）。
- **技术实现**：`main.py:54-71` 的 `/assets` 挂载 + `serve_spa`；`api/` 前缀显式排除；`resolve()` 后校验父目录防穿越。
- **验证结果**：本地用临时 dist 做了 6 项验证，其中三项最关键——`/api/v1/nope` 必须返回 JSON 404 而不是页面、目录穿越返回 index 而不是源码、dist 缺失时自动跳过静态托管。线上部署成功。
- **经验总结**：部署问题最好在项目第一天就暴露；功能全做完再碰部署，会把“配置问题”放大成“架构返工”。

### 6.9 Git、Windows 文件占用与 GitHub 网络问题

这类问题不属于产品代码缺陷，单独列出以免被包装成“技术创新”。

- **现象一**：`git add/commit` 间歇报 `index.lock: Permission denied`。同一时刻 ACL 正常、手工创建文件正常、只读命令从不失败 → 判断为杀毒软件实时防护与 IDE Git 集成叠加造成的瞬时写入拦截。处理方式是限次重试，未删除锁文件、未改 ACL。
- **现象二**：`npm ci` 报 `operation was rejected by your operating system`（-4048），前端构建无法在本机完成；最终由容器内构建完成验证。
- **现象三**：`git fetch/push` 报 `Recv failure: Connection was reset`。同刻 DNS 解析正常、443 连通、`Invoke-WebRequest` 返回 200，仅 git smart-HTTP 被重置 → 属链路级间歇阻断。处理方式是限次重试并记录原始错误。
- **现象四**：push 时提示 `Everything up-to-date`，实为 IDE 的 Git 集成在提交后自动推送。

**经验总结**：环境问题要单独归因，不要混进“技术难点”；同时要能证明自己是环境问题——ACL、连通性、只读命令三项对照就是最有效的证据链。

---

## 7. 测试体系与质量控制

### 7.1 规模

| 层 | 文件数 | 用例数 | 运行方式 |
| --- | --- | --- | --- |
| 后端 | 10 | 264 | 标准库 `unittest` + `TestClient`，按 `backend/tests/test_*.py` 发现用例 |
| 前端 | 12 | 112 | Node 内置 `node:test`，`npm test`（`node --test "tests/*.test.ts"`） |

后端分布：`test_impulse_review 75`、`test_impulse_json_stream 46`、`test_ai_context 30`、`test_auth 25`、`test_isolation 24`、`test_deep_empty_response 19`、`test_quick_decision 15`、`test_todo_source 14`、`test_todo_edit 10`、`test_cors 6`。

前端分布：`quickDecisionOutcome 34`、`impulseStreamApi 17`、`impulseTodoDraft 13`、`todoEditPage 10`、`deepDraft 9`、`deepTodoDraft 8`、`quickDecisionReason 7`、`todoStoreIsolation 5`、`deleteTodoStore 3`、`editTodoStore 2`、`impulseReviewApi 2`、`quickDecisionApi 2`。

### 7.2 关键设计

- **测试不连真库**：后端测试用 `patch('pymysql.connect', side_effect=AssertionError(...))` 禁止真实连接，并用 `RecordingSession` 记录 SQL。好处是 264 个用例能秒级跑完，且断言可以深入“SQL 里有没有 user_id”。
- **负向测试优先**：越权 404、冲突 409、缺头 428、未登录 401、不可信 Origin 403，全部有用例；而不是只测 happy path。
- **安全相关测试**：日志脱敏、日志注入、重复键、截断 JSON。
- **并发与幂等**：1062 唯一键冲突、1451 外键冲突、同键重放、异内容冲突都有专门用例。

### 7.3 历史本地验收（明确限定）

README 记录：**2026-12-21 后端 264 项、前端 112 项全部通过，TypeScript 检查与生产构建通过**。

这是**历史本地验收记录**，不等于当前线上状态，也不代表自动化测试在线上运行——项目**没有 CI**，测试全部依靠本地手动执行。

### 7.4 尚未完成的测试（如实披露）

| 缺口 | 现状 |
| --- | --- |
| 真实 MySQL 迁移完整验收 | `upgrade → downgrade → upgrade` 未在真实库跑通 |
| 真实浏览器双账号端到端 | 未执行自动化 E2E |
| Impulse 页面层自动化测试 | **完全没有**（测试运行器无法编译 `.vue`，未引入 vitest/jsdom） |
| 性能与并发压测 | 无任何压测脚本或结果 |
| CI 流水线 | 无 `.github/`，无任何工作流 |
| 公网 SSE 稳定性 | 仅有单次人工验证，无长时压测 |

---

## 8. Docker 与 Railway 部署实践

### 8.1 部署形态

- 一个应用服务（FastAPI 同源托管页面 + API）+ 一个平台托管 MySQL。
- 公网地址：<https://actum-production.up.railway.app>
- HTTPS 证书、域名、休眠策略、日志查看均由平台提供；**日志轮转、监控告警、备份策略不随部署自动具备**。

### 8.2 多阶段构建

```mermaid
flowchart LR
    subgraph S1["阶段一 node:22-alpine"]
        A1["COPY package.json + package-lock.json"] --> A2["npm ci"] --> A3["COPY frontend/"] --> A4["npm run build → dist"]
    end
    subgraph S2["阶段二 python:3.11-slim"]
        B1["COPY requirements.txt"] --> B2["pip install --no-cache-dir"] --> B3["COPY backend/"] --> B4["COPY --from=S1 dist"]
    end
    A4 --> B4
    B4 --> C["CMD 启动"]
```

启动命令的完整内容：

```sh
alembic upgrade head && exec uvicorn app.main:app --host 0.0.0.0 --port ${PORT:-8000}
```

三个关键点：

1. **依赖先复制、代码后复制**：依赖清单不变时命中缓存，不重复安装。
2. **`alembic upgrade head` 放在启动命令里**：靠 `alembic_version` 判断，重复启动不会重复迁移。
3. **`exec` 启动 uvicorn**：让进程成为 PID 1，平台的 SIGTERM 才能传到应用，避免“停不下来只能强杀”。

### 8.3 前端静态托管与 SPA 回退

- `STATIC_DIR` 默认指向 `ROOT_DIR/frontend/dist`，可用环境变量覆盖。
- `/assets` 用 `StaticFiles` 单独挂载（Vite 产物带哈希）。
- 其余路径走 `serve_spa`：先查文件存在且解析后仍在 `STATIC_DIR` 内，否则回退 `index.html`，从而支持 History 模式刷新。
- `api/` 前缀被显式排除，保证 `/api/v1/xxx` 不会返回 HTML。
- dist 不存在时整段跳过，本地只跑后端不受影响。

### 8.4 环境变量映射

后端只认 `DB_*` 这组离散变量（`DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD`、`DB_CHARSET`），**不识别** `DATABASE_URL`，也不识别平台注入的 `MYSQL*` 变量。因此在平台上必须用引用方式把 `DB_*` 映射到 MySQL 服务的对应变量。

其余需要关注的是 `APP_ENV=production`（触发安全 Cookie 默认值）与 `CORS_ALLOWED_ORIGINS`（必须是线上精确 Origin，否则所有写操作 403）。这些只列变量名与规则，本文不记录任何实际值。

### 8.5 首次部署问题与解决

| 现象 | 原因 | 解决 |
| --- | --- | --- |
| `Script start.sh not found` | 无启动脚本 | 由 Dockerfile 的 `CMD` 承担启动 |
| `Railpack could not determine how to build the app` | 根目录无可识别入口 | 新增根 `Dockerfile`，平台自动切换为 Docker 构建 |
| 页面 404 / 刷新子路由 404 | 静态托管缺失 | 加 `/assets` 挂载 + SPA 回退 |
| 写操作 403 | `CORS_ALLOWED_ORIGINS` 未含线上 Origin | 生成域名后回填并重新部署 |

---

## 9. 开发者贡献与 AI 协作模式

### 9.1 真实开发节奏

- 原始开发仓库：**109 次提交，2026-11-18 → 2026-12-14**，另有至 12-21 的未提交成果（账号体系、删除、前端隔离、编辑冲突、空响应修复）。
- 公开发布仓库：为脱敏与隐私重新初始化，**5 次提交**，根提交一次性纳入 153 个文件。**它的历史不代表开发过程**，真实演进只在原始仓库。

### 9.2 各角色分工（如实区分）

| 角色 | 具体内容 |
| --- | --- |
| 产品设计与需求决策 | 三模式划分、六条设计原则、“AI 不替用户决定”的落地方式、MVP 边界（排除社交/排行榜/积分）、Quick 自动建行动的回退决策 |
| 技术方案与架构决策 | 匿名会话 → 账号体系的演进、幂等键作用域调整、流式 + 严格校验的冲突解法、单服务同源部署方案的选择 |
| AI 辅助编码 | 页面组件、服务层、测试、迁移、部署文件均有 AI 参与生成；**无法从仓库证据区分手写与生成的比例，标注待确认** |
| 测试、审查与验收 | 逐项验收、要求可复现证据、对 AI 输出做纠偏（如 Quick 回退、TECH/PRD 不一致的识别） |
| 部署与环境配置 | Railway 项目搭建、MySQL 变量映射、域名与 CORS 回填、Docker 构建排错、网络与文件锁问题的归因 |

### 9.3 如何控制 AI 辅助开发的质量

三份规则文件构成了一个可复用的协作框架：

1. **`RULES.md` 把“完成”定义成可验证**：明确规定“不得仅凭代码已生成声称任务完成，必须提供可复现的验证结果”；改动前必须阅读相关文档，改动中最小变更，改动后跑测试并更新文档。
2. **任务拆解到“一次一个小任务”**：`TASKS.md` 用 `[ ] / [~] / [x] / [!]` 四态管理，每个任务完成即验证、即更新状态。109 次提交、日均约 4 次，是这个粒度的直接结果。
3. **测试作为审查手段**：AI 写完后不是“看着对”就过，而是要求补回归测试。空响应 19 项、JSON 流 46 项、隔离 24 项，都是这么长出来的。
4. **文档与代码冲突时以代码为准**：本案例如实列出了 TECH 滞后于 0005、PRD 阶段 0 结论失效等差异，而不是让文档“看起来一致”。

---

## 10. 当前不足与后续规划

### 10.1 安全

| 项 | 状态 |
| --- | --- |
| 服务端限流 / 费用配额 / 并发上限 | **未实现**（登录、注册、AI 调用均可高频触发） |
| 生产安全审计 | **未进行** |
| 全局异常日志的 SQL 参数泄露风险 | 已知，**未收敛验证** |
| 生产库最小权限账号与迁移账号分离 | 文档要求，**未落实证据** |
| 健康检查覆盖依赖就绪 | 仅检查进程，**未覆盖数据库与上游** |
| Cookie `SameSite=Lax` 跨站场景 | 未验证；当前靠同源部署规避 |

### 10.2 数据

| 项 | 状态 |
| --- | --- |
| 90 天到期 | **只有查询过滤**，无物理清理定时任务 |
| 备份与恢复演练 | **未做** |
| 完整删除策略 | 单条删除已实现，账号级删除未实现 |
| `result_source` 写死 `mock` | 已知 bug，**未修** |
| 密码找回 / 邮箱验证 / 账号注销 / 数据导出 | **未实现** |

### 10.3 可观测性与运维

| 项 | 状态 |
| --- | --- |
| 日志轮转 | 未配置 |
| 监控与告警 | 未配置 |
| CI 自动化 | 无 |
| 灰度 / 回滚预案 | 无；迁移在容器启动时执行，失败即启动失败 |
| 公网 SSE 长连接稳定性 | 仅单次人工验证 |

### 10.4 功能与体验

| 项 | 状态 |
| --- | --- |
| Quick 转待办 | 未实现（PRD 要求，主动回退） |
| 手动创建行动页 | 未实现 |
| 历史决定筛选、阶段复盘模板 | 未实现 |
| 提醒 | 未实现 |
| Impulse 页面自动化测试 | **空白** |
| 移动端 | 仅基础响应式，未纳入验收 |

### 10.5 优先级建议

1. **限流 + 费用上限**：直接对应真实费用风险，最优先。
2. **异常日志脱敏收敛 + 健康检查覆盖数据库**：成本低、收益直接。
3. **备份与恢复演练**：数据类项目没有备份等于没有上线。
4. **CI + Impulse 页面测试**：把“本地手动验收”变成可重复验证。
5. **性能与 SSE 压测**：验证 120 秒时限与长连接在弱网下的表现。

---

## 11. 项目总结

### 11.1 产品层面

最大的收获不是“做了三个 AI 页面”，而是学会把一句原则翻译成代码约束：当“AI 不替用户决定”落到实现上，它会变成“分析接口不注入数据库依赖”“唯一键挂在行动上”“确认后才写入”这些具体设计。原则只有落成约束才算数。

### 11.2 AI 工程层面

三个具体经验：

1. **流式输出是一套独立契约**，不是“把响应切开”。要有门控、闭合判断、失败熔断，还要前后端约定终态双条件，否则会出现“看起来成功但数据不全”。
2. **模型能说什么与系统规定什么必须分开**。`id`、`motives_note`、`result_source` 由后端注入，模型输出即拒绝，这样前端渲染逻辑才不会被模型的自由发挥破坏。
3. **AI 链路的可观测性要在写代码时设计**。空响应诊断之所以难，是因为最初的日志里没有 `finish_reason`、没有返回模型、没有 refusal 标记。

### 11.3 全栈架构层面

- **同源单服务**这个决定，把一个跨域 + Cookie + 两套部署的问题压缩成不到 20 行静态托管代码，是性价比最高的一次取舍。
- 真正的复杂度集中在“数据归属”上：`user_id` 四层隔离、复合外键代管子表、幂等键作用域随账号迁移，任何一层漏掉都会变成越权或串号。
- 乐观锁的价值不在后端（一条带版本的 UPDATE），而在前端“冲突后不丢用户输入”。

### 11.4 部署交付层面

从“本地能跑”到“公网能打开”，中间隔着的不是一次 push，而是：容器化、端口适配、迁移时机、静态托管、SPA 回退、环境变量映射、HTTPS 与 CORS 白名单。这些都属于“没人告诉你要做，但不做就上不了线”的部分。

### 11.5 需要如实保留的边界

- 公网可访问 ≠ 通过生产验收：安全审计、备份恢复、性能压测均未进行。
- 大量代码由 AI 辅助生成，具体比例无法从仓库证据确认。
- Impulse 页面层没有自动化测试，是当前最大的质量盲区。
- 本地 MySQL 8.0.27 与线上实例版本不同，兼容性未专门验收。

---

## 附录 A：待确认事项

| # | 事项 | 原因 |
| --- | --- | --- |
| 1 | 线上功能是否全部通过 | 仓库内无部署日志、截图或验收记录归档 |
| 2 | 生产环境实际配置值 | 本文不读取 `.env` |
| 3 | 迁移在线上库的实际执行状态 | 代码无法反映运行时状态 |
| 4 | `result_source="mock"` 是有意还是遗留 | 与 TECH 契约不一致，无注释说明 |
| 5 | `_get_client()` 是否计划下线 | 已无调用方 |
| 6 | 手写代码与 AI 生成代码的比例 | 仓库无 authorship 信息 |
| 7 | 本地 MySQL 8.0.27 与线上实例的兼容性 | 未做专门验收 |

## 附录 B：关键文件索引

| 主题 | 路径 |
| --- | --- |
| 应用入口与静态托管 | `backend/app/main.py` |
| 认证与会话 | `backend/app/services/auth.py`、`session.py`、`backend/app/api/deps.py` |
| AI 与 SSE | `backend/app/services/ai.py`、`services/impulse_json_stream.py` |
| 数据模型 | `backend/app/models/`（六张业务表） |
| 迁移 | `backend/alembic/versions/0001_initial.py` … `0005_users_auth.py` |
| 前端 API 层 | `frontend/src/api/http.ts`、`impulseStream.ts`、`deepTalk.ts` |
| 前端隔离 | `frontend/src/composables/useTodoStore.ts`、`utils/deepDraft.ts` |
| 部署 | `Dockerfile`、`.dockerignore`、`.env.example` |
| 测试 | `backend/tests/`（10 文件 264 项）、`frontend/tests/`（12 文件 112 项） |
