from minibrain.auth.roles import Role
from tests.conftest import Harness
from tests.fake_embedder import FakeEmbedder
from tests.test_access_groups import give_groups
from tests.test_answer import indexed
from tests.test_retrieval import SLUG

SALARY = "75,000"
OUTSIDER = "outsider@example.com"
ANSWERS = f"/api/models/{SLUG}/versions/0/answers"
READ_AS_THE_CALLER = (
    f"/api/models/{SLUG}/versions",
    f"/api/models/{SLUG}",
    f"/api/models/{SLUG}/versions/0/card.md",
    f"/api/models/{SLUG}/versions/0/prompt-layout",
    f"/api/models/{SLUG}/overview",
)


def test_a_builder_outside_a_group_never_reads_its_documents_in_scored_answers(
    harness: Harness, embedder: FakeEmbedder
) -> None:
    indexed(harness)
    assert SALARY in harness.client.get(ANSWERS).text
    builder = harness.person(Role.BUILDER, OUTSIDER)
    refused = builder.get(ANSWERS)
    assert refused.status_code == 403 and SALARY not in refused.text
    assert "cannot read every document" in refused.json()["detail"]
    for path in READ_AS_THE_CALLER:
        reply = builder.get(path)
        assert reply.status_code == 200 and SALARY not in reply.text, path
    jobs = harness.client.get("/api/jobs").json()["items"]
    assert jobs and all(SALARY not in builder.get(f"/api/jobs/{job['id']}").text for job in jobs)
    give_groups(harness, OUTSIDER, ["hr"])
    assert SALARY in builder.get(ANSWERS).text
