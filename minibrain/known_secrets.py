import contextlib
import os
import re
from collections.abc import Iterator

from sqlalchemy import make_url, select
from sqlalchemy.orm import Session

from minibrain import shared_secrets
from minibrain.auth.config import AuthConfigError, load_auth
from minibrain.connections.spec import ConnectionProblem
from minibrain.connections.store import secret_of
from minibrain.connections.vault import VaultError, unseal
from minibrain.encryption.hsm import PIN_ENV
from minibrain.encryption.keys import key_file
from minibrain.encryption.providers import KeyUnavailableError
from minibrain.encryption.vault_transit import APPROLE_ENV, SIGN_IN_ENV, secret_from_env
from minibrain.policy import load as load_policy
from minibrain.providers.chat import secrets_of
from minibrain.redaction import REDACTED, scrub, secret_name
from minibrain.references.store import ReferenceProblem, key_of
from minibrain.registry.models import Connection, ReferenceModel, Source
from minibrain.registry.service import KEY_PREFIX
from minibrain.settings import Settings
from minibrain.telemetry.prometheus import MetricsConfigError, load_metrics_access
from minibrain.telemetry.target import header_text

KEY_SHAPED = re.compile(re.escape(KEY_PREFIX) + r"[A-Za-z0-9_-]{20,}")
HEADERS_POLICY = "otel_headers"


def folder_secrets(settings: Settings) -> list[str]:
    folder = settings.secrets_dir()
    if not folder.is_dir():
        return []
    return [path.read_text().strip() for path in folder.iterdir() if path.is_file()]


def connection_secrets(session: Session, settings: Settings) -> Iterator[str]:
    for connection in session.scalars(select(Connection)):
        with contextlib.suppress(ConnectionProblem):
            yield secret_of(settings, connection)


def source_headers(session: Session, settings: Settings) -> Iterator[str]:
    for source in session.scalars(select(Source).where(Source.secret.is_not(None))):
        with contextlib.suppress(VaultError):
            yield unseal(settings, source.secret or "", f"minibrain.source.{source.id}")


def reference_keys(session: Session, settings: Settings) -> Iterator[str]:
    for reference in session.scalars(select(ReferenceModel)):
        with contextlib.suppress(ReferenceProblem):
            yield from secrets_of(key_of(settings, reference))


def header_secrets(session: Session, settings: Settings) -> list[str]:
    try:
        text = header_text(
            load_policy(session).values.get(HEADERS_POLICY), lambda token, at: unseal(settings, token, at)
        )
    except VaultError:
        return []
    values = [pair.partition("=")[2].strip() for pair in text.split(",")]
    return [text, *values, *(word for value in values for word in value.split())]


def master_keys(settings: Settings) -> list[str]:
    path = key_file(settings).path
    if not path.is_file():
        return []
    return [line.strip() for line in path.read_text().splitlines() if line.strip()]


def provider_credentials() -> Iterator[str]:
    for name in (PIN_ENV, SIGN_IN_ENV, APPROLE_ENV):
        with contextlib.suppress(KeyUnavailableError, OSError):
            yield secret_from_env(name)


def configured_credentials() -> Iterator[str]:
    with contextlib.suppress(AuthConfigError):
        oidc = load_auth().oidc
        if oidc is not None and oidc.client_secret:
            yield oidc.client_secret
    with contextlib.suppress(MetricsConfigError):
        yield load_metrics_access().token or ""


def known_secrets(session: Session, settings: Settings) -> list[str]:
    found = [value for name, value in os.environ.items() if secret_name(name)]
    found += shared_secrets.known_values(session, settings)
    found += folder_secrets(settings)
    found += connection_secrets(session, settings)
    found += source_headers(session, settings)
    found += reference_keys(session, settings)
    found += header_secrets(session, settings)
    found += master_keys(settings)
    found += provider_credentials()
    found += configured_credentials()
    password = make_url(settings.database_url).password
    if password:
        found.append(str(password))
    return found


def scrubbed(text: str, secrets: list[str]) -> str:
    return KEY_SHAPED.sub(REDACTED, scrub(text, secrets))
