from pathlib import Path

import pytest

from tests.conftest import Harness
from tests.test_safety import FILES


@pytest.mark.parametrize("variant", ["", "no-such-variant", "x" * 200])
def test_an_import_naming_an_unknown_catalogue_variant_is_refused_or_ignored(
    harness: Harness, tmp_path: Path, variant: str
) -> None:
    folder = tmp_path / "weights"
    folder.mkdir()
    for name, data in FILES.items():
        (folder / name).write_bytes(data)
    body = {"name": "Imported", "source_type": "folder", "location": str(folder), "variant_id": variant}
    answer = harness.client.post("/api/models/import", json=body)
    assert answer.status_code == (202 if variant == "" else 404), answer.text
