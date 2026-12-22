"""应用配置：从项目根目录 .env 读取，缺失时使用开发默认值。"""

import os
from pathlib import Path

from dotenv import load_dotenv

ROOT_DIR = Path(__file__).resolve().parents[3]
load_dotenv(ROOT_DIR / ".env")

APP_NAME = "拾念 API"
APP_ENV = os.getenv("APP_ENV", "development")
APP_HOST = os.getenv("APP_HOST", "127.0.0.1")
APP_PORT = int(os.getenv("APP_PORT", "8000"))
API_V1_PREFIX = os.getenv("API_V1_PREFIX", "/api/v1")


def _split_env_list(value: str) -> list[str]:
    return [item.strip() for item in value.split(",") if item.strip()]


# 跨域来源精确白名单（禁止 * 与后缀匹配）
CORS_ALLOWED_ORIGINS = _split_env_list(
    os.getenv(
        "CORS_ALLOWED_ORIGINS",
        "http://127.0.0.1:5173,http://localhost:5173",
    )
)

# 匿名会话
SESSION_COOKIE_NAME = os.getenv("SESSION_COOKIE_NAME", "shinian_session")
SESSION_TTL_DAYS = int(os.getenv("SESSION_TTL_DAYS", "90"))
SESSION_RENEW_THRESHOLD_DAYS = int(os.getenv("SESSION_RENEW_THRESHOLD_DAYS", "45"))
# 生产环境开启 Secure；本地 HTTP 开发可关闭
SESSION_COOKIE_SECURE = os.getenv(
    "SESSION_COOKIE_SECURE", "true" if APP_ENV == "production" else "false"
).lower() in {"1", "true", "yes", "on"}

# 首批 Todo 来源准入白名单
# Impulse 的四种结论动作、Deep 的「下一步」都在用户确认后才创建待办，
# 因此默认放行 quick、impulse 与 deep；manual 维持默认拒绝，需要时再通过环境变量放开。
TODO_ALLOWED_SOURCE_TYPES = _split_env_list(
    os.getenv("TODO_ALLOWED_SOURCE_TYPES", "quick,impulse,deep")
)

# 首批 Decision 模式准入白名单
DECISION_ALLOWED_MODES = _split_env_list(
    os.getenv("DECISION_ALLOWED_MODES", "deep")
)

# 第三方 AI（OpenAI 兼容接口）；默认关闭，避免误用真实额度
AI_ENABLED = os.getenv("AI_ENABLED", "false").lower() in {"1", "true", "yes", "on"}
AI_API_KEY = os.getenv("AI_API_KEY", "").strip()
AI_BASE_URL = os.getenv("AI_BASE_URL", "").strip().rstrip("/")
AI_MODEL = os.getenv("AI_MODEL", "deepseek-v4-pro").strip()
AI_TIMEOUT_SECONDS = float(os.getenv("AI_TIMEOUT_SECONDS", "30"))
# 普通回复约 300 token，足够覆盖 140 字以内的回答并留出余量
AI_MAX_TOKENS = int(os.getenv("AI_MAX_TOKENS", "300"))
# 阶段性总结需要结构化 JSON，单独给更高上限
AI_SUMMARY_MAX_TOKENS = int(os.getenv("AI_SUMMARY_MAX_TOKENS", "900"))

# Impulse 独立流式上游；不依赖原 OpenAI 兼容客户端的配置
DEEPSEEK_API_KEY = os.getenv("DEEPSEEK_API_KEY", "").strip()
DEEPSEEK_BASE_URL = os.getenv(
    "DEEPSEEK_BASE_URL", "https://api.deepseek.com"
).strip().rstrip("/")
DEEPSEEK_STREAM_MODEL = os.getenv("DEEPSEEK_STREAM_MODEL", "deepseek-chat").strip()
