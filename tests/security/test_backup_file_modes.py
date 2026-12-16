import os
import stat
import tarfile
from pathlib import Path

from minibrain.backup.create import create_backup, opened_output
from tests.conftest import Harness


def test_a_backup_holding_the_master_key_is_readable_by_its_owner_only(harness: Harness, tmp_path: Path) -> None:
    shared = tmp_path / "shared"
    shared.mkdir(mode=0o777)
    shared.chmod(0o777)
    previous = os.umask(0)
    try:
        output = shared / "minibrain-backup.tar"
        with opened_output(output) as sink:
            create_backup(harness.settings, sink, keys=True)
    finally:
        os.umask(previous)
    assert stat.S_IMODE(output.stat().st_mode) == 0o600
    assert [path.name for path in shared.iterdir()] == [output.name]
    with tarfile.open(output) as archive:
        assert any(name.startswith("home/keys/") for name in archive.getnames())
