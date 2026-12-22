# 拾念（Shinian）技术架构与工程初始化说明

-   版本：V1.0（技术基线，2026-11-18 经产品负责人确认）
-   前端：Vue 3 + TypeScript + Vite + Vue Router
-   后端：Python 3.11 + FastAPI + SQLAlchemy + Alembic
-   数据库：MySQL 8.0.27（本地开发）
-   开发工具：Trae（AI 辅助开发）+ VS Code；不额外安装 VS Code AI 扩展
-   状态：阶段 0 技术决策已确认；环境安装与后续实现按 TASKS.md 推进

## 1. 架构目标

采用前后端分离的单体应用架构。首版不引入微服务、复杂消息队列或多 Agent
系统。前端负责展示与交互，FastAPI
负责业务规则、数据访问和模型调用，MySQL 保存经用户授权的业务数据。

``` text
Browser
  |
  | HTTPS / JSON
  v
Vue 3 + Vite
  |
  | REST API
  v
FastAPI
  |---- Decision service
  |       |---- Quick decision prompt
  |       |---- Impulse review prompt
  |       |---- Deep deliberation prompt
  |       `---- Output validation
  |
  |---- Todo / Growth services
  |
  |---- MySQL
  |
  `---- DeepSeek API (server-side only)
```

## 2. 技术选型

### 前端

-   Vue 3
-   Vite
-   Node.js 24 LTS（本机已安装 v24.22.3，npm 11.19.1）
-   TypeScript（已确认采用，降低接口数据类型错误）
-   Vue Router（已确认采用，负责页面路由）
-   Pinia（暂不引入；确有跨页面共享状态时再申请）
-   原生 CSS 或项目内统一样式方案；先确定设计规范，再引入 UI 组件库。

### 后端

-   Python 3.11（本机已安装 3.11.9，与现有 3.10.11 并存，通过 `py -3.11` 调用）
-   FastAPI
-   Pydantic：请求/响应数据校验
-   SQLAlchemy 2.x：数据库访问（已确认采用）
-   Alembic：数据库迁移（已确认采用；阶段 3 数据设计获批前不生成、不执行迁移）
-   Uvicorn：本地 ASGI 服务
-   HTTPX：调用外部模型 API（AI 接入阶段再引入，当前不安装）

### 数据库

-   MySQL 8.0.27（已确认；本机 `MySQL` 服务运行中，端口 3306）
-   本地开发库 `shinian_dev`：仅创建空库，不建表、不执行迁移、不修改现有库结构
-   本机另有 MySQL 8.0.44 服务（`MySQL80`）处于停止状态，不启动、不与 8.0.27 混用数据目录
-   字符集使用 utf8mb4
-   时间统一按 UTC
    存储，前端按用户时区展示；若首版不处理跨时区，仍应统一约定。

### AI

-   已接入真实 DeepSeek API：Quick、Deep、Impulse 三种模式自 2026-12-14 起统一使用 DeepSeek 官方接口（见「三种模式的模型来源统一」），调用产生真实费用。
-   Mock Data 仅存在于早期前端演示阶段；当前三种模式均返回真实 AI 结果，前端不再展示演示数据。
-   真实模型 ID、费用预算、限流和超时策略，在基础功能成型后单独确认。
-   接入真实模型后：API Key 仅保存在后端环境变量，不得写入前端代码、仓库或日志。
-   前端不得直接请求模型服务。
-   模型响应必须经过解析、字段校验和失败处理后才能返回前端。

## 3. 建议仓库目录

``` text
shinian/
├── PRD.md
├── TECH.md
├── RULES.md
├── TASKS.md
├── .gitignore
├── .env.example
├── frontend/
│   ├── package.json
│   ├── src/
│   │   ├── api/
│   │   ├── assets/
│   │   ├── components/
│   │   ├── router/
│   │   ├── stores/
│   │   ├── views/
│   │   └── types/
│   └── ...
├── backend/
│   ├── app/
│   │   ├── api/
│   │   ├── core/
│   │   ├── models/
│   │   ├── schemas/
│   │   ├── services/
│   │   └── main.py
│   ├── tests/
│   ├── requirements.txt
│   └── ...
└── database/
    └── README.md
```

