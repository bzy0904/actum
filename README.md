# 拾念 Actum

**线上体验：<https://actum-production.up.railway.app>**

一个帮助用户处理犹豫、审视冲动、厘清选择，并把明确决定转化为行动的 AI 个人决策与行动陪伴项目。

设计目标是「温柔但清醒、保留用户自主权」：AI 提供思考方向，最终决定由用户作出；只有用户明确操作，才创建行动、保存决定或沉淀成长记录。

> 已完成 Railway 公网部署（地址见上）。线上为单服务架构：FastAPI 同源提供 `/api/v1` 与 Vue 构建产物，MySQL 独立托管，AI 调用 DeepSeek。公网可访问不代表已通过生产安全审计，安全、备份恢复与性能验收仍需单独进行。本文依据当前仓库代码整理。

## 项目用途

拾念面向「想清楚再行动」的日常场景：几个选项之间难以取舍、被一时冲动推着要做决定、或者已经决定却停在半路。它把模糊的感受拆成可以判断的问题，再把明确的选择落成能追踪的行动，而不替用户拍板。

典型路径是四步，每一步都可以停下：

1. **说清楚**：用一句话写下正在犹豫的事，再按当下状态选择 Quick、Deep 或 Impulse 之一进入。
2. **想明白**：AI 给出倾向、理由、风险、未知信息和下一步；页面只呈现建议，是否采纳、保存或继续追问由用户决定。
3. **动手**：只把确认过的下一步转成行动，行动带状态、目标、截止日期和进展记录。
4. **回头看**：从已完成的行动沉淀成长卡片，也可回看并删除保存过的 Deep 决定记录。

## 主要功能

| 功能 / 页面 | 当前实现 |
| --- | --- |
| 首页 `/` | 产品介绍、问题输入及三种决策模式入口 |
| 注册与登录 `/register`、`/login` | 用户名注册、可选邮箱；用户名或邮箱登录、退出及登录态恢复；AI 和个人数据页面需要登录 |
| 快速决定 Quick `/quick` | 调用真实 AI 返回倾向、理由、下一步和风险提示；支持澄清、重试及进入深度抉择。确认仅提供页面反馈，不保存决定、不创建待办 |
| 深度抉择 Deep `/deep` | 多轮对话、开场/回复 SSE 流式显示、阶段性总结；用户主动保存总结快照或将下一步转为行动；本地草稿按账号隔离 |
| 冲动拦截 Impulse `/impulse` | 澄清或分析动机、成本、未知信息、替代方案和冷静期；页面流式展示，支持停止和重试；用户确认采纳、修改方案、设置冷静期或仍执行后创建行动 |
| 我的行动 `/actions` | 待办列表、状态流转、标题/目标/下一步/截止日期编辑、删除、进展记录；编辑使用版本校验，冲突不会静默覆盖 |
| 我的成长 `/growth` | 从已完成行动沉淀成长卡片，查看、编辑和删除卡片；查看与删除已保存的 Deep 决定记录 |

账号数据由后端按 `user_id` 限定访问，前端在身份变化时清理行动缓存，并按账号保存 Deep 草稿。登录、注册会认领当前匿名会话下尚未归属账号的历史数据，不认领其他账号数据。密码以 scrypt 哈希保存；会话使用 HttpOnly Cookie，前端不保存密码或访问令牌。上述实现及自动化测试不等于已经完成生产安全审计。

## 技术栈

- 前端：Vue 3、TypeScript、Vite、Vue Router，原生 CSS 与项目组件。
- 后端：Python、FastAPI、Pydantic、SQLAlchemy、PyMySQL。
- 数据库与迁移：MySQL、Alembic（本地开发基线为 8.0.27，线上使用 Railway 托管实例，版本以平台控制台为准）。
- AI：后端通过 OpenAI Python SDK 的 `AsyncOpenAI` 调用 DeepSeek 的 Chat Completions 兼容接口；流式功能使用 SSE。
- 测试：后端 `unittest`，前端 Node.js 内置测试运行器；类型检查使用 `vue-tsc` 和 `tsc`。
- 部署：Railway 单服务 + 独立 MySQL；Docker 多阶段构建先产出前端静态文件，再由 FastAPI 同源托管，公网 HTTPS 由平台提供。

