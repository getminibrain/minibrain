from urllib.parse import urlparse

import pytest

from minibrain import object_store, pinned_http
from minibrain.pinned_http import OFF_LIMITS
from tests.conftest import Harness
from tests.fake_s3 import ACCESS_KEY, SECRET_KEY, FakeS3


def named_config(moto: FakeS3, bucket: str) -> object_store.StorageConfig:
    port = urlparse(moto.endpoint).port
    return object_store.StorageConfig(
        kind="s3", endpoint=f"http://storagehost:{port}", bucket=bucket, access_key=ACCESS_KEY
    )


def test_a_bucket_name_is_dialled_only_at_the_address_that_was_checked(
    moto: FakeS3, monkeypatch: pytest.MonkeyPatch
) -> None:
    moto.bucket("pinned-bucket")
    config = named_config(moto, "pinned-bucket")
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["169.254.169.254"])
    with pytest.raises(object_store.StorageError, match=OFF_LIMITS):
        object_store.check(config, SECRET_KEY)
    monkeypatch.setattr(pinned_http, "addresses_of", lambda host: ["127.0.0.1"])
    object_store.check(config, SECRET_KEY)


@pytest.mark.parametrize(
    "endpoint", ["http://169.254.169.254", "http://[fd00:ec2::254]", "http://[::ffff:169.254.169.254]:9000"]
)
def test_a_storage_test_refuses_a_metadata_address_before_any_request(harness: Harness, endpoint: str) -> None:
    body = {"kind": "s3", "endpoint": endpoint, "bucket": "b", "region": "", "access_key": "AK", "secret": "s"}
    response = harness.client.post("/api/settings/storage/test", json=body)
    assert response.status_code == 200 and not response.json()["ok"]
    assert OFF_LIMITS in response.json()["message"]