目录是建议，不要求一次性创建所有空目录。按实际功能逐步增加。

## 4. 模块边界

### 前端模块

-   `views`：页面级视图。
-   `components`：可复用展示组件。
-   `api`：统一封装后端请求。
-   `types`：请求、响应和业务对象类型。
-   `stores`：仅管理确实需要共享的客户端状态。

### 后端模块

-   `api`：HTTP 路由和依赖注入，不堆积业务逻辑。
-   `schemas`：Pydantic 请求/响应模型。
-   `models`：数据库模型。
-   `services`：决策、对话、待办、能力卡片业务逻辑。
-   `core`：配置、数据库连接、日志和通用异常处理。

## 5. API 约定（建议基线）

统一前缀：`/api/v1`

统一成功响应建议：

``` json
{
  "success": true,
  "data": {},
  "error": null,
  "request_id": "trace-id"
}
```

统一失败响应建议：

``` json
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

约定： - HTTP 状态码表达协议层结果；响应体 `success`
表达业务处理结果。 - 不向客户端返回密钥、堆栈、SQL 或内部服务细节。 -
错误码稳定、可测试；用户可见文案温和清晰。 - 所有接口由 Pydantic schema
定义输入和输出。 -
如果已有项目接口格式与本建议不同，以产品负责人确认的现有规范为准，不得擅自迁移。

## 6. 初步 API 清单（待按任务逐项实现）

  方法     路径                                    用途
  -------- --------------------------------------- --------------------------------
  POST     `/api/v1/decisions/quick`               快速决定
  POST     `/api/v1/decisions/impulse-review`      冲动拦截
  POST     `/api/v1/conversations`                 创建深度抉择会话
  POST     `/api/v1/conversations/{id}/messages`   发送一轮消息
  GET      `/api/v1/conversations/{id}`            获取会话与消息
  POST     `/api/v1/todos`                         用户确认后创建待办
  GET      `/api/v1/todos`                         获取待办列表
  PATCH    `/api/v1/todos/{id}`                    更新待办状态或内容
  DELETE   `/api/v1/todos/{id}`                    删除待办（仅本人；有成长卡片时 409）
  POST     `/api/v1/growth-cards`                  创建能力卡片（需关联真实成果）
  GET      `/api/v1/growth-cards`                  获取能力卡片
  PATCH    `/api/v1/growth-cards/{id}`             编辑能力卡片
  DELETE   `/api/v1/growth-cards/{id}`             删除能力卡片
  GET      `/api/v1/decisions`                     获取历史决定
  DELETE   `/api/v1/decisions/{id}`                删除历史决定（仅本人）

接口清单是初步设计，不代表全部必须进入第一轮开发。身份认证和数据归属策略确认后，才能确定资源授权方式。

### 行动编辑与 CORS（阶段 6.2，2026-12-20）

- 行动编辑沿用 `PATCH /api/v1/todos/{id}`，仅发送 `title`、`goal`、`next_action`、`due_date`；空日期发送 null，状态、阶段目标、进展与完成复盘沿用原入口。前端保留 `dueDateRaw` 供日期输入使用，避免从展示字符串反推年份。
- 编辑表单独立于列表数据，取消不请求；保存时发送打开表单时记录的强 ETag `If-Match`，成功采用返回的字段和版本，失败保留表单及原列表。409/404 提示取消后刷新，不自动重试覆盖其他操作。
- 页面编辑状态与 store 均保留身份代次校验；账号变化及页面卸载使旧编辑响应失效。保存时禁用重复提交及竞争的状态/删除/完成操作。
- CORS 仅允许 GET / POST / PATCH / DELETE / OPTIONS；继续使用精确 Origin 白名单和既有请求头白名单、凭据设置，不允许任意来源或任意方法。
- 现有 Node test + Vite/Vue 可执行真实页面处理函数与 SSR 展示测试；不新增浏览器测试依赖。此类测试不代表浏览器点击、焦点、布局或真实 MySQL 持久化验收，详见 TASKS.md 6.2。

## 7. AI 服务设计

三种模式应分别有独立的服务入口和提示词模板，不要把全部行为塞进一个超长
Prompt。

统一处理链： 1. 接收并校验用户输入。 2. 识别模式和必要的风险类别。 3.
构造最少必要的上下文。 4. 请求模型，设置合理超时。 5.
解析模型响应为约定结构。 6. 校验必需字段、长度和枚举值。 7.
记录必要的运行元数据（避免记录不必要的敏感原文）。 8.
返回前端；失败时返回明确错误，不伪造答案。

当前状态：深度思考、快速决定、冲动拦截已分别在阶段 4.1–4.3 接入真实模型；Mock 数据文件仅保留给离线测试与早期页面开发，真实页面失败时不回退 Mock。

建议输出结构示例：

``` json
{
  "mode": "quick",
  "main_direction": "建议先去参加考试",
  "reason": "……",
  "next_step": "今晚先复习最重要的两个知识点",
  "risk_notice": null,
  "needs_clarification": false,
  "clarifying_question": null
}
```

该结构是工程建议，字段可在提示词设计阶段进一步确认。模型输出不是事实来源；高风险请求不得因模型给出肯定语气就绕过边界判断。

### 冲动拦截接口契约（阶段 4.3）

-   `POST /api/v1/decisions/impulse-review`：请求 `question` 1–500 字符，`supplement` 可选且最多 500 字符，空白补充归一为不传。
-   模型输出必须是一个完整 JSON 对象，后端整段 `json.loads` 直接解析；不剥 Markdown 围栏、不提取花括号、不自动修复。根模型与所有嵌套模型均 `extra="forbid"`。
-   模型不输出 `mode`、`motives_note`、`result_source`，也不输出 `motives[].id` 与 `alternatives[].id`；这些字段由后端注入，其中动机 id 为 `m-1`、`m-2`…，替代方案 id 为 `a-1`、`a-2`…。
-   正常态：`acknowledgement`、`motive_summary` 非空；`motives`、`costs`、`alternatives` 至少各 1 项；`costs` 最多 5 项且 key 不重复；`unknowns` 0–6 项；`cooling_period.suggested_days >= 1`；`clarifying_question` 必须显式 null。
-   成本项五个字段 `key`、`label`、`status`、`detail`、`to_verify` 全部必填；`label` 由模型按语义生成，不做 key→label 映射；`known` 时 `detail` 非空且 `to_verify` 为 null，`unknown` 时 `to_verify` 非空且 `detail` 为 null。
-   澄清态：`clarifying_question` 非空；分析区允许为空；`cooling_period` 严格为 `suggested_days=0`、`rationale=""`、`during_period=[]`、`revisit_conditions=[]`；`risk_notice` 允许非空。
-   澄清最多一轮：首次请求可返回澄清态；只要请求携带非空 `supplement`，即视为第二轮，Prompt 必须要求正式分析，后端强制禁止 `needs_clarification=true`，违反时返回 `502 / AI_INVALID_RESPONSE`，不把澄清态再次展示给用户；缺失信息写入 `unknowns`，相关成本写入 `costs` 并用 `to_verify` 说明，不得把补充中的数字擅自认定为预算、价格或其他确定信息。
-   内容精简：`acknowledgement` 控制在 1—2 句话，`motive_summary` 用 1 句话；`motives` 最多 3 条，判断与依据不重复；`costs` 最多 5 项，但优先按重要性只给 3 项，`detail`/`to_verify` 各一句；`unknowns` 只列真正影响决策且不与 `costs` 重复的信息；`alternatives` 最多 2 条且必须具体可执行；`cooling_period` 明确天数、期间行动和重新评估条件；`risk_notice` 必要时一句，否则为 null。前端结果页动机最多展示 3 条、替代方案最多 2 条、成本默认展示前 3 项并可展开，未知信息独立成卡片；不改变 API 字段与 Schema。
-   `clarifying_question` 与 `risk_notice` 必须出现、允许显式 null，不设置默认值；`risk_notice` 由模型按语义判断，不使用关键词拦截。
-   `motives_note` 固定为「以上只是根据你的描述做出的可能推测，不是心理测评结论。如果你不认同，可以直接跳过。」；`result_source` 固定为 `ai`。
-   服务内部局部常量 `_IMPULSE_MAX_TOKENS = 4096`（2026-12-14 由 1200 提升，避免 JSON 被截断）；Impulse 单次请求使用 `_IMPULSE_TIMEOUT_SECONDS = 90.0`，不修改全局 `AI_TIMEOUT_SECONDS`，Deep Talk 与 Quick Decision 仍为 30 秒。不写数据库、不做 Mock 兜底。

### 冲动拦截流式接口契约（Stage B+，2026-12-14）

-   `POST /api/v1/decisions/impulse-review/stream` 使用独立的 DeepSeek 客户端与 `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`（默认 `https://api.deepseek.com`）、`DEEPSEEK_STREAM_MODEL`（默认 `deepseek-chat`）；原 KOpenAI 客户端保留为备用配置（自 2026-12-14 起三种模式均已切换到 DeepSeek 官方，见下节）。
-   流式请求使用独立 Prompt，设置 `stream=true`、`response_format={"type":"json_object"}`、`max_tokens=4096`，不传 `stream_options`；原非流式 Prompt 不变。
-   服务层完整解析并确认 `needs_clarification`、`clarifying_question`、`risk_notice` 后才释放分节事件；缺失、未闭合或类型非法时返回 `AI_INVALID_RESPONSE`，不按 token 阈值强行放行。澄清模式不下发正式分析分节。
-   字符串、对象及数组元素分别在闭合并通过对应校验后才发送 `section_complete`；`analysis_ready` 仅为中间事件。只有完整 JSON、`finish()` 与 `_parse_impulse` 全部成功后才发送 `analysis_complete`，随后才允许 `[DONE]`；失败发送终止 `error`，不发送成功完成事件或 `[DONE]`。
-   SSE 每 15 秒发送注释心跳，总时限 120 秒且覆盖建连与处理；所有结束路径均关闭上游 stream。SSE 建立前的错误使用正常 HTTP 错误响应，建立后的上游、解析或超时错误使用 `error` 事件；客户端取消仅清理资源，不伪造业务错误。Stage 4.4-A 冻结解析器未修改。

