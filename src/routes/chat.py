"""Chat endpoints: one buffered, one streamed.

The streaming endpoint is a plain `def` returning a synchronous generator.
Starlette iterates that in a threadpool, so a blocking vendor SDK cannot stall
the event loop — which an `async def` calling the same SDK would.
"""

import json

from fastapi import APIRouter
from fastapi.responses import StreamingResponse

from src.controllers.ChatController import ChatController
from src.core.config import get_settings
from src.models.chat import ChatRequest, ChatResponse
from src.stores.llm.protocols import LLMRequest

chat_router = APIRouter(tags=["chat"])


def _to_domain(payload: ChatRequest) -> LLMRequest:
    settings = get_settings()
    return LLMRequest(
        messages=[message.to_domain() for message in payload.messages],
        system=payload.system,
        max_tokens=payload.max_tokens or settings.llm_max_tokens,
        temperature=payload.temperature,
    )


@chat_router.post("/chat", response_model=ChatResponse)
def chat(payload: ChatRequest) -> ChatResponse:
    response = ChatController().reply(_to_domain(payload))
    return ChatResponse.from_domain(response)


@chat_router.post("/chat/stream")
def chat_stream(payload: ChatRequest) -> StreamingResponse:
    """Server-sent events: `{"text": "..."}` deltas, then one `{"done": true}`
    frame carrying the assembled response (usage, model, any error)."""
    controller = ChatController()
    chunks = controller.stream_reply(_to_domain(payload))

    def events():
        for chunk in chunks:
            if chunk.done:
                final = ChatResponse.from_domain(chunk.response) if chunk.response else None
                frame = {"done": True, "response": final.model_dump() if final else None}
            else:
                frame = {"done": False, "text": chunk.text}
            yield f"data: {json.dumps(frame, ensure_ascii=False)}\n\n"

    return StreamingResponse(
        events(),
        media_type="text/event-stream",
        headers={"Cache-Control": "no-cache", "X-Accel-Buffering": "no"},
    )
