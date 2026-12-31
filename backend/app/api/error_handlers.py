"""Turns every failure into the same JSON shape: {"error": {"code", "message"}}."""

from fastapi import FastAPI, Request
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from starlette.exceptions import HTTPException

from app.core.errors import AppError
from app.schemas.errors import ErrorBody, ErrorResponse


def error_response(status_code: int, code: str, message: str) -> JSONResponse:
    body = ErrorResponse(error=ErrorBody(code=code, message=message))
    return JSONResponse(body.model_dump(), status_code=status_code)


async def handle_app_error(_: Request, error: AppError) -> JSONResponse:
    return error_response(error.status_code, error.code, error.message)


async def handle_validation_error(_: Request, error: RequestValidationError) -> JSONResponse:
    # Name the field and the problem, but do not send the rejected input back.
    first = error.errors()[0]
    field = ".".join(str(part) for part in first["loc"][1:])
    if field == "message" and first["type"] == "string_too_short":
        return error_response(422, "empty_message", "The message is empty.")
    text = f"{field}: {first['msg']}" if field else first["msg"]
    return error_response(422, "invalid_request", text)


async def handle_http_exception(_: Request, error: HTTPException) -> JSONResponse:
    codes = {404: "not_found", 405: "method_not_allowed", 413: "request_too_large"}
    response = error_response(
        error.status_code, codes.get(error.status_code, "http_error"), str(error.detail)
    )
    response.headers.update(error.headers or {})
    return response


def register_error_handlers(app: FastAPI) -> None:
    app.add_exception_handler(AppError, handle_app_error)
    app.add_exception_handler(RequestValidationError, handle_validation_error)
    app.add_exception_handler(HTTPException, handle_http_exception)
