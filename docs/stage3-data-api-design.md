 # 阶段 3.1 数据与接口设计评审稿
+

> 状态：**第六轮评审稿，待产品负责人批准；不作为实现或迁移依据**
> 日期：2026-11-30  
> 阶段 2 冻结基线：`32e7d06`  
> 范围：匿名会话、完整实体关系、首批 Todo 数据与 API、资源隔离、第一次迁移范围。  
> 明确不含：业务代码、数据库建表、Alembic 文件或迁移执行、真实 AI、阶段 2 功能调整。
>
> 当前契约附注（2026-12-21）：正文保留首迁与匿名会话阶段的历史设计。`0005_users_auth` 后，个人数据访问以 `user_id` 为边界；Todo、Decision 的幂等唯一键分别为 `(user_id, client_request_id)`，Progress 为 `(todo_id, client_request_id)`，且 Progress 重放联查 Todo 校验当前账号。后文首迁唯一键仅作历史记录，各条目同时标明当前契约。

## 1. 阶段目标与边界

阶段 3 解决「用户确认过的行动无法保存和继续」的问题。第一条纵向链路为：

**快速决定 → 用户明确确认 → 后端创建 Todo → 我的行动读取与更新 → 刷新后恢复。**

约束：

- 快速决定的随机结果与朋友式理由继续保持前端 Mock；本阶段不改变其生成逻辑。
- 只有用户确认才创建 Todo；`no` 方向不创建，重新抽取不创建。
- 能力卡片待上述链路验收后接入，且必须关联真实任务或成果。
- 不登录、不跨设备同步、不接 DeepSeek、不申请密钥、不产生模型费用。
- 本文是设计提案；涉及保留期限、字段和迁移范围的内容均需逐项批准。

## 2. 匿名会话机制

### 2.1 标识与凭据

采用「数据库内部会话 ID + 浏览器不透明凭据」双层标识：

| 项目 | 设计 |
| --- | --- |
| 内部 `session_id` | UUID，仅作为资源归属主键，不作为浏览器凭据 |
| 浏览器凭据 | 后端生成的至少 256 bit 随机 token，使用 base64url 编码 |
| 数据库存储 | 只保存 token 的 SHA-256 哈希，不保存明文 token |
| Cookie | `shinian_session`，`HttpOnly`、`SameSite=Lax`、`Path=/` |
| Secure | 生产环境开启；本地 HTTP 开发环境可关闭 |
| 前端 JS | 不读取、不生成、不保存 token，不放入 `localStorage` |

### 2.2 Cookie 属性、签发与续期

Cookie 完整属性：

| 属性 | 规则 |
| --- | --- |
| 名称 / 值 | `shinian_session=<opaque-token>`；值只含随机 token，不含 `session_id` 或业务数据 |
| Domain | 不设置，保持 host-only，不向父域或子域共享 |
| Path | `/` |
| HttpOnly | 始终开启，禁止前端 JS 读取 |
| Secure | 生产环境开启；仅本地 HTTP 开发环境可关闭 |
| SameSite | `Lax` |
| Max-Age | `7776000` 秒（90 天），优先于 `Expires` |
| Expires | 与服务端 `expires_at` 一致的 UTC 时间 |

签发与续期规则：

- 首次访问业务 API 时，如果没有有效 Cookie，由后端签发会话并在响应中设置 Cookie；`GET /api/v1/health` 不创建会话。
- 服务端在每个业务请求中校验 token 哈希和 `expires_at`。会话剩余有效期大于 45 天时，不执行续期或发送 `Set-Cookie`；`last_seen_at` 最多每小时更新一次。
- 剩余有效期小于等于 45 天时，将服务端 `expires_at` 延长为当前时间 + 90 天，并用**原 token** 重新发送 Cookie，同步更新 `Max-Age` 与 `Expires`。续期更新必须附带 `deletion_requested_at IS NULL` 条件，**不得清除或覆盖该删除标记**；已被标记主动删除的会话不再续期。
  - **与清理的锁协调（明确事务步骤）**：会话续期与自然过期清理、主动删除遵守统一的会话行锁规则（先会话行、后业务资源）。续期必须按以下顺序在单个事务内执行，禁止以单条 `UPDATE` 省略前置锁定，也禁止先读后写：
    1. 开启事务。
    2. 对 `anonymous_sessions` 目标行执行 `SELECT ... FROM anonymous_sessions WHERE id = :sid FOR UPDATE`，取得**排他锁**。
    3. **取得排他锁之后**才读取当前时间 `now`，不得使用请求入口或等待锁之前计算的时间。
    4. 在锁内重新检查 `deletion_requested_at IS NULL` 且原 `expires_at > now`；仅两项均满足才允许续期，否则进入第 5 步。续期 `UPDATE` 只延长 `expires_at` 并以原 token 重发 Cookie，不得清除或覆盖 `deletion_requested_at`。
    5. 不满足时不得续期旧会话；结束当前事务并释放旧会话行锁，再按本节既定匿名会话规则签发新会话。
    6. 满足续期条件时，执行续期更新并提交事务。
  - **不激活已过期会话**：仅当上述两项在锁内同时成立时才续期；若原会话已过期或已被标记删除，即使请求入口处曾通过初步校验，也**不得重新激活旧会话**，应按本节的匿名会话规则签发新会话。
- 续期不更换 token、不更换 `session_id`，也不延长任何业务数据的固定 90 天保留期。
- Cookie 丢失、过期、伪造或对应会话已失效时，签发全新的随机会话和 token；不得恢复旧会话或把旧数据并入新会话。
- 设置或刷新匿名 Cookie 的响应使用 `Cache-Control: no-store`，避免共享缓存保存身份响应。
- 匿名身份不提供找回能力，这是不登录、不跨设备同步的既定限制。
- 多个标签页在尚无 Cookie 时并发首次访问，可能各自签发独立会话；边界与前端协调策略见第 7 节，不为此引入新的身份体系。
- 修改类请求校验同源 `Origin`，并只接受 JSON；SameSite 不单独作为全部 CSRF 防护。

### 2.3 跨域与 Cookie 协同

前提：Cookie 必须是第一方。生产环境前端与 API 部署在同一站点（同一 eTLD+1，例如 `www.example.com` 与 `api.example.com`）；开发环境前端与后端必须使用**一致的 hostname**（例如都用 `localhost`，或都用 `127.0.0.1`），仅端口不同，不得前端用 `localhost`、后端用 `127.0.0.1` 混用，否则 Cookie 因 host-only 不匹配而无法随请求发送。不得依赖第三方 Cookie，也不得以放宽 Cookie 域的方式绕过同站限制。现有 SameSite、Cookie 与 CORS 设计不变。

- CORS 来源采用**精确白名单**，由配置提供，只允许开发环境的 `http://127.0.0.1:5173`、`http://localhost:5173` 和生产的一个 HTTPS 源；禁止 `*`、禁止后缀匹配或正则通配。
- 命中白名单时回显该 `Origin`，并返回 `Access-Control-Allow-Credentials: true` 与 `Vary: Origin`。未命中时不返回 CORS 允许头。
- 预检允许方法：`GET, POST, PATCH, DELETE, OPTIONS`；允许请求头：`Content-Type, Idempotency-Key, If-Match, X-Request-ID`；暴露响应头：`X-Request-ID, ETag`；`Access-Control-Max-Age: 600`。
- 修改类请求（`POST`、`PATCH`、`DELETE`）在业务处理前校验 `Origin`：缺失或不匹配一律返回 `403 ORIGIN_NOT_ALLOWED`，即使 Cookie 有效也不得继续；`GET` 请求允许无 `Origin`。
- 身份只来自 Cookie，不接受 `Authorization`、自定义身份头或请求体中的会话标识。
- 前端 `fetch` 必须使用 `credentials: "include"`，不得读取 Cookie 或 token。
- 错误响应（含 4xx / 5xx）同样必须携带 CORS 头，否则前端只能看到网络错误而无法展示真实原因。
- 反向代理必须保留 `Set-Cookie`、`Cookie` 与 `X-Request-ID`，不得改写 Cookie 域或路径。

### 2.4 保留期、外键与删除

区分「会话有效期」和「单条数据保留期」：

- 会话：90 天未活动后失效，滑动续期。
- Decision、Conversation、Message、Todo、Progress、GrowthCard：各自从创建时起保留 90 天，更新内容不延长保留期。
- 90 天按 `90 × 24 小时` 计算，不等同于自然三个月。例如 `2026-11-30T08:00:00Z` 创建的数据，`expires_at` 必须为 `2027-02-28T08:00:00Z`。
- **会话不是保留期父资源**：业务资源自身按其创建时间计算 90 天保留期，但不得晚于其业务父资源的到期时间；匿名会话过期只影响可访问性，**不缩短**业务资源的保留期，所属会话已过期时业务资源仍保留到自身 `expires_at`，**不得**被提前删除。业务资源之间的继承规则见下条，本项不改变该规则。
- **保留期继承**：仅适用于「业务资源 → 业务资源」层级。子资源的 `expires_at` 取自身创建时间 + 90 天与父资源 `expires_at` 中较早者；此时**子资源 `expires_at` 一律不得晚于其父资源的 `expires_at`**。
  - `conversations.expires_at = min(自身创建 + 90 天, 来源 decision.expires_at)`（来源于 Decision 时；用户直接创建的 Conversation 无父资源，取自身创建 + 90 天）
  - `todos.expires_at = min(自身创建 + 90 天, 来源 decision.expires_at)`（关联 Decision 时启用；首迁 Todo 暂无 `decision_id`，取自身创建 + 90 天，后续迁移补充外键后启用继承）
  - `messages.expires_at = min(自身创建 + 90 天, 所属 conversation.expires_at)`
  - `progress.expires_at = min(自身创建 + 90 天, 所属 todo.expires_at)`
  - `growth_cards.expires_at = min(自身创建 + 90 天, 来源 todo 或 progress 的 expires_at)`
  - 由此保证业务子资源不会晚于其业务父资源到期；会话层级不受此约束，会话过期后其下未到期资源仍按「到期物理清理」保留到各自到期。
