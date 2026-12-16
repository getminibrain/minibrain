from cryptography import x509
from sqlalchemy import select

from minibrain.registry.models import EngineCertificate
from tests.conftest import Harness
from tests.test_engine_tls import signing_request, trust
from tests.test_join_requests import HOST, approved

POOL = "gpu"
MACHINE = f"/api/compute/pools/{POOL}/machines/{HOST}"


def bearer(token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {token}"}


def certify(harness: Harness, token: str, host: str) -> x509.Certificate:
    body = {
        "id": f"e-{host}",
        "host": host,
        "pool": POOL,
        "url": f"https://{host}.test:8300",
        "csr": signing_request()[1],
    }
    issued = harness.client.post("/internal/gateway/certificates", json=body, headers=bearer(token))
    assert issued.status_code == 200, issued.text
    return x509.load_pem_x509_certificate(issued.json()["certificate"].encode())


def test_removing_a_machine_revokes_every_certificate_issued_through_its_approval(harness: Harness) -> None:
    approval = approved(harness, pool=POOL)
    worker = {"id": "w-gpu", "host": HOST, "kinds": ["train"], "pool": POOL}
    checked = harness.client.post(
        "/internal/worker/check-in", json={"worker": worker}, headers=bearer(approval.credential)
    )
    engine = checked.json()["engine_token"]
    issued = [certify(harness, token, HOST) for token in (engine, approval.credential)]
    for token in (engine, approval.credential):
        body = {"id": "e-decoy", "host": "decoy", "pool": POOL, "url": "https://decoy.test:8300"}
        decoy = harness.client.post(
            "/internal/gateway/certificates", json=body | {"csr": signing_request()[1]}, headers=bearer(token)
        )
        assert decoy.status_code == 403 and f"for {HOST} only" in decoy.json()["detail"]
    lab_worker = {"id": "w-lab", "host": "lab-1", "kinds": ["train"], "pool": "lab"}
    lab_engine = harness.internal("/check-in", {"worker": lab_worker}).json()["engine_token"]
    lab = {"id": "e-lab", "host": "lab-1", "pool": "lab", "url": "https://lab-1.test:8300", "csr": signing_request()[1]}
    kept = harness.client.post("/internal/gateway/certificates", json=lab, headers=bearer(lab_engine))
    assert kept.status_code == 200, kept.text
    assert harness.client.post(f"{MACHINE}/drain").status_code == 204
    assert harness.client.delete(MACHINE).status_code == 204
    with harness.sessions() as session:
        rows = session.scalars(select(EngineCertificate).order_by(EngineCertificate.id)).all()
        assert [(row.host, row.revoked_at is not None) for row in rows] == [
            (HOST, True),
            (HOST, True),
            ("lab-1", False),
        ]
    revoked = x509.load_pem_x509_crl(trust(harness)["revoked"].encode())
    assert {item.serial_number for item in revoked} == {certificate.serial_number for certificate in issued}
