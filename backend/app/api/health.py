import uuid

from fastapi import APIRouter
from pydantic import BaseModel

from app.core.config import API_V1_PREFIX

router = APIRouter(prefix=API_V1_PREFIX, tags=["system"])


class HealthData(BaseModel):
    service: str
    status: str


class HealthResponse(BaseModel):
    success: bool
    data: HealthData | None
    error: dict | None
    request_id: str


@router.get("/health", response_model=HealthResponse)
def health_check() -> HealthResponse:
    return HealthResponse(
        success=True,
        data=HealthData(service="shinian-api", status="ok"),
        error=None,
        request_id=uuid.uuid4().hex,
    )