- **外键行为**：一律 `ON DELETE RESTRICT`，禁止 `ON DELETE CASCADE` 与 `ON DELETE SET NULL`。数据库层不允许出现孤儿记录，也不允许删除会话时隐式带走仍然有效的数据。
- **会话全量删除**（用户主动删除全部数据）：按「子 → 父」顺序显式硬删除：`growth_cards → progress → messages → conversations → todos → decisions → anonymous_sessions`。首迁只有 `todos` 与 `anonymous_sessions`，其余表在各自迁移后按同一顺序纳入。该实体顺序为**强制顺序**：必须先删尽某父资源的全部子资源，才能删除该父资源；服务层删父前确认无残留子行，`ON DELETE RESTRICT` 仅作最后防线，不得打乱顺序或依赖数据库级联。
  - **可区分标记（区分主动删除与自然过期）**：主动删除开始时，先在独立事务中执行 `UPDATE anonymous_sessions SET deletion_requested_at = :now, expires_at = :now WHERE id = :sid AND deletion_requested_at IS NULL` 并提交。`deletion_requested_at IS NOT NULL` 即表示「用户主动全量删除」，与自然过期的 `expires_at <= now` 语义区分开；该标记一旦写入，不可被普通续期或业务写入清除，只能随会话行最终删除而消失。
  - **主动删除的清理语义**：`deletion_requested_at IS NOT NULL` 时，删除该会话**全部子资源，不看子资源自身 `expires_at`**（用户明确要求删除，未到期数据也应删除），子资源删尽后再删除会话行。
  - **事务边界**：以「批次」为事务单位，每批删除不超过 500 行，批次内的多条 `DELETE` 共享一个事务，批次结束即提交；不存在覆盖全部数据的单个大事务。
  - **失败与部分成功**：任一批次失败时，该批次事务回滚（本批未删除），但此前已提交批次的数据**已经物理删除、不可恢复**；操作必须如实报告「部分成功」，不得声称整体无副作用或整体回滚。
  - **重试与幂等恢复**：失败后停止并告警，不做无限静默重试；再次清理时依据持久化的 `deletion_requested_at` 标记继续全量删除，由于已删除行不再存在，`DELETE` 命中 0 行即为空操作，因此从断点续跑是幂等的，不会重复删除或产生重复错误。**只要会话行仍存在，标记就不会丢失，失败后可无损恢复为全量删除，不会被误判为自然过期而漏删未到期数据。**
  - **与在途写入的协调**：失效或主动删除必须先通过 `UPDATE anonymous_sessions ...` 取得会话行**排他锁**并提交失效标记，之后才允许开始分批清理；业务写入侧必须按下一条「写入与会话失效的协调」以 `SELECT ... FOR SHARE` 守卫，保证失效提交后不再有该会话的写入能成功提交。
  - 本功能不在 3.1 实现，不在本阶段新增删除任务表或提前编码；仅在此明确未来实现必须遵守的事务与冲突规则。
- **到期物理清理（自然过期）与失败恢复**：仅处理 `deletion_requested_at IS NULL` 且 `anonymous_sessions.expires_at <= now` 的会话。清理某个会话前，必须先在当前事务内对 `anonymous_sessions` 该行执行 `SELECT ... FOR UPDATE` 取得**排他锁**，锁定后**重新确认** `expires_at <= now` 且 `deletion_requested_at IS NULL`，确认通过才开始清理，不通过则跳过该会话。清理**以各子资源自身 `expires_at` 为准**：只删除 `expires_at <= now` 的子资源，保持「子 → 父」实体顺序，**不得删除尚未到期的子资源**。会话仍有未到期子资源时，**保留会话行作为「到期墓碑」**，下一轮扫描继续处理；该会话全部子资源删尽后才删除会话行（此时 FK `RESTRICT` 才放行），既避免孤儿也无需级联。墓碑期间会话已不可用于任何业务 API（`expires_at <= now` 即拒绝），数据不可读不可写，但按各自期限保留满 90 天。事务边界、失败回滚与重试规则与主动删除一致（每批一个事务、失败如实报告部分成功、续跑幂等）。`RESTRICT` 是最后防线，服务层删父前必须确认子资源已删尽，不能把外键报错当作正常跳过。
- **写入与会话失效的协调（所有创建/修改业务资源的请求）**：业务写入必须在同一事务内先对会话行执行 `SELECT expires_at, deletion_requested_at FROM anonymous_sessions WHERE id = :sid FOR SHARE` 锁定读取；**必须在取得该共享锁之后才读取或计算 `now`**，不得使用等待锁之前缓存的旧时间；确认 `expires_at > now` 且 `deletion_requested_at IS NULL` 后才执行业务写入，并在同一事务提交；任一条件不满足即拒绝（会话失效或删除中返回 401，归属异常返回 404），**不得用请求入口的一次性校验替代该锁定读取**。
  - **统一锁顺序**：会话续期、自然过期清理、主动删除、业务写入一律「先会话行、后业务资源」，不得反向加锁，以避免死锁。
  - **串行化语义**：业务写入持有会话行共享锁期间，失效或删除对该行的 `UPDATE`（排他锁）必须等待其事务结束；失效标记提交之后，任何新的业务写入的守卫读取都会看到 `expires_at <= now` 或标记非空而失败，**不再有该会话的写入能成功提交**。业务资源本身仍以单条条件 `UPDATE` 做并发控制（见第 5.3 节），**不对 `todos` 行使用 `SELECT ... FOR UPDATE`**，也不新增第二套版本机制。
  - **Progress 创建的额外锁（3.3 补充）**：Progress 创建必须在同一事务内、会话行共享锁之后，对所属 `todos` 行执行 `SELECT ... FOR SHARE` 锁定读取；取得该共享锁后再校验 Todo 状态并写入。该共享锁与 Todo 状态变更条件 `UPDATE` 的排他锁互斥，因此两者严格串行；同一 Todo 的并发进展写入仍可并行。此处只允许 `FOR SHARE`，不得升级为 `FOR UPDATE`。
- 到期数据立即不可查询、不可修改；物理清理由后续持久化任务实现并纳入验收。
- 首批 Todo API 不含单条删除接口；全量数据删除入口及清理任务需在对应持久化任务中另行验收，不在 3.1 擅自增加 UI。
- 清理任务失败必须留下可观测告警，不得静默重试到数据永久滞留。

## 3. 完整实体关系

```mermaid
erDiagram
    ANONYMOUS_SESSION ||--o{ DECISION : owns
    ANONYMOUS_SESSION ||--o{ CONVERSATION : owns
    ANONYMOUS_SESSION ||--o{ TODO : owns
    ANONYMOUS_SESSION ||--o{ PROGRESS : owns
    ANONYMOUS_SESSION ||--o{ GROWTH_CARD : owns
    DECISION |o--o{ CONVERSATION : originates
    DECISION |o--o{ TODO : confirms
    CONVERSATION ||--o{ MESSAGE : contains
    TODO ||--o{ PROGRESS : records
    TODO |o--o{ GROWTH_CARD : supports
    PROGRESS |o--o{ GROWTH_CARD : supports
```

### 3.1 关系说明

| 关系 | 基数与规则 |
| --- | --- |
| Session → Decision | 一个会话拥有多个决定；每个决定必须且只属于一个会话 |
| Session → Conversation | 一个会话拥有多个深度对话 |
| Decision → Conversation | Conversation 可来源于一个 Decision，也可由用户直接创建 |
| Decision → Todo | Todo 可关联一个 Decision；阶段 3 首批实现仅保存来源类型与内容快照，暂不创建 Decision |
| Conversation → Message | Message 必须属于一个 Conversation，归属经 Conversation 校验 |
| Todo → Progress | Progress 必须属于一个 Todo；`todo_id + session_id` 复合外键保证二者同会话 |
| Todo / Progress → GrowthCard | 每张 GrowthCard 必须且只能关联一个真实来源：Todo 或 Progress；复合外键与服务层共同保证同会话 |

### 3.2 实体职责与主要字段

本节用于确认关系，不等于批准所有字段立即建表。

| 实体 | 职责 | 主要字段 |
| --- | --- | --- |
| AnonymousSession | 匿名身份与归属边界 | `id`, `token_hash`, `created_at`, `last_seen_at`, `expires_at`, `deletion_requested_at` |
| Decision | 保存一次决策请求、结果及来源 | `id`, `session_id`, `mode`, `question`, `result_json`, `result_source`, `created_at`, `expires_at` |
| Conversation | 保存深度对话上下文和轮次 | `id`, `session_id`, `decision_id`, `status`, `round`, `created_at`, `updated_at`, `expires_at` |
| Message | 保存一轮用户或助手消息 | `id`, `conversation_id`, `role`, `content`, `round`, `created_at`, `expires_at` |
| Todo | 保存用户确认的行动 | 见第 4 节完整数据字典 |
| Progress | 保存真实推进记录 | `id`, `session_id`, `todo_id`, `summary`, `obstacle`, `next_step`, `occurred_at`, `created_at`, `expires_at` |
| GrowthCard | 保存用户基于真实成果创建的自评卡片 | `id`, `session_id`, `source_todo_id`, `source_progress_id`, `name`, `source_project`, `completed_at`, `achievement`, `reflection`, `proof_link`, `created_at`, `updated_at`, `expires_at` |

通用规则：

- 对外 ID 使用 UUID 字符串；时间 API 使用 ISO 8601 UTC，数据库统一保存 UTC。
- `result_source` 区分 `mock` 与 `ai`，不得把 Mock 标记为真实 AI。
- 跨实体关联除检查外键外，还必须在服务层验证同一匿名会话归属。
- 不建立 User 表，不预留登录或跨设备同步实现。

### 3.3 GrowthCard 二选一与同会话约束

该方案只属于未来 `growth_cards` / `progress` 迁移评审，不在首迁执行：

1. **二选一 CHECK**
   - `source_todo_id` 与 `source_progress_id` 均可空，但必须恰好一个非空。
   - 约束语义为：`(source_todo_id IS NOT NULL AND source_progress_id IS NULL) OR (source_todo_id IS NULL AND source_progress_id IS NOT NULL)`。
   - 两个同时为空或同时有值均拒绝，不允许仅凭 `source_project` 文案创建无真实来源的卡片。
2. **同会话复合外键**
   - `todos` 与 `progress` 都提供 `(id, session_id)` 唯一键。
   - `progress` 使用 `(todo_id, session_id)` 引用 `todos(id, session_id)`，从数据库层保证进展与 Todo 同会话。
   - `growth_cards` 使用 `(source_todo_id, session_id)` 和 `(source_progress_id, session_id)` 两组复合外键，分别引用 Todo 与 Progress 的唯一键。
   - MySQL 对含 NULL 的复合外键按可空外键处理，因此仍需第 1 条 CHECK 保证恰好一个来源非空。
3. **服务层防御与错误语义**
   - 创建或修改来源时，在同一事务内读取来源及其 `session_id`，确认属于当前匿名会话且未过期。
   - 服务层将跨会话、已过期或不存在的来源统一视为来源不存在，不泄露其他会话数据；复合外键作为最终数据库防线。
   - 修改 GrowthCard 来源时重新执行相同的二选一和同会话校验，不能只在创建时检查。
4. **保留期与删除**
   - `progress`、`growth_cards` 的 `expires_at` 按第 2.4 节继承来源，不得晚于来源到期，避免父资源到期后子资源成为无法清理的孤儿。
   - 来源外键同样使用 `ON DELETE RESTRICT`，物理删除必须先删子资源；不得依赖级联删除。

## 4. 首批 Todo 数据字典

建议物理表名：`todos`。以下为首迁候选字段，批准后冻结。