依赖版本以 `backend/requirements.txt` 和 `frontend/package-lock.json` 为准。

## 项目目录

```text
.
├── README.md
├── .env.example                 # 后端配置模板，不含真实凭据
├── PRD.md / TECH.md             # 产品与技术文档
├── RULES.md                     # 协作与提交规则
├── Dockerfile                   # 部署镜像：构建前端后由后端同源托管
├── .dockerignore
├── backend/
│   ├── app/
│   │   ├── main.py              # FastAPI 入口
│   │   ├── api/                 # HTTP 路由与身份依赖
│   │   ├── core/                # 环境配置、数据库、错误与中间件
│   │   ├── models/              # SQLAlchemy 模型
│   │   ├── schemas/             # 请求及结果校验
│   │   └── services/            # AI、账号、行动和成长业务
│   ├── alembic/versions/        # 0001 至 0005 数据库迁移
│   ├── alembic.ini
│   ├── requirements.txt
│   └── tests/
├── frontend/
│   ├── src/                     # 页面、组件、路由、API、状态及类型
│   ├── public/
│   ├── tests/
│   ├── package.json
│   ├── package-lock.json
│   └── vite.config.ts
└── docs/                        # 数据设计和视觉规范
```

## 本地开发环境

已验证的本地基线为 Python 3.11.9、Node.js 24.22.3、npm 11.19.1、MySQL 8.0.27。其他版本或平台需自行验证；未承诺任意 Python/Node/MySQL 版本均兼容。

以下示例以 Windows PowerShell 为主，从项目根目录开始；使用 `npm.cmd` 避免 PowerShell 的脚本执行策略阻止 `npm.ps1`。macOS/Linux 使用 `python3`、`npm` 和 `.venv/bin/python` 对应执行，跨平台完整流程尚未验收。

### 1. 准备后端和环境文件

```powershell
python -m venv backend/.venv
backend/.venv/Scripts/python.exe -m pip install -r backend/requirements.txt
```

确认上述 `python` 为 Python 3.11；安装了 Windows Python Launcher 时可使用 `py -3.11` 创建虚拟环境。

**仅在根目录不存在 `.env` 时**，复制模板：

```powershell
Copy-Item .env.example .env
```

不要覆盖已有 `.env`。手动填写数据库连接信息；API Key 只填在后端环境变量或这个被 Git 忽略的文件中，不放入前端、截图、日志或仓库。

### 2. 准备 MySQL 数据库

先确认 MySQL 实例和端口，避免多个服务争用 3306。使用你自己的管理员账号交互登录，密码通过提示输入，不写进命令行：

```powershell
mysql -u admin_user -p
```

`admin_user` 是账号占位符。仅对新开发环境、确认库名后执行：

```sql
CREATE DATABASE IF NOT EXISTS shinian_dev CHARACTER SET utf8mb4;
```

在 `.env` 设置 `DB_HOST`、`DB_PORT`、`DB_NAME`、`DB_USER`、`DB_PASSWORD`、`DB_CHARSET`。模板账号和密码必须替换为实际值；生产环境不要使用 root，应分别规划迁移所需权限和应用运行的最小权限。

已有数据库不得为解决启动问题而删除、重建或导入来历不明的备份。备份、恢复和授权流程需要单独确认。

### 3. 检查并执行 Alembic 迁移

FastAPI 启动不会自动建表或执行迁移。确认连接的是目标开发库后，从 `backend` 目录执行：

```powershell
cd backend
.venv/Scripts/python.exe -B -m alembic heads
.venv/Scripts/python.exe -B -m alembic current
```

迁移链为 `0001_initial` → `0002_progress` → `0003_decisions` → `0004_growth_cards` → `0005_users_auth`。当前文件 head 应为 `0005_users_auth`，包含 users 表及账号归属字段，并将 Todo、Decision 的创建幂等唯一键调整为 `(user_id, client_request_id)`，将 Progress 调整为 `(todo_id, client_request_id)`；Progress 重放还会联查 Todo 校验当前账号归属。0005 不删除旧业务字段、不清空数据、不重建表；发布或拉取源码时不能遗漏这个文件。

**下面的命令会修改数据库结构**：仅在已确认目标数据库、已有数据的备份与迁移方案后执行。

