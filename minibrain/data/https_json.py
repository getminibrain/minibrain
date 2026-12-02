import hashlib
import ipaddress
import json
import re
import socket
import time
from dataclasses import dataclass, field
from datetime import UTC, datetime
from email.utils import parsedate_to_datetime
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import httpx

from minibrain.data.remote import RemoteState, plain_message
from minibrain.data.sources import QUERY_TIMEOUT_SECONDS, READERS, SourceError, stage_files

HTTPS_SOURCE = "https"
JSON_FORMAT = ".json"
MAX_RESPONSE_BYTES = 64 * 1024 * 1024
URL_LENGTH = 4096
HEADER_TOKEN = re.compile(r"^[!#$%&'*+\-.^_`|~0-9A-Za-z]{1,128}$")
PATH_PART = re.compile(r"^[^.\s]{1,200}$")
RESERVED_HEADERS = frozenset(
    {"host", "content-length", "transfer-encoding", "connection", "upgrade", "te", "trailer", "keep-alive"}
)
VALUE_FIELD = "value"
KEYS_SHOWN = 8


@dataclass(frozen=True)
class HttpsRequest:
    url: str
    json_path: str | None = None
    header_name: str | None = None
    header_value: str | None = field(default=None, repr=False)

    @property
    def headers(self) -> dict[str, str]:
        found = {"Accept": "application/json"}
        if self.header_name and self.header_value:
            found[self.header_name] = self.header_value
        return found


@dataclass(frozen=True)
class HttpsRows:
    lines: bytes = field(repr=False)
    label: str

    def build(self, target: Path) -> None:
        rows = target.parent / "rows.jsonl"
        rows.write_bytes(self.lines)
        stage_files([str(rows)], READERS[".jsonl"], self.label, target)


def origin_of(url: str) -> str:
    parsed = urlparse(url)
    host = parsed.hostname or ""
    shown = f"[{host}]" if ":" in host else host
    return f"{parsed.scheme}://{shown}{f':{parsed.port}' if parsed.port else ''}"


def host_of(url: str) -> str:
    return urlparse(url).hostname or url


def check_url(url: str) -> str:
    cleaned = url.strip()
    if len(cleaned) > URL_LENGTH:
        raise SourceError(f"keep the URL under {URL_LENGTH:,} characters")
    try:
        parsed = urlparse(cleaned)
        if parsed.port == 0:
            raise SourceError("the port must be between 1 and 65535")
    except ValueError as error:
        raise SourceError(f"{cleaned} is not a URL: {error}") from error
    if parsed.scheme != "https":
        raise SourceError("the URL must start with https://; minibrain reads JSON over HTTPS only")
    if not parsed.hostname:
        raise SourceError("the URL needs a host name, such as https://api.example.com/tickets")
    if parsed.username is not None or parsed.password is not None:
        raise SourceError("put credentials in the header, not in the URL, so they are stored encrypted")
    return cleaned.split("#", 1)[0]


def check_header_name(name: str | None) -> str | None:
    cleaned = (name or "").strip()
    if not cleaned:
        return None
    if not HEADER_TOKEN.match(cleaned):
        raise SourceError("the header name is one word of letters, digits and dashes, such as Authorization")
    if cleaned.lower() in RESERVED_HEADERS:
        raise SourceError(f"{cleaned} is set by minibrain itself; use a header such as Authorization or X-API-Key")
    return cleaned


def check_json_path(path: str | None) -> str | None:
    cleaned = (path or "").strip().removeprefix("$.").strip(".")
    if not cleaned:
        return None
    if not all(PATH_PART.match(part) for part in cleaned.split(".")):
        raise SourceError("give the JSON path as keys joined by dots, such as data.items")
    return cleaned


def addresses_of(host: str) -> list[str]:
    try:
        return sorted({str(info[4][0]) for info in socket.getaddrinfo(host, None)})
    except (OSError, UnicodeError):
        return []


def off_limits(address: str) -> bool:
    try:
        found = ipaddress.ip_address(address.split("%", 1)[0])
    except ValueError:
        return False
    if isinstance(found, ipaddress.IPv6Address) and found.ipv4_mapped is not None:
        found = found.ipv4_mapped
    return found.is_loopback or found.is_link_local or found.is_unspecified or found.is_multicast or found.is_reserved


def check_reachable(url: str) -> None:
    host = host_of(url)
    for address in addresses_of(host):
        if off_limits(address):
            raise SourceError(
                f"{host} resolves to {address}, an address on this machine or a cloud metadata service; "
                "minibrain never reads sources there. Private network addresses are fine"
            )


def http_client() -> httpx.Client:
    return httpx.Client(timeout=QUERY_TIMEOUT_SECONDS, follow_redirects=False)