| 字段 | MySQL 类型 | 必填 / 默认 | 约束与含义 |
| --- | --- | --- | --- |
| `id` | `CHAR(36)` | 必填，无默认 | UUID 主键，由后端生成 |
| `session_id` | `CHAR(36)` | 必填 | 关联 `anonymous_sessions.id`；任何查询都以此隔离 |
| `client_request_id` | `CHAR(36)` | 必填 | 创建请求的幂等键；首迁为 `session_id + client_request_id` 唯一，0005 后当前契约为 `user_id + client_request_id` 唯一 |
| `request_hash` | `CHAR(64)` | 必填 | 规范化创建请求的 SHA-256 十六进制摘要，用于识别同键不同内容；不单独建索引 |
| `source_type` | `VARCHAR(16)` | 必填 | `quick / impulse / deep / manual`；首批前端只传 `quick` |
| `title` | `VARCHAR(80)` | 必填 | 去除首尾空白后 1–80 字；choice 使用当前选中的选项文本 |
| `goal` | `VARCHAR(500)` | 必填 | 目标说明；快速决定首批保存原问题 |
| `next_action` | `VARCHAR(200)` | 必填 | 最小下一步；choice 与正向结果均保存实际动作 |
| `due_date` | `DATE` | 可空，默认 `NULL` | API 使用 `YYYY-MM-DD`，不保存中文展示字符串 |
| `status` | `VARCHAR(16)` | 必填，默认 `todo` | `todo / doing / done / paused / dropped`，数据库 CHECK |
| `version` | `INT UNSIGNED` | 必填，默认 `0` | 乐观锁版本；每次产生实际变化时 +1，只由服务端维护 |
| `stage_label` | `VARCHAR(80)` | 可空 | 阶段目标名称 |
| `stage_completed` | `INT UNSIGNED` | 可空 | 已完成数量，0 到 `stage_total` |
| `stage_total` | `INT UNSIGNED` | 可空 | 阶段总数量，至少 1 |
| `completion_note` | `VARCHAR(1000)` | 可空 | 仅 `status = done` 时可非空；完成复盘 |
| `pause_reason` | `VARCHAR(1000)` | 可空 | 仅 `status = paused` 时可非空；暂停原因 |
| `drop_reason` | `VARCHAR(1000)` | 可空 | 仅 `status = dropped` 时可非空；放弃原因 |
| `created_at` | `DATETIME(6)` | 必填，UTC 当前时间 | 创建时间 |
| `updated_at` | `DATETIME(6)` | 必填，UTC 当前时间 | 每次成功更新时刷新，不影响 `expires_at` |
| `completed_at` | `DATETIME(6)` | 可空 | 进入 `done` 时写入；离开 `done` 时清空 |
| `expires_at` | `DATETIME(6)` | 必填 | `created_at + 90 天`，固定不续期，并建立索引 |

约束：

- 阶段目标三个字段要么全部为空，要么全部有值，并满足 `0 <= stage_completed <= stage_total`、`stage_total >= 1`。
- 三个说明列按状态互斥，由 CHECK 强制：
  - `status = done`：`completion_note` 可空，`pause_reason` 与 `drop_reason` 必须为 `NULL`。
  - `status = paused`：`pause_reason` 必须非空，`completion_note` 与 `drop_reason` 必须为 `NULL`。
  - `status = dropped`：`drop_reason` 必须非空，`completion_note` 与 `pause_reason` 必须为 `NULL`。
  - `status = todo` 或 `doing`：三列必须全部为 `NULL`。
- 创建时服务端固定 `status = todo`、`version = 0`、阶段目标与三个说明列均为空，客户端不能伪造已完成记录或历史说明。
- 状态发生变化时，服务端在同一写入中清空与目标状态无关的旧说明，不允许沿用或拼接；说明文案只在当前状态内有效，不作为历史日志。
- `is_mock` 不进入真实 Todo 表；演示数据不写入数据库。前端真实资源使用独立类型或适配结果表示非 Mock。
- 首批不添加 `decision_id`，避免在 Decision 表获批前形成无约束外键；后续通过独立评审和迁移补充。
- Progress 不嵌入 Todo JSON；首迁前由前端适配层为真实 Todo 提供空进展数组，不虚构历史记录。

### 4.1 字段职责与可写性

| 字段组 | 创建时 | PATCH 时 | 职责 |
| --- | --- | --- | --- |
| `id`, `session_id`, `client_request_id`, `request_hash` | 服务端生成或从请求头取得 | 禁止修改 | 身份、归属与幂等，不承载业务展示 |
| `source_type` | 客户端按真实来源提交 | 禁止修改 | 说明行动来源，不替代未来 Decision 外键 |
| `title`, `goal`, `next_action` | 必填 | 可单独修改 | 分别表示行动标题、目标与最小下一步；服务端 trim 后校验长度 |
| `due_date` | 可空 | 可修改或置空 | 可选截止日期，不代表创建时间或完成时间 |
| `status` | 服务端固定 `todo` | 按状态机修改 | 当前生命周期状态 |
| `version` | 服务端固定 `0` | 禁止直接修改，通过 `If-Match` 参与并发控制 | 乐观锁版本，每次实际变化 +1 |
| 阶段目标三字段 | 固定为空 | 通过完整 `stage_goal` 对象修改 | 当前量化计划；不是 Progress 历史记录 |
| `completion_note` / `pause_reason` / `drop_reason` | 固定为空 | 只能写入与目标状态对应的那一列，其余自动清空 | 按状态分列存储，杜绝跨状态复用同一段说明 |
| `created_at`, `updated_at`, `completed_at`, `expires_at` | 服务端生成 | 禁止客户端直接修改 | 生命周期时间；更新不延长 `expires_at` |

### 4.2 Todo 五态状态转换

| 当前状态 | 允许的目标状态 | 说明 |
| --- | --- | --- |
| `todo` | `doing`, `done`, `paused`, `dropped` | 可开始、直接完成、暂停或放弃 |
| `doing` | `todo`, `done`, `paused`, `dropped` | 可退回待开始、完成、暂停或放弃 |
| `paused` | `todo`, `doing`, `done`, `dropped` | 可恢复、退回、确认已完成或放弃 |
| `done` | `todo`, `doing` | 仅允许重新打开；不能从已完成直接转为暂停或放弃 |
| `dropped` | `todo` | 只能先恢复为待开始，再进入其他状态 |

- 同状态 PATCH 合法，可用于更新其他字段；只有实际字段变化才刷新 `updated_at`。
- 生成条件 UPDATE 的允许来源集合 `allowed_from` 时，**必须包含目标状态本身**（即同状态转换恒合法）；`allowed_from` 的其余元素由本表「当前状态 → 允许的目标状态」反向推导得到。状态转换表、服务端校验与条件 UPDATE 三处必须使用同一口径，不得出现表内合法但 SQL 拒绝、或 SQL 放行但表内非法的情况。
- 不在表内的转换返回 `409 INVALID_STATE_TRANSITION`，不得由客户端通过同时修改其他字段绕过。
- 状态转换以数据库中的当前状态为准，不信任客户端提交的旧状态。

### 4.3 状态说明的单一入口与分列存储

对外 API 只暴露一个 `status_note`，数据库按用途分为三列，服务层负责映射，避免同一字段在不同状态下承载互相冲突的语义：

| API `status_note` | 目标状态 | 写入列 | 其余两列 |
| --- | --- | --- | --- |
| 非空字符串 | `paused` | `pause_reason` | 置 `NULL` |
| 非空字符串 | `dropped` | `drop_reason` | 置 `NULL` |
| 非空字符串 | `done` | `completion_note` | 置 `NULL` |
| `null` 或省略 | `todo` / `doing` | 不写入 | 三列全部置 `NULL` |

- 读取时只返回当前状态对应列的值，其余列不返回；由于 CHECK 与服务端清空规则，其余列此时必然为空。
- 状态由 A 改为 B 且未提交新说明时：`todo` / `doing` 自动清空；`paused` / `dropped` 必须随同一 PATCH 提交新说明，禁止把旧状态的原因直接复用；`done` 允许不带说明。
- 保持原状态修改其他字段时，可省略 `status_note` 并沿用当前状态已有说明；显式提交 `null` 或空白串按第 5.3 节规则处理，不得留下空字符串。
- **显式 `null` 与省略的区别**（对 API 而言 `status_note` 始终是可选字段：省略＝不改动当前说明，显式 `null`＝请求清空）：

| 目标状态 | 省略 `status_note` | 显式 `null` | 空白字符串 |
| --- | --- | --- | --- |
| `paused` | 保留原 `pause_reason` | `422 VALIDATION_ERROR`（该状态要求非空说明，不允许清空） | `422 VALIDATION_ERROR` |
| `dropped` | 保留原 `drop_reason` | `422 VALIDATION_ERROR` | `422 VALIDATION_ERROR` |
| `done` | 保留原 `completion_note` | 允许，清空 `completion_note` | `422 VALIDATION_ERROR` |
| `todo` / `doing` | 无说明可保留，三列为空 | 无变化，三列保持为空 | `422 VALIDATION_ERROR` |

- 上表的「省略＝保留」仅在**当前状态与目标状态相同**时成立；从其他状态进入 `paused` / `dropped` 不得省略，必须显式提交非空说明（见本条上文）。
- **状态转换优先于 `null` 语义**：从其他状态进入 `todo` / `doing` 时，无论 `status_note` 省略还是显式 `null`，都必须清空三列说明（由状态转换规则决定）；仅当**保持**在 `todo` / `doing` 时，显式 `null` 才是「无变化」。状态转换导致的说明列清空属于服务端派生写入，与客户端是否提交该字段无关，详见第 5.3 节。
- **数据库 CHECK 排除空白说明**：`completion_note` / `pause_reason` / `drop_reason` 非空时，必须至少包含一个非空白字符。排除范围固定为六类 ASCII 空白：半角空格（`0x20`）、`\t`（`0x09`）、`\n`（`0x0A`）、`\r`（`0x0D`）、`\f`（`0x0C`）、`\v`（`0x0B`）。**存在两层转义**：MySQL 先处理字符串字面量的反斜杠转义，正则引擎再处理一次。若写成单反斜杠 `'[^ \t\n\r\f\v]'`，MySQL 会把 `\f`、`\v` 降级为普通字符 `f`、`v`（实测该字面量十六进制为 `5B5E20090A0D66765D`），反而把字母 f、v 判为非法（实测 `REGEXP_LIKE('f', ...)` 返回 `0`）。因此 CHECK 必须写**双反斜杠**：`REGEXP_LIKE(col, '[^ \\t\\n\\r\\f\\v]')`（该字面量十六进制为 `5B5E205C745C6E5C725C665C765D`）。已用 MySQL 8.0.27 实测：六类单字符与六类混合空白均返回 `0`（即不含非空白字符，正确判为非法说明），`正常文本`、`abc`、`f`、`v` 均返回 `1`，`NULL` 返回 `NULL` 由列可空性放行。**该表达式必须在目标 MySQL 8.0.27 实例上按上述六类单字符、混合空白、正常文本与 NULL 用例实际验证后才能声称通过**，不得仅凭文档措辞认为已验证。该表达式以默认 `sql_mode`（未启用 `NO_BACKSLASH_ESCAPES`）为前提：实测启用该模式后，字面量十六进制变为 `5B5E205C5C745C5C6E5C5C725C5C665C5C765D`（反斜杠被保留为两个），`REGEXP_LIKE(CHAR(12), …)` 返回 `1`，即换页符不再被排除、规则失效。因此在目标实例验证时必须同时确认 `@@sql_mode`；若启用 `NO_BACKSLASH_ESCAPES`，须改写作单反斜杠形式并用 `HEX()` 复核最终字符串内容。服务端 trim 校验使用同一六类字符集合判定空白，与 CHECK 口径一致。
- 进入或保持 `done`：首次进入设置 `completed_at`，保持 `done` 的普通编辑不改变它。
- 离开 `done`：清空 `completed_at` 并清空 `completion_note`；再次完成时生成新的完成时间。
- 状态变化不自动修改阶段目标，不强制把 `stage_completed` 写成 `stage_total`，也不在暂停或放弃时清零既有进度。
- `title`、`goal`、`next_action` 的编辑不自动改变状态或完成时间。