```powershell
.venv/Scripts/python.exe -B -m alembic upgrade head
.venv/Scripts/python.exe -B -m alembic current
```

已经在 head 的库无需重建。不要用 `stamp` 跳过实际迁移，不要随意执行 `downgrade`。Alembic 的实际连接来自根目录 `.env` / 进程环境变量，`alembic.ini` 内的占位连接串不是实际数据库凭据。

### 4. 启动 FastAPI

在 `backend` 目录的新终端执行并保持终端运行：

```powershell
.venv/Scripts/python.exe -B -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```

- API 前缀：`http://127.0.0.1:8000/api/v1`
- 健康检查：`http://127.0.0.1:8000/api/v1/health`
- 接口文档：`http://127.0.0.1:8000/docs`

健康检查仅表示应用可以响应，不证明数据库或上游模型可用。配置在进程启动时加载，更改 `.env` 后需要重启后端。上述命令未启用自动重载。

### 5. 安装并启动 Vue 前端

另开终端，从项目根目录进入前端：

```powershell
cd frontend
npm.cmd ci
npm.cmd run dev -- --host 127.0.0.1 --port 5173 --strictPort
```

打开 `http://127.0.0.1:5173/`，注册独立测试账号后体验功能。前端统一请求同源 `/api/v1`，开发服务器将 `/api` 代理到 `http://127.0.0.1:8000`。

端口被占用时先确认占用进程，不要直接结束未知服务。不要混用不同域名访问同一开发会话；如需修改端口或 Origin，应同步核对 Vite 代理及后端 CORS 配置。

## 公网部署（Railway）

线上由一个应用服务与一个 MySQL 服务组成，不额外拆分前端服务：

- 构建：根目录 `Dockerfile` 多阶段构建，先在 Node 阶段执行 `npm ci && npm run build` 生成 `frontend/dist`，再复制进 Python 运行时镜像。
- 启动：容器内先执行 `alembic upgrade head`，再以 `uvicorn app.main:app --host 0.0.0.0 --port $PORT` 启动；首次部署会自动补齐迁移，重复启动不会重复迁移。
- 同源托管：`/api/v1/*` 由 FastAPI 路由响应，其余路径回退到 `index.html` 以支持 Vue Router 的 History 模式刷新；前端与 API 同源，不需要额外的跨域代理，但 `CORS_ALLOWED_ORIGINS` 仍须包含线上站点的准确 Origin，后端会据此校验修改类请求的来源。
- 配置：数据库连接由平台变量映射到 `DB_*`；`APP_ENV=production` 时会话 Cookie 带 `Secure`；`CORS_ALLOWED_ORIGINS` 必须填写线上的精确 Origin（含协议、不带尾斜杠），否则注册、登录等修改类请求会被来源校验拒绝。
- 平台自有能力（HTTPS 证书、域名、休眠策略、日志查看）以 Railway 控制台为准；日志轮转、监控告警与备份策略不随部署自动具备。

## 环境变量与 AI 配置

后端从项目根目录 `.env` 加载配置，已存在的进程环境变量优先；前端无需持有 AI 密钥。完整的当前有效配置项及用途见 `.env.example`。

| 配置组 | 用途 |
| --- | --- |
| `APP_ENV`、`API_V1_PREFIX` | 环境标识及后端 API 前缀；前端当前固定 `/api/v1`，不要只改后端前缀 |
| `DB_*` | MySQL 连接、数据库名称、账号、密码与字符集 |
| `CORS_ALLOWED_ORIGINS` | 逗号分隔的精确 Origin 白名单，也用于修改类接口来源校验；不使用 `*` |
| `SESSION_COOKIE_NAME`、`SESSION_TTL_DAYS`、`SESSION_RENEW_THRESHOLD_DAYS`、`SESSION_COOKIE_SECURE` | 会话 Cookie 名称、有效期、续期阈值和 HTTPS 安全标记 |
| `AI_ENABLED` | 三种模式共用的 AI 开关，模板默认关闭以避免意外产生费用 |
| `DEEPSEEK_API_KEY`、`DEEPSEEK_BASE_URL`、`DEEPSEEK_STREAM_MODEL` | 当前 Quick、Deep 和 Impulse 全部使用的密钥、地址及模型标识 |
| `AI_TIMEOUT_SECONDS`、`AI_MAX_TOKENS` | Quick/Deep 请求超时及 Deep 开场/回复的输出 token 上限 |
| `TODO_ALLOWED_SOURCE_TYPES`、`DECISION_ALLOWED_MODES` | 业务来源和模式准入白名单，不应作为随意开启未完成产品功能的开关 |

