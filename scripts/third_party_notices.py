import argparse
import io
import re
import sys
import tarfile
import time
import tomllib
import urllib.error
import urllib.request
import zipfile
from collections.abc import Callable, Iterable, Sequence
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from email.parser import HeaderParser
from pathlib import Path, PurePosixPath
from typing import Any

from scripts.check_licences import PYPI, ROOT, fetch_json, pnpm_listing, python_package, python_pins

NOTICES = ROOT / "THIRD_PARTY_NOTICES.md"
HEAD = ROOT / "scripts" / "third_party_notices_head.md"
KERNELS = Path("deploy/image/cuda-kernels.txt")
GENERATED = "## Python packages"
LICENCE_NAMES = re.compile(r"^(licen[cs]e|copying|notice|copyright|authors)", re.IGNORECASE)
PREFERRED_WHEELS = ("-none-any.whl", "manylinux_2_28_x86_64.whl", "manylinux2014_x86_64.whl", "x86_64.whl")
BLOCK = 1 << 16
SDIST_LIMIT = 50 << 20
INTRO = """`scripts/third_party_notices.py` writes the rest of this file from `uv.lock` and `web/pnpm-lock.yaml` when
minibrain is built: every Python package the wheel can install, with every extra and no dev tools, and every
production dependency of the web UI. The tables give each package's version and licence; the licence texts follow, as
each package ships them, with the copyright lines they carry. A text shipped by several packages is printed once."""
KERNELS_INTRO = f"The CUDA image also installs these, pinned in `{KERNELS.as_posix()}`."
MISSING_MODULES = "web/node_modules is missing: run pnpm --dir web install --frozen-lockfile first"


Lookup = Callable[[str], dict[str, Any]]
Listing = Callable[[], dict[str, list[dict[str, Any]]]]


@dataclass(frozen=True)
class Notice:
    ecosystem: str
    name: str
    version: str
    licence: str
    texts: tuple[tuple[str, str], ...]


def canonical(name: str) -> str:
    return re.sub(r"[-_.]+", "-", name).lower()


class RemoteFile(io.RawIOBase):
    def __init__(self, url: str, size: int) -> None:
        self.url = url
        self.size = size
        self.position = 0

    def readable(self) -> bool:
        return True

    def seekable(self) -> bool:
        return True

    def tell(self) -> int:
        return self.position

    def seek(self, offset: int, whence: int = io.SEEK_SET) -> int:
        start = {io.SEEK_SET: 0, io.SEEK_CUR: self.position, io.SEEK_END: self.size}[whence]
        self.position = max(0, start + offset)
        return self.position

    def readinto(self, buffer: Any) -> int:
        if self.position >= self.size:
            return 0
        end = min(self.size, self.position + len(buffer)) - 1
        data = fetch_bytes(self.url, f"bytes={self.position}-{end}")
        buffer[: len(data)] = data
        self.position += len(data)
        return len(data)


def fetch_bytes(url: str, byte_range: str | None = None, attempts: int = 4) -> bytes:
    headers = {"Range": byte_range} if byte_range else {}
    for attempt in range(attempts):
        try:
            request = urllib.request.Request(url, headers=headers)
            with urllib.request.urlopen(request, timeout=60) as response:
                return response.read()
        except (urllib.error.URLError, TimeoutError):
            if attempt == attempts - 1:
                raise
            time.sleep(2**attempt)
    raise RuntimeError(url)


def licence_paths(names: Iterable[str]) -> list[str]:
    found = []
    for name in names:
        path = PurePosixPath(name)
        info = next((index for index, part in enumerate(path.parts) if part.endswith(".dist-info")), None)
        if info is None or name.endswith("/"):
            continue
        inside = path.parts[info + 1 :]
        if inside[:1] == ("licenses",) or (len(inside) == 1 and LICENCE_NAMES.match(inside[0])):
            found.append(name)
    return sorted(found)