### 三种模式的模型来源统一（2026-12-14）

-   背景：原 `AI_*`（KOpenAI 代理）的 `GET /v1/models` 仍返回 200，但 `POST /v1/chat/completions` 稳定返回 `502 Upstream access forbidden`，属上游推理通道被拒。快速决定与深度思考因此不可用，故统一到 DeepSeek 官方。
-   现状：`generate_quick_ai`、`generate_deep_ai`、`open_deep_stream` 与 Impulse 两个接口全部使用 `_get_deepseek_client()` 与 `DEEPSEEK_STREAM_MODEL`；`API Key` 仍只来自环境变量。
-   请求参数：Quick 增加 `response_format={"type":"json_object"}` 与 `max_tokens=800`（局部常量 `_QUICK_MAX_TOKENS`）；Deep 仅 `intent=summary` 增加 `response_format`，opening/reply 保持自然语言；三处都显式传 `timeout=30`，避免被客户端级 120 秒默认值覆盖。
-   总开关：`_get_deepseek_client()` 不读取 `AI_ENABLED`，因此三个调用函数内部各自显式保留 `AI_ENABLED=false → 503 AI_DISABLED` 判断。
-   保留项：`_get_client()` 与 `AI_MODEL` 未删除，作为 KOpenAI 备用配置保留，当前已无调用方；`AI_*` 环境变量仍可留存。
-   真实验收：Quick 正常与澄清两类、Deep opening/reply/summary 三类均已在 DeepSeek 官方跑通，记录见 `TASKS.md` 4.6。

