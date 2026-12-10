from fastapi.testclient import TestClient

from tests.conftest import Harness

OUTSIDE = "not-for-the-web.txt"
PAGE = "<!doctype html><title>minibrain</title>"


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
