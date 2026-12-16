import io
import logging
import secrets
import zipfile
from pathlib import Path

import pytest
import yaml
from sqlalchemy import select

from minibrain.api.install import DIAGNOSTICS_ACTION
from minibrain.encryption.hsm import PIN_ENV
from minibrain.encryption.vault_transit import APPROLE_ENV, SIGN_IN_ENV
from minibrain.registry.models import AuditEvent
from tests.conftest import ADMIN_EMAIL, Harness

HSM_PIN = f"hsm-pin-{secrets.token_hex(8)}"
VAULT_SIGN_IN = f"hvs.{secrets.token_hex(12)}"
APPROLE_SECRET = f"approle-{secrets.token_hex(12)}"
CLIENT_SECRET = f"oidc-{secrets.token_hex(12)}"
SCRAPE_TOKEN = f"scrape-{secrets.token_hex(12)}"


def kept_in(folder: Path, name: str, value: str) -> Path:
    path = folder / name
    path.write_text(value + "\n")
    path.chmod(0o600)
    return path


def archive_texts(harness: Harness) -> dict[str, str]:
    reply = harness.client.get("/api/system/diagnostics")
    assert reply.status_code == 200, reply.text
    with zipfile.ZipFile(io.BytesIO(reply.content)) as archive:
        return {name: archive.read(name).decode() for name in archive.namelist()}


def test_diagnostics_scrub_credentials_read_from_files_and_the_hsm_pin(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    folder = tmp_path / "run"
    folder.mkdir()
    config = {
        "auth": {
            "oidc": {
                "issuer": "https://login.corp.example",
                "client_id": "minibrain",
                "client_secret_file": str(kept_in(folder, "oidc", CLIENT_SECRET)),
            }
        },
        "metrics": {"token_file": str(kept_in(folder, "scrape", SCRAPE_TOKEN))},
    }
    path = tmp_path / "minibrain.yaml"
    path.write_text(yaml.safe_dump(config))
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(path))
    monkeypatch.setenv(PIN_ENV, HSM_PIN)
    monkeypatch.setenv(f"{SIGN_IN_ENV}_FILE", str(kept_in(folder, "vault", VAULT_SIGN_IN)))
    monkeypatch.setenv(f"{APPROLE_ENV}_FILE", str(kept_in(folder, "approle", APPROLE_SECRET)))
    values = {
        "hsm pin": HSM_PIN,
        "vault token": VAULT_SIGN_IN,
        "approle secret": APPROLE_SECRET,
        "oidc client secret": CLIENT_SECRET,
        "scrape token": SCRAPE_TOKEN,
    }
    logger = logging.getLogger("minibrain.encryption")
    for name, value in values.items():
        logger.error("a provider answered %s for %s", value, name)
    texts = archive_texts(harness)
    assert any("a provider answered" in text for text in texts.values())
    shown = {name: [label for label, value in values.items() if value in text] for name, text in texts.items()}
    assert {name: found for name, found in shown.items() if found} == {}


def test_every_diagnostics_download_is_audited_with_who_took_it(harness: Harness) -> None:
    archive_texts(harness)
    archive_texts(harness)
    with harness.sessions() as session:
        events = list(session.scalars(select(AuditEvent).where(AuditEvent.action == DIAGNOSTICS_ACTION)))
    assert len(events) == 2
    assert {event.actor for event in events} == {ADMIN_EMAIL}
    assert all(str(event.detail["name"]).endswith(".zip") and event.detail["size_bytes"] > 0 for event in events)