@dataclass(frozen=True)
class Response:
    body: bytes = field(repr=False)
    modified_at: datetime | None


def last_modified(value: str | None) -> datetime | None:
    if not value:
        return None
    try:
        return parsedate_to_datetime(value).astimezone(UTC)
    except (TypeError, ValueError):
        return None


def refused(response: httpx.Response, url: str) -> SourceError:
    where = origin_of(url)
    if response.is_redirect:
        target = response.headers.get("location", "another address")
        return SourceError(f"{where} answered with a redirect to {target}; give that URL instead")
    hint = "; check the header name and value" if response.status_code in (401, 403) else ""
    return SourceError(f"{where} answered {response.status_code} {response.reason_phrase}{hint}")


def read_body(response: httpx.Response, deadline: float) -> bytes:
    received = bytearray()
    for block in response.iter_bytes():
        received += block
        if len(received) > MAX_RESPONSE_BYTES:
            raise SourceError(
                f"the response is larger than {MAX_RESPONSE_BYTES // (1024 * 1024)} MB, the most an HTTPS JSON "
                "source reads; filter it on the server"
            )
        if time.monotonic() > deadline:
            raise SourceError(f"{host_of(str(response.url))} did not finish answering within {QUERY_TIMEOUT_SECONDS} s")
    return bytes(received)


def fetch(request: HttpsRequest) -> Response:
    check_reachable(request.url)
    deadline = time.monotonic() + QUERY_TIMEOUT_SECONDS
    try:
        with http_client() as client, client.stream("GET", request.url, headers=request.headers) as response:
            if response.is_redirect or response.status_code >= 400:
                raise refused(response, request.url)
            body = read_body(response, deadline)
            return Response(body, last_modified(response.headers.get("last-modified")))
    except httpx.TimeoutException as error:
        raise SourceError(f"{host_of(request.url)} did not answer within {QUERY_TIMEOUT_SECONDS} s") from error
    except httpx.HTTPError as error:
        raise SourceError(f"could not reach {origin_of(request.url)}: {plain_message(error)}") from error


def keys_of(value: Any) -> str:
    keys = list(value)[:KEYS_SHOWN] if isinstance(value, dict) else []
    more = ", …" if isinstance(value, dict) and len(value) > KEYS_SHOWN else ""
    return f"{', '.join(keys)}{more}" if keys else "none"


def step(value: Any, key: str) -> Any:
    if isinstance(value, dict) and key in value:
        return value[key]
    if isinstance(value, list) and key.isdigit() and int(key) < len(value):
        return value[int(key)]
    raise KeyError(key)


def at_path(data: Any, path: str | None) -> Any:
    found, walked = data, []
    for key in (path or "").split(".") if path else []:
        try:
            found = step(found, key)
        except KeyError as error:
            where = ".".join(walked) or "the top level"
            raise SourceError(f"the response has no {key} at {where}; the keys there are {keys_of(found)}") from error
        walked.append(key)
    return found


def rows_of(body: bytes, path: str | None) -> list[Any]:
    try:
        data = json.loads(body.decode("utf-8-sig"))
    except (UnicodeDecodeError, json.JSONDecodeError) as error:
        raise SourceError(f"the response is not JSON: {plain_message(error)}") from error
    found = at_path(data, path)
    if isinstance(found, dict) and path is None:
        raise SourceError(
            f"the response is an object, not a list of rows; give the JSON path to the list. Its keys: {keys_of(found)}"
        )
    if not isinstance(found, list):
        raise SourceError(f"{path or 'the response'} is not a list of rows")
    if not found:
        raise SourceError(f"{path or 'the response'} is an empty list, so there are no rows to read")
    return found


def jsonl(rows: list[Any]) -> bytes:
    lines = (json.dumps(row if isinstance(row, dict) else {VALUE_FIELD: row}, ensure_ascii=False) for row in rows)
    return ("\n".join(lines) + "\n").encode()


def https_state(request: HttpsRequest, row_limit: int, label: str) -> RemoteState:
    response = fetch(request)
    rows = rows_of(response.body, request.json_path)
    if len(rows) > row_limit:
        raise SourceError(
            f"the response holds {len(rows):,} rows, more than the row limit of {row_limit:,} (Settings, Data); "
            "filter it on the server, as an HTTPS JSON source reads one response and no further pages"
        )
    found = hashlib.sha256()
    found.update(f"{request.json_path or ''}\n".encode())
    found.update(response.body)
    return RemoteState(
        fingerprint=found.hexdigest(),
        detail=f"{len(rows):,} rows; changes are tracked by a SHA-256 of the response",
        size=len(response.body),
        modified_at=response.modified_at,
        format=JSON_FORMAT,
        reader=HttpsRows(jsonl(rows), label),
    )
