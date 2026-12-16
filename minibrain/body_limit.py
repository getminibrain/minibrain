from collections.abc import Callable, Sequence
from pathlib import Path

from anyio import to_thread
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import JSONResponse
from starlette.datastructures import Headers
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from minibrain.gateway.errors import CHAT_PATHS, OpenAIError
from minibrain.storage import GIB, RESERVE_BYTES, free_bytes, size_text

MIB = 1024 * 1024
DEFAULT_LIMIT = 16 * MIB
PREFIX_LIMITS = (
    ("/v1/", 8 * MIB),
    ("/api/playground/", 32 * MIB),
    ("/internal/gateway/logs", 32 * MIB),
    ("/internal/", 16 * MIB),
)
UPLOAD_PATHS = frozenset({"/api/sources"})
DEFAULT_UPLOAD_LIMIT = 10 * GIB
ROOM_EVERY = 64 * MIB
STREAMED_PREFIXES = ("/internal/worker/artifacts/",)
BODY_METHODS = frozenset({"PUT", "POST", "PATCH"})
OPENAI_PREFIX = "/v1/"

UploadLimit = Callable[[Scope], int]
UploadFolders = Callable[[Scope], Sequence[Path]]


def amount(limit: int) -> str:
    if limit < MIB:
        return f"{limit} bytes"
    return f"{limit // GIB} GiB" if limit >= GIB and limit % GIB == 0 else f"{limit // MIB} MiB"


class BodyTooLarge(HTTPException):
    def __init__(self, path: str, limit: int) -> None:
        super().__init__(status_code=413, detail=f"The request body is larger than {amount(limit)}")
        self.path = path


class NoRoom(BodyTooLarge):
    def __init__(self, path: str, folder: Path) -> None:
        super().__init__(path, DEFAULT_LIMIT)
        self.status_code = 507
        self.detail = (
            f"The upload would leave less than {size_text(RESERVE_BYTES)} free on the disk that holds {folder}; "
            "free up space and try again"
        )


class LengthRequired(BodyTooLarge):
    def __init__(self, path: str) -> None:
        super().__init__(path, DEFAULT_LIMIT)
        self.status_code = 411
        self.detail = "An artifact upload states its size in Content-Length"


def streamed(scope: Scope) -> bool:
    return scope["path"].startswith(STREAMED_PREFIXES) and scope.get("method") in BODY_METHODS


def limit_for(path: str) -> int | None:
    if path.startswith(STREAMED_PREFIXES):
        return None
    if path in UPLOAD_PATHS:
        return DEFAULT_UPLOAD_LIMIT
    return next((limit for prefix, limit in PREFIX_LIMITS if path.startswith(prefix)), DEFAULT_LIMIT)


def declared_length(scope: Scope) -> int | None:
    value = Headers(scope=scope).get("content-length", "").strip()
    return int(value) if value.isascii() and value.isdigit() else None


def short_folder(folders: Sequence[Path], needed: int) -> Path | None:
    for folder in folders:
        free = free_bytes(folder)
        if free is not None and free - needed < RESERVE_BYTES:
            return folder
    return None


def too_large_response(error: BodyTooLarge) -> JSONResponse:
    if error.path.startswith(OPENAI_PREFIX) or error.path in CHAT_PATHS:
        code = "body_too_large" if error.status_code == 413 else "insufficient_storage"
        found = OpenAIError(error.status_code, str(error.detail), code=code)
        return JSONResponse(status_code=error.status_code, content=found.body())
    return JSONResponse(status_code=error.status_code, content={"detail": error.detail})


async def too_large(_request: Request, error: Exception) -> JSONResponse:
    if not isinstance(error, BodyTooLarge):
        raise error
    return too_large_response(error)


class BodyLimit:
    def __init__(
        self,
        app: ASGIApp,
        uploads: UploadLimit | None = None,
        folders: UploadFolders | None = None,
        stored: UploadFolders | None = None,
    ) -> None:
        self.app = app
        self.uploads = uploads
        self.folders = folders
        self.stored = stored

    async def limit_of(self, scope: Scope) -> int | None:
        path = scope["path"]
        if streamed(scope):
            return declared_length(scope)
        if path in UPLOAD_PATHS and self.uploads is not None:
            return await to_thread.run_sync(self.uploads, scope)
        return limit_for(path)

    def folders_of(self, scope: Scope) -> Sequence[Path]:
        if streamed(scope):
            return self.stored(scope) if self.stored is not None else ()
        return self.folders(scope) if scope["path"] in UPLOAD_PATHS and self.folders is not None else ()

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and streamed(scope) and declared_length(scope) is None:
            await too_large_response(LengthRequired(scope["path"]))(scope, receive, send)
            return
        limit = await self.limit_of(scope) if scope["type"] == "http" else None
        if limit is None:
            await self.app(scope, receive, send)
            return
        path = scope["path"]
        folders = self.folders_of(scope)
        declared = declared_length(scope)
        if declared is not None and declared > limit:
            await too_large_response(BodyTooLarge(path, limit))(scope, receive, send)
            return
        short = await to_thread.run_sync(short_folder, folders, declared or 0) if folders else None
        if short is not None:
            await too_large_response(NoRoom(path, short))(scope, receive, send)
            return
        received = 0

        async def counted() -> Message:
            nonlocal received
            message = await receive()
            if message["type"] == "http.request":
                before = received
                received += len(message.get("body", b""))
                if received > limit:
                    raise BodyTooLarge(path, limit)
                if folders and received // ROOM_EVERY != before // ROOM_EVERY:
                    short = await to_thread.run_sync(short_folder, folders, 0)
                    if short is not None:
                        raise NoRoom(path, short)
            return message

        await self.app(scope, counted, send)


def limit_bodies(
    app: FastAPI,
    uploads: UploadLimit | None = None,
    folders: UploadFolders | None = None,
    stored: UploadFolders | None = None,
) -> None:
    app.add_exception_handler(BodyTooLarge, too_large)
    app.add_middleware(BodyLimit, uploads=uploads, folders=folders, stored=stored)
