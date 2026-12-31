"""ASGI middleware."""

import logging

from starlette.exceptions import HTTPException
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from app.api.error_handlers import error_response

logger = logging.getLogger(__name__)


class RequestSizeLimitMiddleware:
    """Stops reading a request body once it passes the limit, whatever its headers claim."""

    def __init__(self, app: ASGIApp, max_bytes: int) -> None:
        self.app = app
        self.max_bytes = max_bytes

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        received = 0

        async def limited_receive() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                received += len(message.get("body", b""))
                if received > self.max_bytes:
                    raise HTTPException(413, "The request is too large.")
            return message

        await self.app(scope, limited_receive, send)


class UnexpectedErrorMiddleware:
    """Logs unexpected errors and answers with a generic 500.

    A normal exception handler for `Exception` runs outside the CORS middleware, so
    browsers would hide its response from the frontend. This runs inside it.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return

        started = False

        async def tracked_send(message: Message) -> None:
            nonlocal started
            started = True
            await send(message)

        try:
            await self.app(scope, receive, tracked_send)
        except Exception:
            logger.exception("Unexpected error")
            if started:
                raise
            response = error_response(500, "internal_error", "Something went wrong on the server.")
            await response(scope, receive, send)
