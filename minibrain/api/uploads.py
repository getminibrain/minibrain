import tempfile
from collections.abc import AsyncIterator
from functools import partial
from pathlib import Path

import anyio
from fastapi import Request
from starlette.types import Scope

from minibrain.artifacts import INCOMING, ArtifactStore, Stored, StreamReader
from minibrain.data.limits import load_limits
from minibrain.storage import GIB


def body_reader(request: Request) -> StreamReader:
    chunks: AsyncIterator[bytes] = request.stream().__aiter__()

    async def following() -> bytes | None:
        return await anext(chunks, None)

    return StreamReader(iter(partial(anyio.from_thread.run, following), None))


async def store_body(store: ArtifactStore, request: Request, expected: str, replace: bool = False) -> Stored:
    return await anyio.to_thread.run_sync(store.put_stream, body_reader(request), expected, replace)


def upload_limit(scope: Scope) -> int:
    with scope["app"].state.sessions() as session:
        return load_limits(session).upload_gib * GIB


def upload_folders(scope: Scope) -> list[Path]:
    store: ArtifactStore = scope["app"].state.store
    return [store.root, Path(tempfile.gettempdir())]


def artifact_folders(scope: Scope) -> list[Path]:
    store: ArtifactStore = scope["app"].state.store
    return [store.root, store.root / INCOMING]