### Deep 总结空响应诊断（2026-12-20）

-   仅 `intent=summary` 的空 choices、正文 None、空字符串或纯空白返回 `502 / AI_INVALID_RESPONSE`，提示「AI 未返回有效内容，请稍后重试。」；空正文优先于截断判断，非空截断、JSON 解析与字段校验错误仍按既有逻辑处理。
-   路由向服务传递中间件的 request_id。空总结日志只记录 feature/intent、请求 ID、返回模型、finish_reason、content 类型、原始及去空白后的长度、refusal/tool_calls 是否存在及 choices 数量。标识符限制字符和长度并屏蔽已加载密钥；不记录正文、对话、拒答内容、工具参数或请求头。
-   现有普通 SDK completion 对象不可靠暴露上游 HTTP 状态码，本次不改变 SDK 调用方式、不推断或伪造状态码。缺失模型/finish_reason/请求 ID 记为 `-`。
-   不改服务商、模型、JSON 解析规则、重试和超时。Quick、Deep opening/reply、Deep stream、Impulse 普通与流式行为保持不变；网络间歇性连接异常仍是独立待观察问题。

### 冲动拦截前端流式接入（Stage C，2026-12-14）

-   接口层：`frontend/src/api/impulseStream.ts` 导出 `fetchImpulseReviewStream(payload, options)`，`payload = { question, supplement? }`，`options = { signal?, onEvent? }`；使用原生 `fetch` + `response.body.getReader()`，不复用只解析 JSON 的 `request<T>`，不回落普通 JSON 接口、不切换 Mock。请求复用 `BASE_PATH`、`credentials: 'include'` 与 `Content-Type: application/json`。
-   页面接入：`frontend/src/views/ImpulseView.vue` 以该函数替换原 `fetchImpulseReview` 调用；页面状态为 `empty / loading / ready / error / cancelled`，`loading` 下无流式内容时展示原陪伴式等待，有内容后切换到预览视图。
-   事件消费：

