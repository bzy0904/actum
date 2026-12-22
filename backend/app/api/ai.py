"""AI 接口：深度思考模式的开场、单轮回复与阶段性总结。"""

from fastapi import APIRouter, Depends, Request
from fastapi.responses import StreamingResponse

from app.api.deps import require_login, require_origin
from app.core.config import API_V1_PREFIX
from app.core.responses import success_response
from app.schemas.ai import DeepAIRequest
from app.services.ai import generate_deep_ai, iter_sse, open_deep_stream

router = APIRouter(prefix=f"{API_V1_PREFIX}/ai", tags=["ai"])


@router.post(
    "/deep/reply", dependencies=[Depends(require_origin), Depends(require_login)]
)
async def deep_reply_endpoint(payload: DeepAIRequest, request: Request):
    # 开场与普通回复支持流式；总结保持一次性 JSON（结构化解析需要完整内容）
    if payload.stream and payload.intent in {"opening", "reply"}:
        stream = await open_deep_stream(payload)
        return StreamingResponse(
            iter_sse(stream, payload.intent),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
                "Connection": "keep-alive",
            },
        )

    data = await generate_deep_ai(
        payload, request_id=getattr(request.state, "request_id", None)
    )
    return success_response(data, request)