## 5. 业务数据 API 契约

统一前缀：`/api/v1`。请求与响应字段使用 snake_case，前端适配层负责转换为现有 `TodoItem` 所需结构。

### 5.1 创建 Todo

`POST /api/v1/todos`

请求头：

- `Content-Type: application/json`
- `Idempotency-Key: <UUID>`，必填；一次用户确认使用一个新 UUID，网络重试沿用原 UUID。

请求体：

```json
{
  "title": "恢复健身习惯",
  "goal": "逐步恢复每周运动的习惯",
  "next_action": "今天去健身房完成一次20分钟训练",
  "due_date": null,
  "source_type": "quick"
}
```

规则：

- 只接受上表字段；服务端生成 ID、状态、`version = 0` 和时间。
- 来源白名单由后端强制：首批准入配置 `TODO_ALLOWED_SOURCE_TYPES` 默认仅 `["quick"]`。请求体 `source_type` 不在白名单内（如 `impulse`、`deep`、`manual`）返回 `422 SOURCE_NOT_SUPPORTED`，不得仅依赖前端不传。数据库 CHECK 保留四个合法值，便于后续迁移时无需改表，但接口准入以配置为准。
- `Idempotency-Key` 必须是 UUID。服务端先完成字段规范化：trim 文本、统一空值与日期格式，再按 `title`, `goal`, `next_action`, `due_date`, `source_type` 固定字段集合生成 canonical JSON。
- canonical JSON 使用 UTF-8、键名固定顺序、无多余空白；对其计算 SHA-256，得到 64 位小写十六进制 `request_hash`。`Idempotency-Key`、Cookie 和服务端时间不参与哈希。
- **并发创建算法**（禁止「先 SELECT 再 INSERT」作为主流程，避免检查与写入之间的竞态）：
  1. 计算 `request_hash`，开启事务，隔离级别 `READ COMMITTED`。
  2. 会话有效性守卫：在同一事务内执行 `SELECT expires_at, deletion_requested_at FROM anonymous_sessions WHERE id = :session FOR SHARE`；仅当 `expires_at > :now` 且 `deletion_requested_at IS NULL` 才继续，否则立即拒绝（会话失效或删除中返回 401，归属异常返回 404）。这是对会话行的锁定读取，不是对 `todos` 的先查后写。
  3. 首迁直接执行带 `(session_id, client_request_id)` 唯一约束的 `INSERT`，不先查询；0005 后当前契约改用 `(user_id, client_request_id)` 唯一约束，仍不先查询。
  4. 插入成功：提交并返回 `201`。
  5. 捕获唯一键冲突（MySQL 1062）后，**必须先判断冲突来自哪个唯一索引**：首迁只有冲突索引为 `uq_todos_session_client_request`（即 `(session_id, client_request_id)`）时才进入幂等重放；0005 后当前实现仅识别 `uq_todos_user_client_request`，并按 `user_id + client_request_id` 查询。命中且 `request_hash` 相同返回首次资源 `201`，命中但哈希不同返回 `409 IDEMPOTENCY_CONFLICT`，未命中（并发到期清理等极端情况）重试一次完整插入，仍失败返回 `503 SERVICE_UNAVAILABLE`。重放前必须回滚冲突事务并开启新事务。若冲突来自其他唯一约束（如主键 `id` 或未来新增的唯一键），不得当作幂等冲突，按数据库异常处理返回 `500 INTERNAL_ERROR`，并记录可观测日志（不含敏感数据）。
  6. 死锁（1213）或锁等待超时（1205）：整个事务最多重试 2 次；`Idempotency-Key` 保证重试不会产生重复数据，耗尽后返回 `503 SERVICE_UNAVAILABLE`。
- 唯一索引是最终仲裁者；任何实现都不得在捕获冲突后直接返回成功，必须先比对 `request_hash`。
- 客户端不传 `request_hash`，服务端不得信任客户端摘要。幂等记录随 Todo 到期删除，删除后相同键可被视为新请求。
- 创建成功与幂等重放均返回 `201` 和首次创建的同一 Todo；重放不新增记录，响应保持同一资源 ID。响应头返回强 `ETag: "0"`（首版 `version = 0`）。

```json
{
  "success": true,
  "data": {
    "id": "9a4e4e07-0d36-4c4f-9d57-0d77cbdc2a2e",
    "source_type": "quick",
    "title": "恢复健身习惯",
    "goal": "逐步恢复每周运动的习惯",
    "next_action": "今天去健身房完成一次20分钟训练",
    "due_date": null,
    "status": "todo",
    "stage_goal": null,
    "status_note": null,
    "version": 0,
    "created_at": "2026-11-30T08:00:00Z",
    "updated_at": "2026-11-30T08:00:00Z",
    "completed_at": null,
    "expires_at": "2027-02-28T08:00:00Z"
  },
  "error": null,
  "request_id": "01a08f52-39e2-4c53-9618-e716f607f830"
}
```

### 5.2 查询 Todo 列表

`GET /api/v1/todos?status=doing`

- `status` 可选，仅接受五种状态；非法值返回 `VALIDATION_ERROR`。
- 只返回当前匿名会话内、未过期的数据。
- 每条数据必须返回 `version`；列表响应不返回 `ETag` 头，客户端按 `"${version}"`（如 `"0"`、`"1"`）自行构造后续 PATCH 的 `If-Match`，格式规则见第 6.1 节。
- 默认按 `created_at DESC, id DESC` 排序；前端可继续执行现有状态与截止日期展示排序。
- 首版不分页，响应使用 `items` 包装以便后续扩展；不得为了分页破坏现有统计口径。

```json
{
  "success": true,
  "data": {
    "items": []
  },
  "error": null,
  "request_id": "01a08f52-39e2-4c53-9618-e716f607f830"
}
```

### 5.3 更新 Todo

`PATCH /api/v1/todos/{id}`

可更新字段：`title`, `goal`, `next_action`, `due_date`, `status`, `stage_goal`, `status_note`。

请求头：

- `Content-Type: application/json`
- `If-Match: "<version>"`，必填，取最近一次响应的 `version` 或 `ETag`
- `Origin` 按第 2.3 节校验

```json
{
  "status": "doing",
  "stage_goal": {
    "label": "健身计划",
    "completed": 0,
    "total": 3
  }
}
```

规则：

- **并发状态更新**：对 Todo 业务字段使用单次条件更新（compare-and-set），禁止「先读 Todo 再写 Todo」两步流程，禁止把应用层缓存状态当作当前状态。这里禁止的是「业务资源的先读后写」；对**会话行**的有效性守卫使用下述 `SELECT ... FOR SHARE` 锁定读取，二者不冲突。
  - **会话有效性守卫**：在同一事务内执行 `SELECT expires_at, deletion_requested_at FROM anonymous_sessions WHERE id = :session FOR SHARE`，仅当 `expires_at > :now` 且 `deletion_requested_at IS NULL` 才继续执行后续条件 `UPDATE`；否则拒绝（会话失效 401，归属异常 404）。该共享锁使并发的会话失效/主动删除排队，失效提交后本请求的守卫读取会看到失效状态而失败，杜绝在途写入落库。
  - **事务隔离**：PATCH 全程在 `READ COMMITTED` 隔离级别的事务内执行（与第 5.1 节创建一致）。受影响行数为 0 时的回读必须看到**最新已提交状态**：`READ COMMITTED` 下每条普通 `SELECT` 都基于最新已提交快照，不会被事务开始前建立的旧快照遮蔽，因此可准确区分 no-op、`VERSION_CONFLICT` 与状态非法。对 **Todo 业务行**不使用 `SELECT ... FOR UPDATE`，也不引入第二套版本机制；会话行守卫的 `SELECT ... FOR SHARE` 见上。
  - 缺少 `If-Match` 返回 `428 VERSION_PRECONDITION_REQUIRED`；格式不是强 ETag `"<非负整数>"`（例如 `"0"`、`"1"`）返回 `422 VALIDATION_ERROR`，不做弱比较或多值协商。强 ETag 始终由当前 `version` 构造：创建时为 `"0"`，发生实际修改后递增，无变化不递增；不引入第二套版本号或令牌机制。
  - 服务端执行一条条件 `UPDATE`：`WHERE id = :id AND session_id = :session AND expires_at > :now AND version = :expected`；当请求包含 `status` 时额外附加 `AND status IN (:allowed_from)`，`allowed_from` 由第 4.2 节状态表生成且**必须包含目标状态本身**（同状态 PATCH 合法），与服务端状态校验保持同一口径。
  - 条件 `UPDATE` 只在存在**实际字段变化**时递增 `version` 并刷新 `updated_at`：`SET` 子句只写入本次请求提交的字段，`WHERE` 除版本与归属条件外，还附加「**至少一个本次 PATCH 实际提交的可写字段**与当前值不同」的谓词——未提交的字段既不参与比较也不写入；`stage_goal` 作为整体对象比较，`status_note` 映射到目标状态对应列后比较；可空字段使用空安全比较。请求提交的字段与当前值完全一致时，该谓词不成立，更新不会命中。上述「只写本次提交字段」仅指客户端提交的字段；状态转换派生的写入（清空与目标状态无关的说明列、进入 `done` 写入 `completed_at`、离开 `done` 清空 `completed_at` 与 `completion_note`）属于服务端派生变化，必须照常写入并计入「实际变化」，不得因客户端未提交该字段而被排除。
  - 受影响行数为 1：存在实际变化，提交并返回 `200` 与完整资源，`version` 已加 1，`updated_at` 已刷新，响应头返回新的强 `ETag`（值为 `"<新 version>"`）。
  - 受影响行数为 0：在同一事务内按 `id + session_id` 回读一次进行分类（对业务行不使用 `SELECT ... FOR UPDATE`，单条条件更新本身即原子操作，行锁只在该语句内存在）：
    - 不存在、已过期或跨会话 → `404 TODO_NOT_FOUND`。
    - 存在且未过期、属于当前会话，但 `version` 已与 `If-Match` 不一致 → `409 VERSION_CONFLICT`：`data` 保持 `null`，当前资源、当前强 `ETag`、当前 `version` 放入 `error.details`（见第 6.1 节），不让 `VERSION_CONFLICT` 成为 `data` 非空的例外。
    - 存在、未过期、属于当前会话、`version` 未变，且状态转换合法（含同状态）→ 请求与当前资源完全一致，判定为 **no-op**：返回 `200` 与当前资源，**不递增 `version`、不刷新 `updated_at`**，响应头 `ETag` 保持原值。
    - 存在、`version` 未变，但状态转换不合法 → `409 INVALID_STATE_TRANSITION`。
    - no-op 判定必须同时确认：资源存在、属于当前会话、未过期、版本未变化、状态转换合法；任一不满足都不得走 no-op。若并发期间版本已经变化，即使本次请求字段恰好与最新值一致，也必须返回 `409 VERSION_CONFLICT`，不得静默当作 no-op。
  - 客户端收到 `409 VERSION_CONFLICT` 后不得自动覆盖重试，必须提示用户刷新后再决定，避免静默丢失他人变更。
  - 继续使用现有 `version + If-Match` 单一乐观锁，不增加第二套版本机制；不对 **Todo 业务行**引入 `SELECT ... FOR UPDATE` 行锁方案（会话行守卫的 `SELECT ... FOR SHARE` 不在此列）。
