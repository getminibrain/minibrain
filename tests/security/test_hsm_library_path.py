from pathlib import Path

import pytest

from minibrain.encryption.hsm import HsmConfig, Pkcs11Token, library_problem
from minibrain.encryption.providers import KeyUnavailableError


@pytest.fixture
def places(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> dict[str, Path]:
    home = tmp_path / "home"
    config = tmp_path / "etc" / "minibrain"
    library = tmp_path / "opt" / "hsm"
    for folder in (home / "models" / "x", config, library):
        folder.mkdir(parents=True)
        folder.chmod(0o755)
    monkeypatch.setenv("MINIBRAIN_HOME", str(home))
    monkeypatch.setenv("MINIBRAIN_CONFIG", str(config / "minibrain.yaml"))
    good = library / "libpkcs11.so"
    good.write_bytes(b"\x7fELF")
    good.chmod(0o644)
    return {"home": home, "config": config, "library": library, "good": good}


def planted(folder: Path, name: str = "libpkcs11.so", mode: int = 0o644) -> Path:
    found = folder / name
    found.write_bytes(b"\x7fELF")
    found.chmod(mode)
    return found


def test_a_library_outside_minibrains_folders_that_only_its_owner_writes_is_accepted(places: dict[str, Path]) -> None:
    assert library_problem(str(places["good"])) is None


def test_a_library_in_the_home_or_the_config_folder_is_refused(places: dict[str, Path]) -> None:
    for found in (planted(places["home"] / "models" / "x", "model.safetensors"), planted(places["config"])):
        problem = library_problem(str(found))
        assert problem is not None and "which minibrain writes" in problem
        with pytest.raises(KeyUnavailableError, match="which minibrain writes"):
            Pkcs11Token(HsmConfig(library=str(found), token="t"), "pin")


def test_a_link_into_the_home_is_judged_by_where_it_leads(places: dict[str, Path]) -> None:
    target = planted(places["home"] / "models" / "x", "model.safetensors")
    link = places["library"] / "linked.so"
    link.symlink_to(target)
    assert "which minibrain writes" in (library_problem(str(link)) or "")


def test_a_relative_missing_or_folder_path_is_refused(places: dict[str, Path]) -> None:
    assert "not an absolute path" in (library_problem("libpkcs11.so") or "")
    assert "does not exist or is not a regular file" in (library_problem(str(places["library"] / "missing.so")) or "")
    assert "does not exist or is not a regular file" in (library_problem(str(places["library"])) or "")
    assert "not an absolute path" in (library_problem("") or "")


@pytest.mark.parametrize("mode", [0o664, 0o646, 0o666])
def test_a_library_others_can_write_is_refused(places: dict[str, Path], mode: int) -> None:
    found = planted(places["library"], "writable.so", mode)
    assert "writable by group or others" in (library_problem(str(found)) or "")


def test_a_library_in_a_folder_others_can_write_is_refused(places: dict[str, Path]) -> None:
    places["library"].chmod(0o777)
    assert "writable by group or others" in (library_problem(str(places["good"])) or "")
