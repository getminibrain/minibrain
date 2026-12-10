import io
import re
from urllib.parse import unquote

from fastapi.testclient import TestClient

from minibrain.artifacts import Packing
from minibrain.registry.files import ArtifactKind, register
from tests.conftest import Harness

OUTSIDE = "not-for-the-web.txt"
PAGE = "<!doctype html><title>minibrain</title>"
HEADER = re.compile(
    r'^attachment; filename="(?P<plain>[^"\\]*)"(?:; filename\*=UTF-8\'\'(?P<encoded>[A-Za-z0-9%._~-]+))?$'
)
NAMES = {
    'quote".csv': "quote.csv",
    "données €.csv": "donnes .csv",
    "x.csv\"; filename*=UTF-8''evil.html": "x.csv; filename*=UTF-8''evil.html",
    "back\\slash.csv": "backslash.csv",
}


def test_the_web_root_serves_only_its_own_files(harness: Harness) -> None:
    dist = harness.settings.web_dist
    (dist / "assets").mkdir(parents=True)
    (dist / "index.html").write_text(PAGE)
    (dist / "assets" / "app.js").write_text("console.log(1)")
    outside = harness.settings.home / OUTSIDE
    outside.write_text("kept outside")
    (dist / "assets" / "link.txt").symlink_to(outside)
    anonymous = TestClient(harness.app)
    for path in (
        f"/../{OUTSIDE}",
        f"/..%2f{OUTSIDE}",
        f"/%2e%2e/{OUTSIDE}",
        f"/assets/..%2f..%2f{OUTSIDE}",
        f"/%2e%2e%2f%2e%2e%2fhome%2f{OUTSIDE}",
        "/assets/link.txt",
    ):
        reply = anonymous.get(path)
        assert reply.status_code == 200 and reply.text == PAGE, path
    assert anonymous.get("/assets/app.js").text == "console.log(1)"


def saved_as(header: str) -> tuple[str, str]:
    found = HEADER.fullmatch(header)
    assert found is not None, header
    return found["plain"], unquote(found["encoded"]) if found["encoded"] else found["plain"]


def test_a_download_keeps_its_name_inside_its_header(harness: Harness) -> None:
    store = harness.app.state.store
    builder = TestClient(harness.app, cookies=harness.client.cookies)
    for name, plain in NAMES.items():
        stored = store.put_stream(io.BytesIO(name.encode()))
        with harness.sessions() as session:
            register(session, stored.id, ArtifactKind.SOURCE, Packing.FILE, name, stored.size)
            session.commit()
        reply = builder.get(f"/api/artifacts/{stored.id}")
        assert reply.status_code == 200, name
        assert saved_as(reply.headers["content-disposition"]) == (plain, name), name