- 至少提交一个字段，空对象返回 `422 VALIDATION_ERROR`；未知字段以及 `id`, `session_id`, `client_request_id`, `request_hash`, `source_type`, `version`, 时间字段一律返回 `422 VALIDATION_ERROR`，不静默忽略。
- `title`, `goal`, `next_action` 不接受 `null`；服务端 trim 后按数据字典校验非空和长度。`due_date` 必须为合法 `YYYY-MM-DD` 日历日期或 `null`，不额外限制过去日期。
- `status` 只接受五种精确小写值，并按第 4.2 节校验当前状态到目标状态的转换；非法转换返回 `409 INVALID_STATE_TRANSITION`。
- `stage_goal` 必须是完整对象或 `null`，不接受只含 `completed` 等部分字段的对象。对象必须且只能包含 `label`, `completed`, `total`；`label` trim 后非空，`completed` 与 `total` 必须为整数且满足 `0 <= completed <= total`、`total >= 1`。
- `status_note` 按第 4.3 节映射到对应列：与目标状态无关的其他说明列必须在同一写入中置 `NULL`；从其他状态进入 `paused` / `dropped` 必须显式提交非空说明；进入 `todo` / `doing` 时三列全部清空；空白字符串按 `422 VALIDATION_ERROR` 处理，不写入空串。显式 `null` 与省略的差异按第 4.3 节表格：`paused` / `dropped` 提交 `null` 返回 `422 VALIDATION_ERROR`，`done` 提交 `null` 清空 `completion_note`，仅在**保持** `todo` / `doing` 时提交 `null` 才视为无变化；从其他状态进入 `todo` / `doing` 时无论是否显式 `null`，一律清空三列说明。
- 进入 `done` 时服务端设置 `completed_at`，离开 `done` 时清空；客户端直接提交 `completed_at` 返回校验错误。
- 不存在、已过期或属于其他匿名会话，统一返回 `404 TODO_NOT_FOUND`。
- 实际修改返回 `200` 与更新后的完整资源（`version` +1、`updated_at` 刷新、`ETag` 更新）；无变化按 no-op 处理，规则见上「并发状态更新」，不重复递增版本或刷新时间。
- 首批 Todo API 不提供 DELETE；Progress 的创建与查询接口见第 5.4 节。（2026-12-19 增补：已新增 `DELETE /api/v1/todos/{id}`，见 5.7。）

### 5.4 Progress 接口（3.3 实施）

- `POST /api/v1/todos/{todo_id}/progress`：必须携带 `Idempotency-Key`（UUID）；请求体只接受 `summary`、`obstacle`、`next_step`，`occurred_at` 由服务端取 UTC 当前时间，不接受客户端补记历史时间。
- `GET /api/v1/todos/{todo_id}/progress`：按 `occurred_at DESC, id DESC` 返回；不提供分页、编辑与删除。
- 只允许在 `todo` / `doing` / `paused` 状态新增；`done` / `dropped` 返回 `409 INVALID_STATE_TRANSITION`，但允许查询历史进展。
- 首迁在同一会话内以 `(session_id, client_request_id)` 保证唯一；0005 后当前契约在同一 Todo 内以 `uq_progress_todo_client_request(todo_id, client_request_id)` 保证唯一，不新增 `progress.user_id`。同键同内容返回原记录（`201`），同键不同内容返回 `409 IDEMPOTENCY_CONFLICT`；请求摘要包含 `todo_id`，重放必须联查 Todo 并限定当前 `user_id`。
- `summary` trim 后必须非空且不超过 500 字；`obstacle` 不超过 500 字、`next_step` 不超过 200 字，trim 后为空统一写 `NULL`。
- `expires_at = min(创建时间 + 90 天, 所属 todo.expires_at)`。
- 创建事务在会话行共享锁之后，对所属 `todos` 行执行 `SELECT ... FOR SHARE`，取得共享锁后再校验状态并写入，保证与 Todo 状态变更严格串行；该锁与 PATCH 条件 `UPDATE` 的排他锁互斥。
- `1213` 死锁与 `1205` 锁等待超时最多重试 3 次，仍失败返回 `503 SERVICE_UNAVAILABLE`；`1215` 只属于建表阶段的 DDL 错误，不在运行期处理。

### 5.5 Decision 接口（3.4 已冻结）

本节只覆盖「深度抉择」的决策保存与查看：深度抉择页生成阶段性总结后，用户点击「保存这次决定」写入一条 Decision；「我的成长」页的「历史决定」区块读取当前会话的真实记录。快速决定、冲动拦截的保存，Conversation / Message 持久化，`todos.decision_id` 关联，以及能力卡片真实化均不在本节范围。

#### 5.5.1 通用约定

- `mode` 的数据库取值为 `quick` / `impulse` / `deep`；接口准入由后端配置 `DECISION_ALLOWED_MODES` 决定，3.4 默认仅 `["deep"]`。其他取值返回 `422 MODE_NOT_SUPPORTED`。与 Todo 的 `source_type` 一致：数据库保留后续会用的合法值，接口不提前放开。
- `result_source` 由服务端写入，3.4 固定为 `mock`（当前阶段性总结由前端 Mock 生成）。请求体不得包含该字段，传入按未知字段返回 `422 VALIDATION_ERROR`；AI 接入后由服务端切换为 `ai`。
- `session_id` 只来自当前匿名会话 Cookie。请求体不得传入，客户端提交的会话标识一律不生效并按 `422 VALIDATION_ERROR` 拒绝。
- 写入必须通过 `Origin` 白名单校验，失败返回 `403 ORIGIN_NOT_ALLOWED`；随后在同一事务内先对会话行执行 `SELECT ... FOR SHARE`，取得共享锁后才计算 `now`。会话失效或删除中返回 `401 SESSION_INVALID`。
- Decision 不可修改，不提供单条查询、分页与导出。（2026-12-19 增补：用户可删除自己的决定记录，见 5.7。）

#### 5.5.2 创建 Decision（POST /api/v1/decisions）

请求头：

- `Content-Type: application/json`
- `Idempotency-Key: <UUID>`，必填，必须是合法 UUID，否则 `422 VALIDATION_ERROR`。
- `Origin`：写入必须携带且命中白名单。

请求体示例：

```json
{
  "mode": "deep",
  "question": "要不要辞职去读研？",
  "result": {
    "tendency": "先做低成本试探，再决定是否彻底切换；不把“离开现在”当成唯一出路。",
    "reasons": [
      "你关心的不只是收入，还有成长与工作内容。",
      "在信息不足时直接切换，代价往往高于先试探。"
    ],
    "uncertainties": [
      "长期投入的可持续性，还需要看接下来几周的实际状态。"
    ],
    "next_steps": [
      "先用一个月做兼职或旁听，验证真实感受。"
    ],
    "staged_plan": "先保留现职，用 30 天完成一次小规模试探，再决定是否提交申请。"
  }
}
```

顶层字段：

| 字段 | 类型 | 必填 | 规则 |
| --- | --- | --- | --- |
| `mode` | string | 是 | 3.4 仅接受 `deep`，其余返回 `422 MODE_NOT_SUPPORTED` |
| `question` | string | 是 | 去除首尾空白后非空，长度 ≤ 300 字（与首页问题输入上限一致） |
| `result` | object | 是 | 见 5.5.4，不允许额外字段 |

请求体使用 `extra="forbid"`：出现 `session_id`、`result_source`、`id`、`created_at` 等未声明字段一律 `422 VALIDATION_ERROR`。

幂等处理（沿用 5.1 的模式）：

1. 先做字段校验与归一化，再按固定键序生成 `request_hash`（见 5.5.4），事务隔离级别为 READ COMMITTED。
2. 锁定会话行（`FOR SHARE`），锁后取 `now`。
3. 写入一行 Decision，`client_request_id` 取 `Idempotency-Key`。
4. 提交成功返回 `201` 与首次资源。
5. 唯一键冲突 1062：首迁仅 `uq_decisions_session_client_request` 进入幂等重放，0005 后当前实现仅识别 `uq_decisions_user_client_request` 并按 `user_id + client_request_id` 查询；`request_hash` 相同返回原记录（仍为 `201`，不新建），不同返回 `409 IDEMPOTENCY_CONFLICT`；按唯一键查不到时重试一次完整插入，仍失败返回 `503 SERVICE_UNAVAILABLE`。其他唯一键冲突返回 `500 INTERNAL_ERROR`。
6. 死锁 1213 / 锁等待超时 1205 最多重试 2 次，仍失败返回 `503 SERVICE_UNAVAILABLE`。

响应 `201 Created`：

```json
{
  "success": true,
  "data": {
    "id": "a1f0c5e2-7b8d-4c1e-9a2f-6d4b3c2a1f09",
    "mode": "deep",
    "question": "要不要辞职去读研？",
    "result": {
      "tendency": "先做低成本试探，再决定是否彻底切换；不把“离开现在”当成唯一出路。",
      "reasons": [
        "你关心的不只是收入，还有成长与工作内容。",
        "在信息不足时直接切换，代价往往高于先试探。"
      ],
      "uncertainties": [
        "长期投入的可持续性，还需要看接下来几周的实际状态。"
      ],
      "next_steps": [
        "先用一个月做兼职或旁听，验证真实感受。"
      ],
      "staged_plan": "先保留现职，用 30 天完成一次小规模试探，再决定是否提交申请。"
    },
    "result_source": "mock",
    "created_at": "2026-11-30T08:12:03Z",
    "expires_at": "2027-02-28T08:12:03Z"
  },
  "error": null,
  "request_id": "req_01HZX8Q3K4"
}
```

