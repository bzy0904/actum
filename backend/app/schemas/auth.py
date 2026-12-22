"""账号接口请求模型。"""

from pydantic import BaseModel, ConfigDict, Field


class RegisterRequest(BaseModel):
    """POST /api/v1/auth/register 的请求体；邮箱可以省略。"""

    model_config = ConfigDict(extra="forbid")

    username: str = Field(min_length=1, max_length=40)
    email: str | None = Field(default=None, max_length=120)
    password: str = Field(min_length=1, max_length=128)


class LoginRequest(BaseModel):
    """POST /api/v1/auth/login 的请求体；identifier 可填用户名或邮箱。"""

    model_config = ConfigDict(extra="forbid")

    identifier: str = Field(min_length=1, max_length=120)
    password: str = Field(min_length=1, max_length=128)
