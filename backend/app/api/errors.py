"""Every error leaves the API in the SRS 7.7 format."""

import json
import logging
import uuid
from typing import Any

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.doe_engine.errors import DOEError

logger = logging.getLogger(__name__)

_STATUS = {
    "DOE_AUTH_REQUIRED": 401,
    "DOE_PERMISSION_DENIED": 403,
    "DOE_NOT_FOUND": 404,
    "DOE_CONFLICT": 409,
    "DOE_RATE_LIMITED": 429,
    "DOE_NOT_CONFIGURED": 503,
}


def _response(
    status: int, code: str, message: str, details: dict[str, Any], headers=None
) -> JSONResponse:
    # Rejected input can contain NaN or Infinity, which JSON cannot carry as numbers.
    details = json.loads(json.dumps(details, default=str), parse_constant=str)
    request_id = f"REQ-{uuid.uuid4().hex}"
    body = {"code": code, "message": message, "details": details, "request_id": request_id}
    if status >= 500:
        logger.error("%s failed", request_id)
    return JSONResponse({"error": body}, status_code=status, headers=headers)


def install_error_handlers(app: FastAPI) -> None:
    @app.exception_handler(DOEError)
    def doe_error(_: Request, exc: DOEError):
        headers = {}
        if exc.code == "DOE_AUTH_REQUIRED":
            headers["WWW-Authenticate"] = "Bearer"
        if exc.code == "DOE_RATE_LIMITED":
            headers["Retry-After"] = str(exc.details["retry_after_seconds"])
        return _response(
            _STATUS.get(exc.code, 422), exc.code, exc.message, exc.details, headers or None
        )

    @app.exception_handler(RequestValidationError)
    def invalid_request(_: Request, exc: RequestValidationError):
        errors = [
            {"field": ".".join(str(part) for part in item["loc"]), "reason": item["msg"]}
            for item in exc.errors()
        ]
        return _response(422, "DOE_INVALID_INPUT", "輸入資料格式錯誤。", {"errors": errors})

    @app.exception_handler(HTTPException)
    def http_error(_: Request, exc: HTTPException):
        code = "DOE_NOT_FOUND" if exc.status_code == 404 else "DOE_INVALID_INPUT"
        return _response(exc.status_code, code, str(exc.detail), {}, exc.headers)

    @app.exception_handler(Exception)
    def unexpected(_: Request, exc: Exception):
        return _response(500, "DOE_INTERNAL_ERROR", "系統發生未預期的錯誤。", {})