启用真实 AI 时，仅在本地 `.env` 或后端运行环境中填写 `DEEPSEEK_API_KEY`，确认费用后设置 `AI_ENABLED=true` 并重启后端。模板采用当前代码默认地址 `https://api.deepseek.com`、模型标识 `deepseek-chat`；模型的账户可用性和上游别名映射需由服务商实际返回确认，不在文档中保证永久不变。

调用使用 `chat.completions.create`：Quick、Impulse 和 Deep 总结请求 `response_format={"type":"json_object"}`，随后由后端解析/校验；Deep 普通回复和流式回复返回自然语言。项目未请求 `json_schema` Structured Outputs，不能把兼容 Chat Completions 等同于支持全部 OpenAI 参数。

| 路径 | 当前超时 | 输出 token 上限 |
| --- | --- | --- |
| Quick | `AI_TIMEOUT_SECONDS`，默认 30 秒 | 局部常量 800 |
| Deep 开场/回复（含流式） | `AI_TIMEOUT_SECONDS`，默认 30 秒；并非流式全程硬截止 | `AI_MAX_TOKENS`，默认 300 |
| Deep 总结 | `AI_TIMEOUT_SECONDS`，默认 30 秒 | 局部常量 1600 |
| Impulse 普通 | 仅该功能局部 90 秒 | 局部常量 4096 |
| Impulse 流式 | 全链路总时限 120 秒，15 秒心跳 | 局部常量 4096 |

SDK 客户端设置 `max_retries=0`，失败不会回退伪造答案；用户主动重试会再次调用服务并可能产生费用。Deep 总结为空时返回 `502 / AI_INVALID_RESPONSE` 和「AI 未返回有效内容，请稍后重试。」；非空 JSON 解析/字段错误保持单独处理。

**旧配置辨别**：代码仍读取 `AI_API_KEY`、`AI_BASE_URL`、`AI_MODEL`，但原 KOpenAI 客户端不被当前业务调用，不需要为其配置密钥；`AI_SUMMARY_MAX_TOKENS` 虽仍被读取，却不控制当前总结上限。`APP_HOST`、`APP_PORT` 也未用于当前 Uvicorn 启动入口，监听地址以命令行参数为准。为避免误导，这些非当前业务必需项不列入新模板；没有删除代码或改动既有 `.env`。

## 后端接口概览

以下路径均以 `/api/v1` 为前缀，具体字段和错误结构以本地 `/docs` 及 Pydantic 模型为准。

| 方法与路径 | 用途 |
| --- | --- |
| `GET /health` | 应用存活检查 |
| `POST /auth/register`、`POST /auth/login`、`POST /auth/logout`、`GET /auth/me` | 账号与会话 |
| `POST /decisions/quick` | Quick 分析，不自动保存 |
| `POST /ai/deep/reply` | Deep 开场、回复、总结；开场/回复支持 `stream=true` |
| `POST /decisions/impulse-review`、`POST /decisions/impulse-review/stream` | Impulse 普通及流式分析 |
| `POST /todos`、`GET /todos`、`PATCH /todos/{id}`、`DELETE /todos/{id}` | 行动管理 |
| `POST /todos/{id}/progress`、`GET /todos/{id}/progress` | 新增和查询行动进展 |
| `POST /growth-cards`、`GET /growth-cards`、`PATCH /growth-cards/{id}`、`DELETE /growth-cards/{id}` | 成长卡片 |
| `POST /decisions`、`GET /decisions`、`DELETE /decisions/{id}` | 保存、查询、删除 Deep 总结快照 |

个人数据和 AI 接口要求登录；修改类接口要求合法 Origin。部分创建接口要求 UUID `Idempotency-Key`，Todo 更新要求 `If-Match` 版本。普通 JSON 响应使用 `success / data / error / request_id` 结构；SSE 建流后通过流事件报告错误，不能只凭 HTTP 200 判定完整成功。

## 测试与构建