响应不返回 `session_id`、`client_request_id`、`request_hash`，也不提供 `version` / `ETag`（资源不可变）。

错误码：

| HTTP | code | 触发条件 |
| --- | --- | --- |
| 400 | `BAD_REQUEST` | 请求体不是合法 JSON |
| 401 | `SESSION_INVALID` | 会话失效或正在删除 |
| 403 | `ORIGIN_NOT_ALLOWED` | 写入未携带合法 Origin |
| 409 | `IDEMPOTENCY_CONFLICT` | 同一 Key 提交了不同内容 |
| 422 | `VALIDATION_ERROR` | 缺少/非法 Idempotency-Key、字段缺失、超长、空白项、额外字段等 |
| 422 | `MODE_NOT_SUPPORTED` | `mode` 不在 3.4 准入列表 |
| 500 | `INTERNAL_ERROR` | 非幂等唯一键冲突或其他未预期错误 |
| 503 | `SERVICE_UNAVAILABLE` | 数据库繁忙，重试后仍失败 |

#### 5.5.3 查询 Decision 列表（GET /api/v1/decisions）

- 无查询参数，3.4 不分页、不筛选。
- 只返回当前会话、且 `expires_at > now` 的记录，按 `created_at DESC, id DESC` 排序。
- 空列表返回 `200` 与 `items: []`，不是 404。
- `created_at` 由服务端生成并保留微秒精度用于排序，避免同一秒内两次保存退化为随机 UUID 排序；对外输出按现有 `to_iso` 截断到秒。

响应 `200 OK`：

```json
{
  "success": true,
  "data": {
    "items": [
      {
        "id": "a1f0c5e2-7b8d-4c1e-9a2f-6d4b3c2a1f09",
        "mode": "deep",
        "question": "要不要辞职去读研？",
        "result": {
          "tendency": "先做低成本试探，再决定是否彻底切换；不把“离开现在”当成唯一出路。",
          "reasons": [
            "你关心的不只是收入，还有成长与工作内容。",
            "在信息不足时直接切换，代价往往高于先试探。"
          ],
          "uncertainties": [
            "长期投入的可持续性，还需要看接下来几周的实际状态。"
          ],
          "next_steps": [
            "先用一个月做兼职或旁听，验证真实感受。"
          ],
          "staged_plan": "先保留现职，用 30 天完成一次小规模试探，再决定是否提交申请。"
        },
        "result_source": "mock",
        "created_at": "2026-11-30T08:12:03Z",
        "expires_at": "2027-02-28T08:12:03Z"
      }
    ]
  },
  "error": null,
  "request_id": "req_01HZX8Q3K5"
}
```

其他会话的 Decision 永远不会出现在列表中；3.4 没有单条查询接口，因此不存在跨会话 404 场景。过期记录在物理清理前不返回，清理策略见第 2.4 节。

#### 5.5.4 result_json 结构与校验

数据库列 `result_json` 为 MySQL `JSON NOT NULL`，保存的内容与请求体 `result` 完全一致；问题原文单独存放在 `question` 列，不重复写入 `result_json`。结构对照 `frontend/src/types/deepTalk.ts` 的 `DeepSummary` 与当前 Mock 数据生成结果：

| 字段 | 类型 | 必填 | 规则 |
| --- | --- | --- | --- |
| `tendency` | string | 是 | trim 后非空，长度 ≤ 500 |
| `reasons` | string[] | 是 | 1–10 条，每条 trim 后非空且 ≤ 300 字，保持原顺序 |
| `uncertainties` | string[] | 是 | 0–10 条，每条 trim 后非空且 ≤ 300 字，保持原顺序 |
| `next_steps` | string[] | 是 | 1–10 条，每条 trim 后非空且 ≤ 300 字，保持原顺序 |
| `staged_plan` | string \| null | 否 | 缺省或 trim 后为空时归一为 `null`；非空时 ≤ 500 字 |

- 四个数组字段必须存在且为数组；`reasons` / `next_steps` 至少 1 条，`uncertainties` 允许为空数组。
- 不允许额外字段；数组元素必须是字符串，空白字符串按 `422 VALIDATION_ERROR` 拒绝。
- 服务端只做 trim 与空值归一，不改写文案、不重排数组。
- 数据库的 JSON 类型只保证「合法 JSON」；上述结构、长度与必填规则由 Pydantic / 服务层校验，不额外增加 JSON 表达式 CHECK。

`request_hash` 的口径：对归一化后的以下对象生成规范 JSON（键序固定为 `mode`、`question`、`result`，`result` 内固定为 `tendency`、`reasons`、`uncertainties`、`next_steps`、`staged_plan`；`ensure_ascii=False`、紧凑分隔符），再取 SHA-256 小写十六进制。`Idempotency-Key`、Cookie、服务端时间与 `result_source` 不参与哈希。

#### 5.5.5 数据约束

`decisions` 表的物理结构（3.4 待批准的迁移内容）：

| 字段 | 类型 | 约束 |
| --- | --- | --- |
| `id` | CHAR(36) | 主键，UUID |
| `session_id` | CHAR(36) | 非空，外键 `fk_decisions_session_id` → `anonymous_sessions(id)`，`ON DELETE RESTRICT` |
| `client_request_id` | CHAR(36) | 非空，幂等键 |
| `request_hash` | CHAR(64) | 非空，CHECK 匹配 `^[0-9a-f]{64}$` |
| `mode` | VARCHAR(16) | 非空，CHECK 取值 `quick` / `impulse` / `deep` |
| `question` | VARCHAR(300) | 非空，CHECK 去除六类空白后非空（沿用现有多表写法） |
| `result_json` | JSON | 非空 |
| `result_source` | VARCHAR(8) | 非空，CHECK 取值 `mock` / `ai` |
| `created_at` | DATETIME(6) | 非空，服务端 UTC |
| `expires_at` | DATETIME(6) | 非空，`created_at + 90 天` |

- 首迁唯一键：`uq_decisions_session_client_request (session_id, client_request_id)`；0005 后当前唯一键：`uq_decisions_user_client_request (user_id, client_request_id)`。
- 索引：`idx_decisions_session_created (session_id, created_at)` 服务列表查询，`idx_decisions_expires_at (expires_at)` 服务过期清理。
- 3.4 不增加 `(id, session_id)` 唯一键：目前没有以 Decision 为父表的子资源，等后续需要外键引用时再补。
- 不设置 `version`、`updated_at`：资源创建后不可变。
- 90 天为固定保留期，不随查询或会话活跃续期；Decision 是顶层资源，不继承 Todo 的过期时间。
- 物理清理顺序沿用第 2.4 节：`growth_cards` → `progress` → `messages` → `conversations` → `todos` → `decisions` → `anonymous_sessions`。

#### 5.5.6 前端展示与状态约定

- 「我的成长」页进入时请求 `GET /api/v1/decisions`；`loading` 时显示「正在读取历史决定…」，空列表显示「还没有保存过决定。在深度抉择里生成阶段性总结后，可以保存这次决定。」，失败显示「历史决定没有读取成功」并提供「重试」。
- 历史决定条目展示：日期（`created_at` 格式化为「11 月 30 日」）、问题原文、结论（`result.tendency`）。3.4 不在列表展开 `reasons` / `uncertainties` / `next_steps` / `staged_plan`，保留在 `result_json` 供后续详情能力使用。
- 3.4 不展示「后续进展」「关联能力」：它们需要 Todo / Progress 关联数据，留到 3.5；现有 Mock 中的 `outcome`、`relatedCardId` 字段在本轮不迁移。
- 「历史决定」的数量统计改为真实列表长度，不再使用 Mock 常量。
- 真实数据与 Mock 的标识边界：能力卡片继续使用 Mock，并由该区块单独显示「演示数据」标识；历史决定是真实记录，不能再被整页的 Mock 标识覆盖。当前页面头部的 `MockBadge` 需要下移到能力卡片区块，或改为只标注能力卡片。
- 深度抉择页保存按钮：提交中禁用并显示「保存中…」；成功显示「已保存到我的成长」，不创建 Todo；失败展示真实错误并允许用同一 `Idempotency-Key` 重试，总结内容变化（重新生成）时必须更换新 Key。
- 深度抉择的对话与阶段性总结仍是 Mock，页面保留演示标识，但文案需改为「对话与总结为演示内容，保存后会记录到『我的成长』」；保存后的 Decision 真实落库，不能被标为 Mock。

#### 5.5.7 3.4 明确不做的内容

- 快速决定、冲动拦截的保存入口。
- `todos.decision_id` 或任何 Decision ↔ Todo 关联。
- Conversation / Message 持久化与历史回看。
- Decision 的详情页、编辑、删除、分页、筛选、导出。（2026-12-19 增补：单条删除已纳入，见 5.7。）
- 能力卡片真实化与成长页其余真实数据接入（3.5）。

### 5.6 GrowthCard 接口（3.5 实施）

#### 5.6.1 通用约定

- 归属：所有接口只作用于当前匿名会话拥有的卡片；卡片不存在、不属于当前会话，一律返回 `404 GROWTH_CARD_NOT_FOUND`，不区分两者，避免泄露存在性。
- 修改类请求（POST / PATCH / DELETE）必须通过 `require_origin` 的精确 Origin 白名单校验。
- 成功响应统一为 `{ success, data, error: null, request_id }`，失败响应见第 6 节。
- 保留期：`expires_at = min(创建时间 + 90 天, 来源行动 expires_at)`；列表只返回未过期卡片。
- 3.5 只支持「行动来源」（`source_todo_id`），不支持 `source_progress_id`。
- 3.5 不实现乐观锁：同一卡片并发编辑采用后写覆盖，不返回 `VERSION_CONFLICT`。

#### 5.6.2 创建 GrowthCard（POST /api/v1/growth-cards）

请求字段：

| 字段 | 类型 | 必填 | 说明 |
| --- | --- | --- | --- |
| `source_todo_id` | string(UUID) | 是 | 必须是当前会话中已完成的行动 |
| `name` | string | 是 | trim 后 1–80 字，不能全为空白 |
| `achievement` | string | 是 | trim 后 1–1000 字，不能全为空白 |
| `reflection` | string | 是 | trim 后 1–1000 字，不能全为空白 |

- 不接受 `proof_link`，创建时固定为 `null`；创建流程本轮保持不变。
- 成功：`201` 新建；同一 `source_todo_id` 重复提交返回 `200` + 已有卡片，不重复创建。
- 来源行动不存在或已过期：`404 TODO_NOT_FOUND`；来源行动未完成：`409 INVALID_STATE_TRANSITION`。

#### 5.6.3 查询 GrowthCard 列表（GET /api/v1/growth-cards）

- 返回当前会话未过期卡片：`{ "items": GrowthCard[] }`。
- 排序：`completed_at DESC, created_at DESC, id DESC`。
- `GrowthCard` 响应字段：`id`、`source_todo_id`、`name`、`source_project`、`completed_at`、`achievement`、`reflection`、`proof_link`、`created_at`、`updated_at`、`expires_at`；时间为 ISO 字符串。

