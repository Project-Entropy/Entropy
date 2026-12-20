"""FastAPI server exposing Entropy as an OpenAI-style HTTP API.

Run:
    python server.py            # or: uvicorn server:app --port 8000

Endpoints:
    GET  /health                -> {"status": "ok"} (no auth)
    GET  /v1/models             -> the ent- key's available_models (auth)
    POST /v1/chat/completions   -> blocking or SSE streaming (auth)
    GET  /v1/usage              -> token/request usage for the ent- key (auth)

Auth: `Authorization: Bearer ent-…` (or `X-API-Key: ent-…`).
Errors use the structured catalog in entropy/errors.py / docs/ERROR_CATALOG.md.
The request body accepts OpenAI-style `messages`, plus Entropy extras:
`fallbacks`/`fallback` (list of alternative `provider/model` strings),
`grounding` (or its alias `search_grounding`): "off" | "on" | "auto",
and `stream`: true for SSE deltas ending in `data: [DONE]`.
"""

import json
import os
import time
import uuid
from datetime import datetime, timezone
from typing import Optional

from fastapi import FastAPI, Request
from fastapi.responses import JSONResponse, StreamingResponse
from pydantic import BaseModel

from entropy import Entropy, store
from entropy.errors import EntropyError, InvalidKeyError, ProviderError
from entropy.providers import USER_DAILY_QUOTA

DB_PATH = os.getenv("ENTROPY_DB_PATH") or None

app = FastAPI(title="Project Entropy", version="0.1.0")


class ChatRequest(BaseModel):
    model: str
    messages: Optional[list] = None
    query: Optional[str] = None
    grounding: Optional[str] = None
    search_grounding: Optional[str] = None  # alias for grounding
    fallbacks: Optional[list] = None
    fallback: Optional[list] = None
    stream: bool = False


def _ent_key_from(request: Request):
    auth = request.headers.get("authorization", "")
    if auth.lower().startswith("bearer "):
        return auth[7:].strip()
    return request.headers.get("x-api-key") or None


def _error_response(error):
    if isinstance(error, EntropyError):
        return JSONResponse(error.to_dict(), status_code=error.status_code)
    wrapped = ProviderError(str(error))
    return JSONResponse(wrapped.to_dict(), status_code=wrapped.status_code)


def _require_user(ent_key):
    """Return (user, error_response); exactly one is not None."""
    user = store.get_user(ent_key, db_path=DB_PATH) if ent_key else None
    if user is None:
        return None, _error_response(InvalidKeyError())
    return user, None


def _sse(payload):
    return f"data: {json.dumps(payload)}\n\n"


@app.get("/health")
def health():
    return {"status": "ok"}


@app.get("/v1/models")
def list_models(request: Request):
    _user, error = _require_user(_ent_key_from(request))
    if error:
        return error
    return {
        "object": "list",
        "data": [
            {
                "id": model_id,
                "object": "model",
                "created": 0,
                "owned_by": model_id.split("/", 1)[0],
            }
            for model_id in _user["available_models"]
        ],
    }


@app.get("/v1/usage")
def usage(request: Request):
    ent_key = _ent_key_from(request)
    _user, error = _require_user(ent_key)
    if error:
        return error
    day_start = datetime.now(timezone.utc).strftime("%Y-%m-%d 00:00:00")
    return {
        "quota_requests_per_day": USER_DAILY_QUOTA,
        "requests_today": store.count_usage(
            ent_key, None, day_start, db_path=DB_PATH
        ),
        **store.usage_summary(ent_key, db_path=DB_PATH),
    }


@app.post("/v1/chat/completions")
def chat_completions(payload: ChatRequest, request: Request):
    ent_key = _ent_key_from(request)
    _user, error = _require_user(ent_key)
    if error:
        return error

    grounding = payload.grounding or payload.search_grounding or "off"
    fallbacks = payload.fallbacks or payload.fallback

    if payload.stream:
        return StreamingResponse(
            _stream_chat(ent_key, payload, grounding, fallbacks),
            media_type="text/event-stream",
            headers={
                "Cache-Control": "no-cache",
                "X-Accel-Buffering": "no",
            },
        )

    try:
        client = Entropy(
            entropy_api_key=ent_key,
            model=payload.model,
            query=payload.query,
            messages=payload.messages,
            grounding=grounding,
            fallbacks=fallbacks,
            db_path=DB_PATH,
        )
        return client.output
    except Exception as error:
        return _error_response(error)


def _stream_chat(ent_key, payload, grounding, fallbacks):
    chunk_id = f"chatcmpl-{uuid.uuid4().hex[:12]}"
    created = int(time.time())

    def chunk(delta, finish_reason=None, usage=None):
        body = {
            "id": chunk_id,
            "object": "chat.completion.chunk",
            "created": created,
            "model": payload.model,
            "choices": [
                {
                    "index": 0,
                    "delta": delta,
                    "finish_reason": finish_reason,
                }
            ],
        }
        if usage is not None:
            body["usage"] = usage
        return _sse(body)

    try:
        client = Entropy(
            entropy_api_key=ent_key,
            model=payload.model,
            query=payload.query,
            messages=payload.messages,
            grounding=grounding,
            fallbacks=fallbacks,
            stream=True,
            db_path=DB_PATH,
        )
        for delta in client.stream():
            yield chunk({"content": delta})
        yield chunk({}, finish_reason="stop", usage=client.output["usage"])
    except EntropyError as error:
        yield _sse(error.to_dict())
    except Exception as error:  # noqa: BLE001 - surfaced as structured SSE error
        yield _sse(ProviderError(str(error)).to_dict())
    yield "data: [DONE]\n\n"


if __name__ == "__main__":
    import uvicorn

    uvicorn.run(app, host="127.0.0.1", port=8000)
