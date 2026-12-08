# AI-assisted: Claude Code; reviewed/modified by Phey.
"""Structured JSON logs with request_id, hashed user id and latency. Raw user ids never hit the logs."""
from __future__ import annotations

import hashlib
import json
import logging
import time
import uuid

from starlette.responses import JSONResponse

from starlette.middleware.base import BaseHTTPMiddleware

from .metrics import REQUEST_LATENCY


class JsonFormatter(logging.Formatter):
    def format(self, record: logging.LogRecord) -> str:
        out = {"ts": round(record.created, 3), "level": record.levelname, "logger": record.name, "msg": record.getMessage()}
        out |= getattr(record, "fields", {})
        if record.exc_info:
            out["exc"] = self.formatException(record.exc_info)
        return json.dumps(out)


def setup_logging(level: str = "INFO") -> None:
    h = logging.StreamHandler()
    h.setFormatter(JsonFormatter())
    root = logging.getLogger()
    root.handlers = [h]
    root.setLevel(level)


def hash_user(user_id: str | None) -> str | None:
    return None if not user_id else hashlib.sha256(user_id.encode()).hexdigest()[:12]


class RequestLogMiddleware(BaseHTTPMiddleware):
    def __init__(self, app, model_version: str):
        super().__init__(app)
        self.model_version = model_version
        self.log = logging.getLogger("api.request")

    async def dispatch(self, request, call_next):
        rid = request.headers.get("x-request-id") or uuid.uuid4().hex
        request.state.request_id = rid
        t0 = time.perf_counter()
        status = 500
        try:
            response = await call_next(request)
            status = response.status_code
            response.headers["x-request-id"] = rid
            return response
        except Exception:
            # Answer here, inside the CORS middleware, so browsers see the error instead of "Failed to fetch".
            self.log.exception("unhandled error")
            return JSONResponse({"error": {"code": "internal_error", "message": "Something went wrong.", "request_id": rid}},
                                status_code=500, headers={"x-request-id": rid})
        finally:
            ms = (time.perf_counter() - t0) * 1000
            route = request.scope.get("route")
            path = getattr(route, "path", request.url.path)
            REQUEST_LATENCY.labels(path, str(status)).observe(ms / 1000)
            self.log.info("request", extra={"fields": {
                "request_id": rid, "method": request.method, "path": path, "status": status, "ms": round(ms, 1),
                "user": hash_user(getattr(request.state, "user_id", None)), "model_version": self.model_version}})