#### 5.6.4 更新 GrowthCard（PATCH /api/v1/growth-cards/{id}）

- 可修改字段：`name`、`achievement`、`reflection`、`proof_link`；至少提交一个，未提交字段保持不变。
- `name` / `achievement` / `reflection`：规则与创建一致，提交 `null` 返回 `422`。
- `proof_link`：允许 `null` 或空串表示清除；否则必须是 `http` / `https` 地址，trim 后不超过 500 字。
- 不可修改：`source_todo_id`、`source_project`、`completed_at`、`created_at`、`expires_at`。
- 已过期卡片视为不存在，返回 `404 GROWTH_CARD_NOT_FOUND`。
- 成功：`200` + 完整卡片对象，`updated_at` 刷新。

#### 5.6.5 删除 GrowthCard（DELETE /api/v1/growth-cards/{id}）

- 物理删除当前会话拥有的卡片；过期卡片同样允许删除。
- 不修改来源行动：行动保持 `done`，仍出现在「完成记录」，成长页重新显示「待沉淀」与「补充沉淀」入口。
- 成功：`200`，`data = { "id": "<被删除卡片 id>" }`。
- 卡片不存在或不属于当前会话：`404 GROWTH_CARD_NOT_FOUND`。

#### 5.6.6 错误码

| HTTP | code | 场景 |
| --- | --- | --- |
| 403 | `ORIGIN_NOT_ALLOWED` | 修改类请求 Origin 缺失或不匹配 |
| 404 | `GROWTH_CARD_NOT_FOUND` | 卡片不存在、非当前会话，或 PATCH 时已过期 |
| 404 | `TODO_NOT_FOUND` | 创建时来源行动不存在或已过期 |
| 409 | `INVALID_STATE_TRANSITION` | 创建时来源行动未完成 |
| 422 | `VALIDATION_ERROR` | 字段为空、超长、链接格式错误，或未提交任何可修改字段 |
| 500 | `INTERNAL_ERROR` | 未预期的服务端错误 |
| 503 | `SERVICE_UNAVAILABLE` | 数据库繁忙（1213/1205 重试后） |

#### 5.6.7 3.5 明确不做的内容

- 乐观锁、版本号与 `ETag` 条件更新。
- 软删除、删除恢复与卡片编辑历史。
- 从 Progress 创建卡片（`source_progress_id`）。
- 卡片分页、筛选、导出。
- 创建流程录入证明链接。

### 5.7 用户主动删除（2026-12-19 增补）

用户可删除自己的单条历史记录；只做删除，不提供编辑、批量删除、回收站或恢复。

#### 5.7.1 删除 Todo（DELETE /api/v1/todos/{id}）

- 必须登录并通过 `Origin` 白名单校验；未登录返回 `401 AUTH_REQUIRED`。
- 只删除当前用户拥有的行动：查询条件为 `id AND user_id AND expires_at > now`；不存在、已过期或属于其他用户统一 `404 TODO_NOT_FOUND`。
- 行动已沉淀成长卡片时返回 `409 TODO_HAS_GROWTH_CARD`，不删除卡片，需先删除卡片；不触发任何跨类型级联删除。
- 行动的 Progress 是该行动的从属记录，在同一事务内随行动删除；Decision 不受影响。
- 成功：`200`，`data = { "id": "<被删除行动 id>" }`。
- 删除失败（含数据库繁忙重试耗尽）时不提交事务，记录保留。

#### 5.7.2 删除 Decision（DELETE /api/v1/decisions/{id}）

- 必须登录并通过 `Origin` 白名单校验；未登录返回 `401 AUTH_REQUIRED`。
- 只删除当前用户拥有的决定记录：查询条件为 `id AND user_id AND expires_at > now`；不存在、已过期或属于其他用户统一 `404 DECISION_NOT_FOUND`。
- 只删除 `decisions` 自身，不删除 Todo、GrowthCard 或 Progress。
- 成功：`200`，`data = { "id": "<被删除决定 id>" }`。

#### 5.7.3 删除 GrowthCard

沿用 5.6.5：物理删除卡片，来源行动保留，不删除 Todo 或 Decision。

#### 5.7.4 前端约定

- 每条记录提供独立的低强调删除入口，点击后二次确认；取消不发送请求。
- 确认后调用接口，成功才从当前列表移除；失败保留原有记录并给出明确提示。
- `404` 视为记录已不存在，提示后刷新列表；删除按钮不影响卡片其他操作与点击区域。


## 6. 统一响应、错误码与请求 ID

### 6.1 响应结构

成功：

```json
{
  "success": true,
  "data": {},
  "error": null,
  "request_id": "trace-id"
}
```

