import httpx
import pytest

from minibrain import pinned_http
from minibrain.pinned_http import OFF_LIMITS, PinnedTransport, off_limits
from minibrain.providers.chat import Endpoint, ProviderClient
from minibrain.serve.tls import unroutable_host
from minibrain.upstream.forward import LocalForwarder
from tests.conftest import Harness

HIDDEN_METADATA = (
    "169.254.169.254",
    "fd00:ec2::254",
    "::ffff:169.254.169.254",
    "2002:a9fe:a9fe::",
    "2001:0:4136:e378:8000:63bf:5601:5601",
)


@pytest.mark.parametrize("address", HIDDEN_METADATA)
def test_a_metadata_service_is_off_limits_however_its_address_is_written(address: str) -> None:
    assert off_limits(address) and off_limits(address, loopback=True) and unroutable_host(address)


def test_loopback_written_inside_ipv6_is_still_loopback() -> None:
    for address in ("2002:7f00:1::", "::ffff:127.0.0.1"):
        assert off_limits(address) and not off_limits(address, loopback=True) and not unroutable_host(address)
    assert not off_limits("2606:4700::1111") and not off_limits("10.0.0.7")


def endpoint() -> Endpoint:
    return Endpoint(provider="openai", base_url="http://metadata.test/v1", model="m", key="sk-x")


def test_reference_calls_connect_only_to_the_address_they_checked(
    harness: Harness, monkeypatch: pytest.MonkeyPatch
) -> None:
    monkeypatch.setenv("HTTPS_PROXY", "http://proxy.test:3128")
    monkeypatch.setenv("HTTP_PROXY", "http://proxy.test:3128")
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["169.254.169.254"])
    for http in (ProviderClient(endpoint()).http, LocalForwarder(harness.sessions, harness.settings).http):
        assert isinstance(http._transport, PinnedTransport) and not http._mounts
        with pytest.raises(httpx.ConnectError, match=OFF_LIMITS):
            http.get("http://metadata.test/latest/meta-data/")
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["127.0.0.1"])
    with pytest.raises(httpx.ConnectError) as caught:
        ProviderClient(endpoint()).http.get("http://local.test:9/v1/models", timeout=2)
    assert OFF_LIMITS not in str(caught.value)
