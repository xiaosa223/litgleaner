import asyncio
import json
from collections.abc import AsyncIterator

from fastapi.responses import StreamingResponse

from litgleaner.application.qa_live import LiveSubscription


async def _events(subscription: LiveSubscription) -> AsyncIterator[str]:
    loop = asyncio.get_running_loop()
    ready = asyncio.Event()

    def wakeup() -> None:
        if not loop.is_closed():
            loop.call_soon_threadsafe(ready.set)

    subscription.set_wakeup(wakeup)
    try:
        while not subscription.closed:
            ready.clear()
            event = subscription.get(0)
            if event is None:
                if subscription.closed:
                    break
                try:
                    await asyncio.wait_for(ready.wait(), timeout=15)
                except TimeoutError:
                    yield ": heartbeat\n\n"
                continue
            keys = {
                "phase": "phase",
                "draft": "text",
                "final": "question_id",
                "error": "message",
                "not_live": "message",
            }
            data = json.dumps({keys[event.kind]: event.data}, ensure_ascii=False)
            yield f"event: {event.kind}\ndata: {data}\n\n"
    finally:
        subscription.set_wakeup(None)
        subscription.close()


def qa_sse_response(subscription: LiveSubscription) -> StreamingResponse:
    return StreamingResponse(
        _events(subscription),
        media_type="text/event-stream",
        headers={"X-Accel-Buffering": "no", "Cache-Control": "no-cache"},
    )