| 事件 | 前端用途 |
| --- | --- |
| `section_start` | 只记录「正在生成 · 分节名」，不创建完成卡片 |
| `section_delta` | 累积到当前分节的临时预览文本（字段切换时换行） |
| `section_complete` | 为该分节创建/更新预览卡片（按 `section + index` 去重覆盖） |
| `mode` | 记录 `analysis / clarification`，澄清态不展示分析分节 |
| `clarification_required` | 切澄清态并清空当前生成分节，正式澄清卡等最终结果 |
| `analysis_ready` | 显式忽略，仅中间信号 |
| `analysis_complete` | 唯一最终结果来源，转换为前端 camelCase 后渲染完整卡片与四种操作 |
| `error` / `[DONE]` | 不进入 `onEvent`，分别转为异常与成功终止校验 |

-   渐进展示关系：`section_start` 设标题 → `section_delta` 只更新草稿 → `section_complete` 才落地卡片；数组字段（`motives`、`costs`、`alternatives`、`unknowns`）按元素 `index` 逐张出现，同一 `section + index` 重复完成只覆盖不新增。所有预览卡都只是过程态，接口返回后整体丢弃。
-   成功判定：只有同时满足「收到合法 `analysis_complete`」与「其后收到 `[DONE]`」才算成功；缺任一、提前 `[DONE]`、帧不完整、JSON 损坏、终态结构映射失败都抛 `AI_INVALID_RESPONSE`，页面进入错误态，不展示不完整结果。`analysis_ready` 不改变页面状态。
-   取消与并发隔离：每次请求创建 `AbortController` 并递增 `requestSeq`；新请求与路由 query 清空时先 abort 旧请求并递增序号；`onEvent` 与 `await` 之后都校验序号，迟到事件与迟到结果均被丢弃。`AbortError` 单独识别，不进入普通失败分支。
-   停止、错误、重试与卸载：用户点「停止生成」→ 递增序号 + abort + 清空临时状态 → 进入 `cancelled` 中性卡片（“已停止这次生成”，不显示失败文案，可重新生成）；网络/后端/解析错误 → `error` 态 + `ErrorState` 重试，重试复用问题与已填补充；组件卸载 → `disposed` 置位、abort 在途请求、停止加载计时器、移除滚动监听，取消不写错误提示。
-   滚动与动效：被动监听 `scroll`，仅当距页面底部 ≤120px 时在 `nextTick` 后跟随新内容；用户上滚后 `followStream` 置否，不再强制拉回；`prefers-reduced-motion: reduce` 时改用瞬时滚动；预览卡片不加旋转、闪烁、弹跳等动画。
-   测试覆盖限制：接口层有 17 项 Mock 自动化测试（分帧、UTF-8、心跳、终态门禁、错误与取消）。页面层因测试运行器为 Node 原生 `node --test`、无法编译 `.vue` 且未引入 vitest/@vue/test-utils/jsdom，**没有自动化测试**，仅有 3 项真实浏览器验证（渐进预览、停止、重生成到最终结果）；澄清模式端到端、并发隔离、卸载取消、滚动跟随、后端 500/断流与 120 秒超时均只做过代码审查。