最近一次完整验证（2026-12-21）：后端 264 项、前端 112 项全部通过，应用/配置 TypeScript 检查及生产构建通过。后端测试进程禁止真实 MySQL 连接，AI 使用测试替身；此处不代表真实 MySQL 迁移回滚、真实双账号浏览器、跨源预检或公网验收已经完成。

### 后端

在 `backend` 目录运行。现有部分 AI 单测依赖开关开启并注入测试客户端，因此下面仅对测试进程设置 `AI_ENABLED=true`，不修改 `.env`，并阻止真实 MySQL 连接：

```powershell
.venv/Scripts/python.exe -B -c "import os, unittest; from unittest.mock import patch; patch.dict(os.environ, {'AI_ENABLED': 'true'}).start(); patch('pymysql.connect', side_effect=AssertionError('No real database in tests')).start(); result = unittest.TextTestRunner(verbosity=2).run(unittest.TestLoader().discover('tests', pattern='test_*.py')); raise SystemExit(not result.wasSuccessful())"
```

测试使用替身客户端和模拟数据库会话，不需要真实 AI Key。不要把生产账号、对话或数据库数据作为测试样例。可把 discover 的 pattern 改为 `test_deep_empty_response.py` 运行总结空响应定向测试。

### 前端

在 `frontend` 目录运行：

```powershell
npm.cmd test
.\node_modules\.bin\vue-tsc.cmd --noEmit --incremental false -p tsconfig.app.json
.\node_modules\.bin\tsc.cmd --noEmit --incremental false -p tsconfig.node.json
npm.cmd run build
```

构建产物位于 `frontend/dist/`，不应提交源码仓库。`npm.cmd run preview` 仅用于本地检查构建产物，不是生产部署方案，也不能假定开发代理随静态产物发布。测试包括账号草稿/缓存隔离、待办编辑、API 映射和 SSE 协议等；部分页面测试使用内存渲染及 SSR，不替代真实浏览器验收。

## 当前限制与部署注意事项

- 已完成 Railway 公网部署，但不提供生产安全保证：公网可访问不等于已经通过安全审计、备份恢复或性能验收。
- 当前没有密码找回、邮箱验证、账号注销/完整个人数据导出、自动提醒或社交分享功能；Quick 确认不创建待办，也没有通用手动创建行动页面。
- Deep 对话草稿存于本机浏览器，不是云端完整聊天记录；按账号命名空间隔离不等于共享电脑上的隐私清除。仅用户主动保存的总结快照进入数据库。
- 保存决定的 `result_source` 当前仍由 `backend/app/services/decision.py` 写入历史常量 `mock`；这不是 AI 调用回退，实际 AI 走 DeepSeek。该元数据一致性问题尚待单独修复。
- 业务记录有到期过滤，但自动物理清理、备份保留、完整删除策略及恢复演练尚未形成生产闭环。不要把设计文档里的计划当作已运行的定时任务。
- 尚未实现完整的登录/注册/AI 服务端限流、费用配额与并发硬上限。上游间歇性连接失败和空响应可能继续发生，错误提示修复不等于上游稳定性问题消失。
- 生产环境需保证 HTTPS、`APP_ENV=production`、安全 Cookie、正式数据库账号与准确的 CORS 白名单；线上 HTTPS 由平台提供，域名变更后必须同步更新 `CORS_ALLOWED_ORIGINS`。账号 Cookie 当前为 `SameSite=Lax`，跨站部署需单独验证，不能仅调整 CORS 就认为可用。
- 静态资源服务、SPA 路由回退与进程托管已由容器内的 FastAPI 承担；日志轮转、监控和告警尚未配置，SSE 在公网反向代理下的缓冲与断连表现需以实际环境验证为准。不要直接把 Vite 开发服务器暴露到公网。
- 全局异常日志仍有潜在 SQL 参数泄露风险，需上线前收敛和验证脱敏；健康检查不覆盖依赖就绪状态。生产数据库应使用最小权限运行账号，与迁移权限分离。
- `.env`、密钥、数据库备份、用户导出、日志和私钥不得提交；`.gitignore` 不会保护已经被跟踪的敏感文件。发布前应复核未提交代码、迁移完整性、文档隐私及授权范围。

产品和阶段历史可查阅 `PRD.md`、`TECH.md` 与 `docs/`；其中早期条目不应替代当前代码和实际验收结论。