def text_of(data: bytes) -> str:
    text = data.decode("utf-8", errors="replace").replace("\r\n", "\n").replace("\r", "\n")
    return "\n".join(line.rstrip() for line in text.split("\n")).strip("\n")


def metadata_licence(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    metadata = next((name for name in archive.namelist() if name.endswith(".dist-info/METADATA")), None)
    if metadata is None:
        return []
    found = HeaderParser().parsestr(archive.read(metadata).decode("utf-8", errors="replace")).get("License") or ""
    return [("METADATA License", text_of(found.encode()))] if "\n" in found.strip() else []


def inside_dist_info(name: str) -> str:
    return name.split(".dist-info/", 1)[1]


def wheel_texts(archive: zipfile.ZipFile) -> list[tuple[str, str]]:
    found = [(inside_dist_info(name), text_of(archive.read(name))) for name in licence_paths(archive.namelist())]
    return [item for item in found if item[1]] or metadata_licence(archive)


def sdist_texts(url: str) -> list[tuple[str, str]]:
    found = []
    with urllib.request.urlopen(url, timeout=120) as response, tarfile.open(fileobj=response, mode="r|gz") as archive:
        for member in archive:
            parts = PurePosixPath(member.name).parts
            if member.isfile() and len(parts) in (2, 3) and LICENCE_NAMES.match(parts[-1]):
                stream = archive.extractfile(member)
                if stream is not None:
                    found.append(("/".join(parts[1:]), text_of(stream.read())))
    return sorted(found)


def chosen_file(package: dict[str, Any]) -> tuple[str, int, bool]:
    wheels = package.get("wheels") or []
    for ending in PREFERRED_WHEELS:
        wheel = next((item for item in wheels if item["url"].endswith(ending)), None)
        if wheel is not None:
            return wheel["url"], wheel["size"], True
    if wheels:
        return wheels[0]["url"], wheels[0]["size"], True
    sdist = package["sdist"]
    return sdist["url"], sdist.get("size", 0), False


def locked_packages(root: Path) -> dict[tuple[str, str], dict[str, Any]]:
    lock = tomllib.loads((root / "uv.lock").read_text())
    return {(canonical(item["name"]), item["version"]): item for item in lock["package"]}


def python_texts(package: dict[str, Any]) -> list[tuple[str, str]]:
    url, size, wheel = chosen_file(package)
    if not wheel:
        return sdist_texts(url)
    with zipfile.ZipFile(io.BufferedReader(RemoteFile(url, size), buffer_size=BLOCK)) as archive:
        found = wheel_texts(archive)
    sdist = package.get("sdist") or {}
    if not found and sdist.get("url") and sdist.get("size", SDIST_LIMIT) < SDIST_LIMIT:
        return sdist_texts(sdist["url"])
    return found


def python_notice(pin: tuple[str, str], package: dict[str, Any], lookup: Lookup) -> Notice:
    found = python_package(pin, lookup)
    return Notice("python", found.name, found.version, found.licence, tuple(python_texts(package)))


def python_notices(root: Path, lookup: Lookup) -> list[Notice]:
    locked = locked_packages(root)

    def notice(pin: tuple[str, str]) -> Notice:
        return python_notice(pin, locked[(canonical(pin[0]), pin[1])], lookup)

    with ThreadPoolExecutor(max_workers=16) as pool:
        return list(pool.map(notice, python_pins(root)))


def kernel_pins(root: Path) -> list[tuple[str, str]]:
    path = root / KERNELS
    text = path.read_text() if path.is_file() else ""
    return sorted({(canonical(name), version) for name, version in re.findall(r"^([\w.-]+)==([^\s;]+)", text, re.M)})


def released_files(pin: tuple[str, str], lookup: Lookup) -> dict[str, Any]:
    files = lookup(PYPI.format(name=pin[0], version=pin[1]))["urls"]
    found = {kind: [item for item in files if item["packagetype"] == kind] for kind in ("bdist_wheel", "sdist")}
    return {"wheels": found["bdist_wheel"], "sdist": next(iter(found["sdist"]), {})}


def kernel_notices(root: Path, lookup: Lookup, shipped: list[Notice]) -> list[Notice]:
    known = {(canonical(notice.name), notice.version) for notice in shipped}
    pins = [pin for pin in kernel_pins(root) if pin not in known]
    return [python_notice(pin, released_files(pin, lookup), lookup) for pin in pins]


def folder_texts(folder: Path) -> list[tuple[str, str]]:
    files = sorted(path for path in folder.iterdir() if path.is_file() and LICENCE_NAMES.match(path.name))
    return [(path.name, text_of(path.read_bytes())) for path in files if text_of(path.read_bytes())]


def web_notices(listing: dict[str, list[dict[str, Any]]]) -> list[Notice]:
    found = []
    for licence, entries in listing.items():
        for entry in entries:
            for version, path in zip(entry.get("versions") or [""], entry.get("paths") or [], strict=False):
                texts = folder_texts(Path(path))
                found.append(Notice("web", entry["name"], version, licence, tuple(texts)))
    return found


def fence_for(text: str) -> str:
    longest = max((len(run) for run in re.findall(r"~+", text)), default=0)
    return "~" * max(3, longest + 1)


def table(notices: list[Notice]) -> list[str]:
    rows = ["| Package | Version | Licence |", "|---|---|---|"]
    rows += [f"| {item.name} | {item.version} | {item.licence or 'not stated'} |" for item in notices]
    return rows


def label(notice: Notice, file: str) -> str:
    return f"{notice.name} {notice.version} ({file})"


def texts_section(notices: list[Notice]) -> list[str]:
    shared: dict[str, list[str]] = {}
    for notice in notices:
        for file, text in notice.texts:
            shared.setdefault(text, []).append(label(notice, file))
    lines = ["## Licence texts", ""]
    for text, owners in sorted(shared.items(), key=lambda item: (min(item[1], key=str.lower).lower(), item[0])):
        fence = fence_for(text)
        lines += [f"### {', '.join(sorted(owners, key=str.lower))}", "", f"{fence}text", text, fence, ""]
    missing = sorted((label(notice, "no licence file") for notice in notices if not notice.texts), key=str.lower)
    if missing:
        lines += [
            "### Packages that ship no licence file",
            "",
            "Their licence is the one the tables name:",
            "",
        ]
        lines += [f"- {item}" for item in missing] + [""]
    return lines


def sort_key(notice: Notice) -> tuple[str, str]:
    return notice.name.lower(), notice.version


def render(head: str, python: list[Notice], web: list[Notice], kernels: Sequence[Notice] = ()) -> str:
    order = sorted(python, key=sort_key), sorted(web, key=sort_key), sorted(kernels, key=sort_key)
    lines = [head.rstrip("\n"), "", GENERATED, "", INTRO, "", *table(order[0])]
    lines += ["", "## Web packages", "", *table(order[1]), ""]
    if order[2]:
        lines += ["## CUDA image packages", "", KERNELS_INTRO, "", *table(order[2]), ""]
    lines += texts_section([*order[0], *order[1], *order[2]])
    return "\n".join(lines).rstrip("\n") + "\n"


def generate(root: Path = ROOT, lookup: Lookup = fetch_json, listing: Listing = pnpm_listing) -> str:
    python = python_notices(root, lookup)
    return render(HEAD.read_text(), python, web_notices(listing()), kernel_notices(root, lookup, python))


def main(argv: list[str] | None = None) -> int:
    argparse.ArgumentParser(description=f"Write {NOTICES.name} from uv.lock and the web lockfile").parse_args(argv)
    if not (ROOT / "web" / "node_modules").is_dir():
        print(MISSING_MODULES, file=sys.stderr)
        return 1
    generated = generate()
    NOTICES.write_text(generated)
    print(f"Wrote {NOTICES.name}: {generated.count(chr(10))} lines, {len(generated.encode()) // 1024} KiB")
    return 0


if __name__ == "__main__":
    sys.exit(main())