### 冲动拦截结论到待办的落地（Stage D，2026-12-14）

-   来源准入：`TODO_ALLOWED_SOURCE_TYPES` 默认值 `quick,impulse,deep`（`backend/app/core/config.py`，2026-12-14 起加入 `deep`），可用环境变量覆盖；准入判断与 `422 / SOURCE_NOT_SUPPORTED` 逻辑不变，`manual` 仍默认拒绝，`DECISION_ALLOWED_MODES` 未开放。若本机 `.env` 固定为 `quick`，会覆盖默认值。
-   参数转换：`frontend/src/data/impulseTodoDraft.ts` 为纯函数，`buildImpulseTodoDraft({ action, result, question, today?, alternativeIndex?, edits? })`，`toCreateTodoBody(draft)` 输出后端 snake_case 请求体；`sourceType` 固定 `impulse`。

| 确认动作 | title | goal | next_action | due_date |
| --- | --- | --- | --- | --- |
| 采纳替代方案 | 替代方案标题 | 原问题 | 替代方案说明 | null |
| 修改方案 | 用户编辑标题（必填） | 原问题 | 用户编辑的下一步，留空回退方案说明 | null |
| 设置冷静期 | `冷静期：{原问题}` | 原问题 | 期间可做首条（无则固定兜底文案） | 今天 + 用户确认天数 |
| 仍决定执行 | 原问题 | 原问题（备注并入） | 固定文案「按原计划执行，并记录实际结果」 | null |

-   字段与限制：标题 80、目标 500、下一步 200 字符，超出截断加 `…`；文本合并换行与连续空白；日期按本地时间生成 `YYYY-MM-DD`，冷静期天数取整且至少 1。Todo 没有「验证信号」字段，因此该输入已移除；「仍决定执行」的可选备注并入 `goal`，避免用户填写后不落库。
-   提交与幂等：页面确认后调用 `useTodoStore().createTodo`，幂等键为 `crypto.randomUUID()`，配合待办内容签名（`JSON.stringify(toCreateTodoBody(draft))`），内容不变即复用同一键；提交中禁用按钮，成功后收起面板并展示「已加入我的行动」与「去我的行动」，失败保留内容并可用同一键重试，不自动创建、不回退 Mock。
-   无需迁移：`todos.source_type` 列及其 CHECK 在 `0002_progress` 中已包含 `impulse`，本次只改应用层白名单与前端映射。
-   测试覆盖：`backend/tests/test_todo_source.py` 12 项（fake 会话，不连数据库）、`frontend/tests/impulseTodoDraft.test.ts` 13 项（纯函数）；页面层仍无自动化测试，四种操作均以 Mock SSE + Mock `POST /todos` 在浏览器逐条验证通过（非真实 DeepSeek 链路）。

### 深度思考「下一步」到待办的落地（2026-12-14）

-   参数转换：`frontend/src/data/deepTodoDraft.ts` 为纯函数，`buildDeepTodoDraft({ question, nextStep, edits? })` 输出 `CreateTodoInput`：`title` 与 `nextAction` 默认取选中的 `nextSteps` 条目（可改写，留空回退），`goal` 固定为原始问题，`dueDate` 为 `null`，`sourceType` 固定 `deep`；80/500/200 字符上限与后端一致，超出截断加 `…`；空问题或空下一步抛错。
-   页面交互：总结操作区「加入我的行动」展开内联面板（`nextSteps` 单选 + 可编辑标题/下一步 + 只读目标），仅在用户点击「确认加入」后调用 `useTodoStore().createTodo`；`nextSteps` 为空时按钮置灰。`保存这次决定`（写 `decisions`）与本功能互不影响，不自动创建待办。
-   幂等：以请求体签名（`JSON.stringify(draft)`）决定 `crypto.randomUUID()` 幂等键，内容不变即复用，失败可用同键重试。
-   来源准入：默认白名单加入 `deep`；`todos.source_type` 的 CHECK 自 `0001_initial` 起已包含 `deep`，无迁移。
-   测试：`frontend/tests/deepTodoDraft.test.ts` 8 项纯函数测试；`backend/tests/test_todo_source.py` 覆盖 deep 201、`manual`/未知来源 422、默认白名单。

