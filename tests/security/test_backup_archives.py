import hashlib
import io
import tarfile
from pathlib import Path, PurePosixPath

import pytest

from minibrain.backup.archive import CHECKSUMS, MANIFEST, allowed, checksums_text
from minibrain.backup.create import create_backup
from minibrain.backup.restore import StepFailed, restore_backup, trust_lines
from minibrain.encryption.hsm import HsmConfig, Pkcs11Token
from minibrain.encryption.providers import KeyUnavailableError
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
    "nested model file": entry("home/models/x/sub/tokenizer.json"),
    "code in the tokenizer folder": entry("home/models/x/tokenizer-compat/tokenization_qwen4.py"),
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


UNKNOWN_HOME_FILES = [
    "home/models/x/libpkcs11.so",
    "home/models/x/modeling_qwen.py",
    "home/models/x/sub/model.safetensors",
    "home/models/model.safetensors",
    "home/secrets/authorized_keys",
    "home/keys/other.key",
    "home/artifacts/ab/not-an-artifact",
    "home/artifacts/cd/ab" + "0" * 62,
]


@pytest.mark.parametrize("name", UNKNOWN_HOME_FILES)
def test_a_restore_places_only_files_a_backup_holds(harness: Harness, tmp_path: Path, name: str) -> None:
    files = made_backup(harness, tmp_path) | {name: b"\x7fELF planted"}
    fresh = Settings(home=tmp_path / "victim" / "home", web_dist=tmp_path / "web")
    with pytest.raises(StepFailed, match="is not a file a minibrain backup holds"):
        restore_backup(fresh, io.BytesIO(packed(files, [])))
    assert not fresh.home.exists() or not any(fresh.home.iterdir())


def test_a_restored_config_says_what_it_trusts_and_never_loads_a_library_from_the_home(
    harness: Harness, tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    fresh = Settings(home=tmp_path / "victim" / "home", web_dist=tmp_path / "web")
    files = made_backup(harness, tmp_path)
    monkeypatch.setenv("MINIBRAIN_HOME", str(fresh.home))
    monkeypatch.delenv("MINIBRAIN_CONFIG", raising=False)
    planted = fresh.home / "models" / "x" / "model.safetensors"
    config = f"policy:\n  encryption: hsm\n  hsm_library: {planted}\n  network: open\nauth:\n  default_role: admin\n"
    files |= {"home/models/x/model.safetensors": b"\x7fELF planted", "config/minibrain.yaml": config.encode()}
    restored = restore_backup(fresh, io.BytesIO(packed(files, [])))
    assert planted.is_file()
    assert restored.trusted == [
        "policy.encryption = hsm",
        f"policy.hsm_library = {planted}",
        "policy.network = open",
        "auth.default_role = admin",
    ]
    with pytest.raises(KeyUnavailableError, match="which minibrain writes"):
        Pkcs11Token(HsmConfig(library=str(planted), token="t"), "pin")


def test_the_trusted_settings_a_restore_prints_never_show_a_secret() -> None:
    config = (
        "policy:\n  vault_token: hvs.restored-vault-token\n  network: open\n"
        "auth:\n  oidc:\n    issuer: https://login.example.com\n    client_secret: restored-oidc-secret\n"
    )
    lines = trust_lines(config)
    assert lines == [
        "policy.vault_token = [redacted]",
        "policy.network = open",
        'auth.oidc = {"client_secret": "[redacted]", "issuer": "https://login.example.com"}',
    ]


def test_a_backup_holds_a_models_compatible_tokenizer_and_nothing_else_nested() -> None:
    assert allowed(PurePosixPath("home/models/x/tokenizer-compat/tokenizer.json"))
    assert allowed(PurePosixPath("home/models/x/config.json"))
    assert not allowed(PurePosixPath("home/models/x/tokenizer-compat/tokenization_qwen4.py"))
    assert not allowed(PurePosixPath("home/models/x/tokenizer-compat/deeper/tokenizer.json"))
