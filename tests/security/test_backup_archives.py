import hashlib
import io
import tarfile
from pathlib import Path

import pytest

from minibrain.backup.archive import CHECKSUMS, MANIFEST, checksums_text
from minibrain.backup.create import create_backup
from minibrain.backup.restore import StepFailed, restore_backup
from minibrain.settings import Settings
from tests.conftest import Harness

ESCAPE = "escaped-by-a-backup.txt"


def made_backup(harness: Harness, tmp_path: Path) -> dict[str, bytes]:
    archive = tmp_path / "made.tar"
    with archive.open("wb") as sink:
        create_backup(harness.settings, sink, keys=True)
    with tarfile.open(archive) as opened:
        return {info.name: (opened.extractfile(info) or io.BytesIO()).read() for info in opened.getmembers()}


def packed(files: dict[str, bytes], extra: list[tarfile.TarInfo], listed: bool = True) -> bytes:
    names = {name: hashlib.sha256(data).hexdigest() for name, data in files.items() if name != CHECKSUMS}
    names |= {info.name: hashlib.sha256(b"").hexdigest() for info in extra} if listed else {}
    buffer = io.BytesIO()
    with tarfile.open(fileobj=buffer, mode="w") as archive:
        for name in [MANIFEST, *[name for name in files if name not in (MANIFEST, CHECKSUMS)]]:
            info = tarfile.TarInfo(name)
            info.size = len(files[name])
            archive.addfile(info, io.BytesIO(files[name]))
        for info in extra:
            archive.addfile(info, io.BytesIO(b"") if info.isfile() else None)
        checksums = checksums_text(names)
        info = tarfile.TarInfo(CHECKSUMS)
        info.size = len(checksums)
        archive.addfile(info, io.BytesIO(checksums))
    return buffer.getvalue()


def entry(name: str, kind: bytes = tarfile.REGTYPE, target: str = "") -> tarfile.TarInfo:
    info = tarfile.TarInfo(name)
    info.type = kind
    info.linkname = target
    return info


HOSTILE = {
    "dot-dot": entry(f"home/models/../../../{ESCAPE}"),
    "absolute": entry(f"/home/models/{ESCAPE}"),
    "outside the parts": entry(f"home/{ESCAPE}"),
    "unknown top folder": entry(f"config/{ESCAPE}"),
    "empty part": entry(f"home/models//{ESCAPE}"),
    "dot part": entry(f"home/models/./{ESCAPE}"),
    "symbolic link": entry("home/models/x/link", tarfile.SYMTYPE, f"../../../../{ESCAPE}"),
    "hard link": entry("home/models/x/hard", tarfile.LNKTYPE, "/etc/hosts"),
    "device": entry("home/models/x/null", tarfile.CHRTYPE),
    "folder": entry("home/models/x", tarfile.DIRTYPE),
}


@pytest.mark.parametrize("case", sorted(HOSTILE))
def test_a_restore_refuses_members_a_backup_never_holds(harness: Harness, tmp_path: Path, case: str) -> None:
    files = made_backup(harness, tmp_path)
    fresh = Settings(home=tmp_path / "victim" / "home", web_dist=tmp_path / "web")
    before = set(tmp_path.rglob("*"))
    with pytest.raises(StepFailed, match="nothing was changed"):
        restore_backup(fresh, io.BytesIO(packed(files, [HOSTILE[case]])))
    created = set(tmp_path.rglob("*")) - before
    assert not any(ESCAPE in path.name for path in created)
    assert not fresh.home.exists() or not any(fresh.home.iterdir())


def test_a_file_not_listed_in_the_checksums_is_refused_before_anything_is_placed(
    harness: Harness, tmp_path: Path
) -> None:
    files = made_backup(harness, tmp_path)
    fresh = Settings(home=tmp_path / "victim" / "home", web_dist=tmp_path / "web")
    extra = entry("home/models/x/unlisted.safetensors")
    with pytest.raises(StepFailed, match="not listed in SHA256SUMS"):
        restore_backup(fresh, io.BytesIO(packed(files, [extra], listed=False)))
    assert not fresh.home.exists() or not any(fresh.home.iterdir())