## 8. 数据实体初稿

候选实体： - User（首版采用匿名会话，是否需要用户实体待阶段 3 数据设计确认） - Decision（决策请求与结果） -
Conversation（深度抉择会话） - Message（会话消息） - Todo（待办） -
TodoProgress / TodoLog（进度记录，可按 MVP 简化） -
GrowthCard（能力卡片）

关系与字段必须先形成数据字典、经产品负责人确认，再创建迁移。不得让 AI
在实现单个页面时自行改数据库结构。

## 9. 安全、隐私与可靠性

-   `.env`、密钥、真实用户数据不得提交 Git。
-   提供 `.env.example`，只放变量名和占位值。
-   模型调用仅在后端进行；设置超时、错误处理和必要的限流。
-   对用户输入和模型输出做校验；不要把模型输出直接当 HTML 渲染。
-   数据访问必须按用户身份或明确的匿名会话边界隔离；认证方案未确定前，不开放真实多用户数据。
-   删除、修改待办和能力卡片必须由用户明确触发。
-   日志避免保存 API Key、密码和不必要的完整对话内容。
-   备份、保留期限、导出和删除策略需在上线前确定。

## 10. 本地开发启动目标

最终开发体验应达到： - MySQL 可独立启动并可连接。 - 后端可通过 Uvicorn
在本地启动。 - 前端可通过 Vite 启动。 - 前端通过环境配置访问后端 API。 -
`.env.example` 可指导新开发者完成配置。 -
README（后续补充）说明安装、启动、测试和常见问题。

具体命令、版本号和依赖锁定在初始化任务执行时由开发环境验证后写入，不在未验证前假定。

## 11. 技术决策记录

### 已确认（阶段 0，2026-11-18）

| 决策项 | 结论 |
| --- | --- |
| TypeScript | 采用 |
| Vue Router | 采用 |
| Pinia | 暂不引入，有跨页面共享状态需求时再申请 |
| Python | 3.11，与现有 3.10.11 并存 |
| Node.js | 24 LTS |
| MySQL | 8.0.27（本机运行中的 `MySQL` 服务） |
| ORM / 迁移 | SQLAlchemy 2.x + Alembic；已执行 `0001`–`0004` 四个迁移 |
| 身份方案 | 首版匿名会话，不强制登录；不做跨设备历史同步 |
| 数据保留 | 对话与决定记录暂存 90 天，支持用户删除；暂不做导出 |
| 终端范围 | MVP 以桌面端为主 |
| API 返回格式 | 按本文件第 5 节统一响应结构执行 |
| 开发数据库 | `shinian_dev`（utf8mb4），含 `anonymous_sessions`、`todos`、`progress`、`decisions`、`growth_cards` 与 `alembic_version` |
| AI 接入 | 已接入 DeepSeek 官方接口，Quick / Deep / Impulse 三种模式于 2026-12-14 完成真实验收 |
| AI 开发工具 | Trae；不安装 VS Code AI 扩展（N/A，不作为阻塞项） |

### 仍待确认

1.  其他接口是否需要流式输出；深度思考与冲动拦截已提供独立 SSE，各自的普通 JSON 接口保留。
2.  DeepSeek 真实模型 ID、超时、重试、限流和费用上限（AI 接入阶段确认）。
3.  部署平台、域名、HTTPS、备份与监控方案。

## 12. 架构变更规则

任何技术栈、数据库结构、API
统一格式或模块边界变更，先说明原因、影响范围、迁移方案和回滚方案，经产品负责人确认后执行。