失败：

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "VALIDATION_ERROR",
    "message": "请求参数不正确"
  },
  "request_id": "trace-id"
}
```

- 失败响应 `data` 一律为 `null`；需要回传上下文时，放入可选的 `error.details`，不得让任何错误码成为 `data` 非空的例外。`details` 结构由各错误码定义，未定义时省略整个字段。
- `VERSION_CONFLICT` 的 `error.details` 固定为 `{ "current": <当前完整资源>, "etag": "<当前强 ETag>", "version": <当前版本> }`；`data` 仍为 `null`。示例中 `current` 为**省略字段的示意**（仅展示 `id` 与 `version`），实际响应必须返回与第 5.3 节一致的完整资源；`etag` 值本身是带双引号的字符串（如 `2` 对应的强 ETag 为 `"2"`），写入 JSON 时须转义为 `"\"2\""`：

```json
{
  "success": false,
  "data": null,
  "error": {
    "code": "VERSION_CONFLICT",
    "message": "资源已被其他请求修改，请刷新后重试",
    "details": {
      "current": { "id": "...", "version": 2 },
      "etag": "\"2\"",
      "version": 2
    }
  },
  "request_id": "trace-id"
}
```

- 强 `ETag` 格式与生命周期：双引号包裹的十进制 `version`，如 `"0"`、`"1"`；创建成功为 `"0"`，实际修改后递增，no-op 不递增。`ETag` 仅出现在单条资源响应（创建 `201`、更新 `200`、no-op `200`）的响应头中；列表接口在每条 `items` 内返回 `version`，客户端按 `"${version}"` 自行构造后续 `If-Match`。不新增其他版本控制机制。
- HTTP 状态码表达协议结果，响应体 `success` 表达业务结果；不得只返回 HTTP 200 而在正文中隐藏失败。

### 6.2 首批错误码

| HTTP | `error.code` | 使用场景 |
| --- | --- | --- |
| 400 | `BAD_REQUEST` | JSON 无法解析、请求格式不符合协议 |
| 401 | `SESSION_INVALID` | 匿名会话失效或正在删除 |
| 403 | `ORIGIN_NOT_ALLOWED` | 修改类请求的 `Origin` 缺失或不在白名单 |
| 404 | `TODO_NOT_FOUND` | Todo 不存在、已过期或不属于当前会话 |
| 409 | `IDEMPOTENCY_CONFLICT` | 幂等键相同但 `request_hash` 不同 |
| 409 | `INVALID_STATE_TRANSITION` | Todo 当前状态不允许转换到目标状态 |
| 409 | `VERSION_CONFLICT` | `If-Match` 版本落后于当前 `version`；`data` 为 `null`，当前资源/`ETag`/版本放入 `error.details` |
| 422 | `VALIDATION_ERROR` | 字段缺失、长度、枚举、日期、阶段目标或强 ETag 格式校验失败 |
| 422 | `SOURCE_NOT_SUPPORTED` | `source_type` 不在当前后端准入白名单 |
| 422 | `MODE_NOT_SUPPORTED` | Decision 的 `mode` 不在当前后端准入白名单 |
| 428 | `VERSION_PRECONDITION_REQUIRED` | PATCH 缺少 `If-Match` |
| 500 | `INTERNAL_ERROR` | 未预期服务端错误，不泄露堆栈或 SQL |
| 503 | `SERVICE_UNAVAILABLE` | 数据库不可用，或死锁/锁等待重试耗尽 |

### 6.3 请求 ID

- 服务端优先接受合法的 `X-Request-ID`，否则生成 UUID。
- 合法格式限制为 8–64 位字母、数字、点、下划线或连字符；非法值直接换新，不写入日志。
- 响应体 `request_id` 与响应头 `X-Request-ID` 保持一致。
- 日志记录请求 ID、路由、状态码和内部 `session_id`；不得记录 Cookie、token 哈希、完整问题或待办正文。

## 7. 资源归属与隔离

- `session_id` 只能由后端从当前会话获得，客户端请求体不得传入或覆盖。
- `source_type` 的准入由后端配置白名单决定，首批准入仅 `quick`；前端传入其他值一律返回 `422 SOURCE_NOT_SUPPORTED`，不因「前端暂时不传」而放宽。
- 所有 Todo 查询必须同时包含 `session_id` 和未过期条件；更新使用 `id + session_id + version` 定位。
- Decision 的写入与查询同样只使用当前会话：`POST /api/v1/decisions` 不接受客户端传入 `session_id` 或 `result_source`；`GET /api/v1/decisions` 必须同时带 `session_id` 与未过期条件。
- 首屏并发：单个前端应用实例内，启动时只允许一个业务请求（`GET /api/v1/todos`）负责触发匿名会话签发，其余业务请求必须等待其完成；后端无法合并同一浏览器并发产生的多个新会话，因此实例内串行化是前端必须遵守的约束。
- **多标签页首次访问**：单实例串行化只覆盖同一个标签页，不能保证多个标签页之间只签发一个会话。多个标签页在尚无 Cookie 时并发发起首次业务请求，可能各自签发独立会话并拿到不同 Cookie，导致各标签页数据互不可见。这是匿名 Cookie 身份「不登录、不跨设备同步」的既定边界，不为此引入新的身份体系。前端可使用 `localStorage` 引导锁（仅用于协调首屏请求先后，不承载身份）尽量降低多会话概率，但这是尽力而为的优化，不是正确性前提；协调失败的后果仅是产生多余空会话，不造成数据损坏。
- 跨会话访问统一表现为 404，不泄露资源是否存在。
- Conversation → Message、Todo → Progress、Todo / Progress → GrowthCard 的写入必须验证父资源归属。
- GrowthCard 的真实来源必须属于当前会话；禁止只凭客户端传入的来源 ID 创建卡片。
- 不在响应、日志或错误信息中暴露其他会话数据。
- 演示数据与真实数据不混合入库；真实接口失败不得回退为「成功保存」的 Mock 结果。

## 8. 第一次数据库迁移范围

### 8.1 建议纳入

首迁仍只包含两张表，不增加独立幂等表。

`anonymous_sessions` 数据字典：

| 字段 | MySQL 类型 | 必填 / 默认 | 约束与索引 |
| --- | --- | --- | --- |
| `id` | `CHAR(36)` | 必填 | UUID 主键 |
| `token_hash` | `CHAR(64)` | 必填 | SHA-256 十六进制摘要，唯一索引 |
| `created_at` | `DATETIME(6)` | 必填，UTC 当前时间 | 首次签发时间 |
| `last_seen_at` | `DATETIME(6)` | 必填，UTC 当前时间 | 最近有效业务访问，最多每小时更新一次 |
| `expires_at` | `DATETIME(6)` | 必填 | 初始为创建时间 + 90 天，按第 2.2 节续期；普通索引 |
| `deletion_requested_at` | `DATETIME(6)` | 可空，默认 `NULL` | 主动全量删除标记：非空即表示用户要求删除全部数据，清理按全量删除执行且不被续期清除；普通索引 |

- `anonymous_sessions` 索引：主键 `id`、`token_hash` 唯一索引。清理复合索引 `idx_sessions_expire_clean (expires_at, deletion_requested_at)` 为**候选设计**，用于到期清理的 `expires_at <= now AND deletion_requested_at IS NULL` 过滤；索引列顺序、是否需要该索引须结合实际清理 SQL、数据分布与 `EXPLAIN` 执行计划最终确认，若调整列顺序或不建立，必须在迁移评审中记录理由，不得由实现者自行猜测。

`todos` 数据字典以第 4 节为准，首迁包含 `request_hash CHAR(64)`、`version INT UNSIGNED NOT NULL DEFAULT 0` 和 `completion_note` / `pause_reason` / `drop_reason` 三列说明。首迁约束与索引：

- 主键：`id`。
- 外键：`session_id` 引用 `anonymous_sessions(id)`，`ON DELETE RESTRICT`；删除会话必须按第 2.4 节顺序显式执行，不使用数据库级联。
- 首迁幂等唯一索引：`uq_todos_session_client_request`，列 `(session_id, client_request_id)`；0005 后当前实现仅按 `uq_todos_user_client_request(user_id, client_request_id)` 识别幂等冲突，其他唯一索引冲突不得进入幂等重放；`request_hash` 不单独索引。
- 同会话复合唯一键：`(id, session_id)`，供未来 Progress / GrowthCard 复合外键使用；首迁不创建这些子表。
- 查询索引：`(session_id, created_at)`、`(session_id, status)`、`expires_at`。
- CHECK：`source_type` 四值枚举（接口准入另行限制为 `quick`）、五态、阶段目标完整性及数量范围、三个说明列与状态的互斥关系，以及**三个说明列的非空白约束**——`completion_note` / `pause_reason` / `drop_reason` 非 `NULL` 时必须匹配 `REGEXP_LIKE(col, '[^ \\t\\n\\r\\f\\v]')`（双反斜杠，排除半角空格、`\t`、`\n`、`\r`、`\f`、`\v` 六类 ASCII 空白；单反斜杠会被 MySQL 转义成字母 f/v，见第 4.3 节）；`request_hash` 必须为 64 位十六进制摘要由服务端生成，不接受客户端写入。
- `ETag` 不落库，由 `version` 计算；不得为并发控制新增第二套版本字段。

### 8.2 暂缓建表

- `conversations`
- `messages`
- `growth_cards`

理由：第一批纵向链路不需要这些物理表；Conversation、Message 和 GrowthCard 的响应契约尚未评审。提前建表会把未批准字段固化到迁移中。`progress` 已在 3.3 按第 5.4 节单独迁移，`decisions` 已在 3.4 契约评审中冻结第 5.5 节，均不再属于暂缓范围；Decision 待 3.4.2 单独执行迁移，迁移前仍不建表。

### 8.3 明确禁止随首迁执行

- 不写入六条演示 Todo 或任何演示成长卡。
- 不创建真实 AI 配置、密钥或调用日志表。
- 不为未来功能预加无约束 `decision_id` 等字段。
- 未获批准前，不生成 Alembic 文件，不连接数据库执行本设计。

## 9. 阶段 2 兼容与联通验收口径

- 保留随机结果、理由方向、choice 当前选项、no 不建 Todo、重新抽取不建 Todo。
- 保留瓶子动画、reduced-motion、键盘焦点、确认 toast 和现有视觉布局。
- 联通后只有后端创建成功才显示「已记到我的行动」；失败时给出真实错误，不伪造成功。
- 刷新后重新从后端读取当前匿名会话的 Todo。
- 演示数据与真实数据的标识边界需在实现任务中单独确认，不能无说明地混为一个用户列表。
- 原 41 条前端测试保持通过，并补充后端契约、权限隔离、并发与前端联通测试。
- 交界处必须逐项验证，不接受「代码里大概处理了」：
  - CORS：预检返回正确允许头与凭据头；白名单外 `Origin` 的修改请求返回 403；错误响应同样带 CORS 头。
  - 并发创建：同一 `Idempotency-Key` 并发 20 次，只产生 1 条 Todo，全部返回同一 ID；改内容复用同键返回 409。
  - 并发更新：两个 PATCH 使用同一 `If-Match`，只有一个成功，另一个返回 409 `VERSION_CONFLICT`，并通过 `error.details` 返回最新资源、当前 `ETag` 与版本；失败响应 `data` 为 `null`。
  - PATCH 无变化：请求字段与当前资源完全一致时返回 200 与当前资源，`version` 不递增、`updated_at` 不刷新、`ETag` 不变；并发期间版本已变化时即使字段恰好一致也返回 409 `VERSION_CONFLICT`。
  - 状态竞态：`todo` 同时提交 `done` 与 `dropped`，只有一个成功；失败方不得读到半更新状态。
  - 缺失 `If-Match` 返回 428；非法 `If-Match` 返回 422。
  - 来源白名单：以 `impulse`、`deep`、`manual` 提交创建，均返回 422 `SOURCE_NOT_SUPPORTED`。
  - 说明隔离：暂停原因在改为完成状态后不再返回，完成复盘也不出现在暂停状态。
  - 删除顺序：删除会话时未过期的子数据不会被隐式带走；`RESTRICT` 报错必须被服务层提前拦截。
  - 自然过期清理：会话过期后，仍有未到期 Todo 的会话不得删除其 Todo；Todo 保留满自身 `expires_at` 后才被清理，会话行在所有子资源删尽后才删除（到期墓碑）。
  - 主动删除恢复：写入 `deletion_requested_at` 后中断，重新运行时按标记继续全量删除（含未到期数据），不被误判为自然过期；已提交批次不可恢复，必须如实报告部分成功。
  - 在途写入（未取锁）：仅通过入口校验、但尚未取得会话行共享锁的业务写入，在失效标记提交后进行守卫读取会失败，不得落库。
  - 在途写入（已取锁）：已取得会话行共享锁的业务写入，失效操作的 `UPDATE` 必须等待其事务结束；该写入按原校验结果提交或回滚，失效提交之后的新写入一律失败。
  - 自然清理加锁复核：自然过期清理在处理会话前取得会话行排他锁并重新确认 `expires_at <= now` 且 `deletion_requested_at IS NULL`，并发失效后不得误清理已恢复有效的会话。
  - 续期与清理（续期先取锁）：续期先取得会话行锁时，清理必须等待；续期成功后，清理重新检查并跳过仍有效的会话。
  - 续期与清理（清理先取锁）：清理先取得会话行锁并确认过期时，后续续期不得重新激活该已过期会话，必须按规则签发新会话。
  - 主动删除与续期：已写入 `deletion_requested_at` 的会话不得续期。
  - 不得复活：并发情况下不得出现会话已被清理判定过期、随后又被旧请求重新激活的情况。

## 10. 待批准项

请产品负责人逐项确认：

1. 匿名会话采用 HttpOnly Cookie、服务端保存 token 哈希，会话 90 天滑动续期，并在剩余有效期 ≤45 天时刷新 Cookie 与服务端到期时间；续期与业务写入不得清除 `deletion_requested_at` 删除标记。
2. 单条业务数据从创建起固定保留 90 天，更新不续期；到期后不可访问并物理清理。
3. 完整实体关系及 GrowthCard「二选一 CHECK + 复合外键 + 服务层校验」的真实来源与同会话约束。
4. Todo 字段、五态状态转换、字段职责、阶段目标及 `source_type` 设计，包括说明列按状态分列存储。
5. 创建 Todo 必须使用 `Idempotency-Key`，以唯一索引仲裁并发插入，并以 `request_hash` 识别同键不同内容。
6. 首批 API 仅创建、列表、部分更新，不含删除、Progress 和 GrowthCard。
7. 第一次迁移只建 `anonymous_sessions` 与 `todos`：`anonymous_sessions` 含 `deletion_requested_at`（区分主动删除与自然过期）；`todos` 含 `request_hash`、`version`、三列状态说明及非空白 CHECK、幂等唯一索引 `uq_todos_session_client_request` 和同会话复合唯一键；不建独立幂等表，不迁移演示数据。
8. 错误码、跨会话统一 404、请求 ID 与日志脱敏规则。
9. 跨域策略：精确 Origin 白名单、允许凭据、修改请求强制 Origin 校验、错误响应带 CORS 头，生产与 API 同站部署。
10. 数据生命周期：业务数据各自固定保留 90 天，会话过期不提前删除未到期数据；外键一律 `RESTRICT`；删除按「子 → 父」显式执行，以批次为事务单位（每批 ≤500 行、失败批次回滚、已提交批次不可恢复并如实报告部分成功、续跑幂等）；自然过期按各资源 `expires_at` 清理并在有未到期子资源时保留会话墓碑，用户主动删除凭 `deletion_requested_at` 标记全量清理；业务写入以会话行 `SELECT ... FOR SHARE` 守卫，失效提交后在途写入必须失败。
11. PATCH 以 `If-Match` + `version` 做单一乐观并发控制，缺失返回 428、版本落后返回 409；请求字段与当前资源完全一致时为 no-op（返回 200，不递增 `version`、不刷新 `updated_at`、`ETag` 不变），并发期间版本已变仍返回 409；强 `ETag` 为 `"<version>"`，创建为 `"0"`、实际修改递增、no-op 不变；禁止对业务行先读后写，不引入第二套版本机制。
12. 来源白名单由后端配置强制，首批准入仅 `quick`，不依赖前端自觉。
13. 决策记录（3.4，已冻结）：仅保存深度抉择；`POST /api/v1/decisions` 强制 `Idempotency-Key`，用 `request_hash` 识别同键不同内容；`GET /api/v1/decisions` 仅返回当前会话未过期记录，按 `created_at DESC, id DESC` 排序；`result_json` 含 `tendency`、`reasons`、`uncertainties`、`next_steps`、`staged_plan`，问题原文单独存 `question`；`mode` 数据库保留 `quick` / `impulse` / `deep`，3.4 接口仅准入 `deep`；`result_source` 由服务端写 `mock`；固定保留 90 天、不可编辑删除、不增加 `todos.decision_id`；历史决定读真实数据，能力卡片仍为 Mock 并单独标注。

第 1–12 项已在 3.1 批准后进入实现；第 13 项为 3.4 决策记录契约，批准后方可进入 3.4 数据库与接口实现。
