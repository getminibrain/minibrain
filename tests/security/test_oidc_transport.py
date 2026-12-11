from pathlib import Path
from typing import Any

import pytest

from minibrain.auth.config import AuthConfigError, load_auth
from minibrain.provision import ConfigError, problems
from tests.fake_oidc import CLIENT_ID, ISSUER
from tests.test_oidc import Sso, error_of, sso
from tests.test_proxy import write_config

__all__ = ["sso"]

PLAIN = "http://idp.example.test/realms/corp"
ON_THIS_MACHINE = ("http://127.0.0.1:18102/realms/corp", "http://localhost:8080/realms/corp", "http://[::1]:8080/")


def test_a_provider_on_plain_http_elsewhere_stops_the_start(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    write_config(tmp_path, monkeypatch, {"oidc": {"issuer": PLAIN, "client_id": CLIENT_ID}})
    with pytest.raises(AuthConfigError, match="plain http"):
        load_auth()
    with pytest.raises(ConfigError, match=r"auth\.oidc\.issuer"):
        problems()
    for issuer in ON_THIS_MACHINE:
        write_config(tmp_path, monkeypatch, {"oidc": {"issuer": issuer, "client_id": CLIENT_ID}})
        found = load_auth().oidc
        assert found is not None and found.issuer == issuer


@pytest.mark.parametrize("name", ["authorization_endpoint", "token_endpoint", "jwks_uri"])
def test_a_provider_that_names_a_plain_http_endpoint_is_never_called_there(
    sso: Sso, monkeypatch: pytest.MonkeyPatch, name: str
) -> None:
    published = sso.provider.document()
    plain = published[name].replace("https://", "http://")

    def document() -> dict[str, Any]:
        return published | {name: plain}

    monkeypatch.setattr(sso.provider, "document", document)
    location = sso.browser().get("/api/auth/oidc/start").headers["location"]
    assert error_of(location) == "misconfigured"
    assert not [url for url in sso.provider.calls if url.startswith("http://")]
    assert ISSUER.startswith("https://")
