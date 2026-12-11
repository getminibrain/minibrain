import logging
from typing import Any

from fastapi import HTTPException, Request
from fastapi.exception_handlers import request_validation_exception_handler
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse, Response

from minibrain.telemetry.call import current_call

RELAY_ONLY = "only the coordinator relays calls through a gateway"

log = logging.getLogger("minibrain.gateway")
CHAT_PATHS = frozenset({"/v1/chat/completions", "/v1/completions", "/api/playground/chat/completions"})


class Unavailable(HTTPException):
    def __init__(self, detail: str, public: str, headers: dict[str, str] | None = None) -> None:
        super().__init__(status_code=503, detail=detail, headers=headers)
        self.public = public


async def unavailable_answer(_request: Request, error: Exception) -> Response:
    if not isinstance(error, Unavailable):
        raise error
    call = current_call()
    request_id = call.request_id if call is not None else ""
    log.warning("answered 503 to request %s: %s", request_id, error.detail)
    detail = f"{error.public} (request {request_id})" if request_id else error.public
    return JSONResponse(status_code=503, content={"detail": detail}, headers=error.headers)


class OpenAIError(Exception):
    def __init__(
        self,
        status_code: int,
        message: str,
        param: str | None = None,
        code: str | None = None,
        kind: str = "",
        headers: dict[str, str] | None = None,
    ) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message
        self.param = param
        self.code = code
        self.kind = kind or "invalid_request_error"
        self.headers = headers

    def body(self) -> dict[str, Any]:
        return {"error": {"message": self.message, "type": self.kind, "param": self.param, "code": self.code}}


def invalid(param: str, message: str, code: str = "invalid_value") -> OpenAIError:
    return OpenAIError(400, message, param, code)


async def openai_error(_request: Request, error: Exception) -> JSONResponse:
    found = error if isinstance(error, OpenAIError) else OpenAIError(500, str(error), kind="server_error")
    return JSONResponse(status_code=found.status_code, content=found.body(), headers=found.headers)


def openai_validation(error: RequestValidationError) -> OpenAIError:
    first = error.errors()[0] if error.errors() else {"loc": (), "msg": "The body is not valid."}
    parts = [str(part) for part in first.get("loc", ()) if part != "body"]
    param = ".".join(parts) or None
    message = f"{param}: {first.get('msg')}" if param else str(first.get("msg"))
    return OpenAIError(400, message, param, "invalid_value")


async def invalid_body(request: Request, error: Exception) -> Response:
    if not isinstance(error, RequestValidationError):
        return await openai_error(request, error)
    if request.url.path not in CHAT_PATHS:
        return await request_validation_exception_handler(request, error)
    return await openai_error(request, openai_validation(error))
