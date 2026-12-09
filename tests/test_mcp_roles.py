from typing import Any

from mcp import Client
from sqlalchemy import select

from minibrain.base_models import BASE_MODELS
from minibrain.mcp.server import role_needed
from minibrain.mcp.tools import BY_NAME, TOOLS
from minibrain.registry.models import CatalogModel, Model
from tests.conftest import Harness
from tests.test_mcp import call, dataset_slug, management_key, over_http, text_of

DEPLOY_NEEDS = "Deploying a version needs a Builder key; a Builder or Admin creates one under API keys."


def instructions_for(harness: Harness, secret: str) -> str:
    async def reading(mcp: Client) -> Any:
        return mcp.instructions

    return str(over_http(harness, secret, reading))


def test_the_server_tells_an_agent_which_key_a_missing_tool_needs(harness: Harness) -> None:
    viewer = management_key(harness, role="viewer", name="reader")["secret"]
    told = instructions_for(harness, viewer)
    assert '"deploying needs a Builder key; a Builder or Admin creates one under API keys"' in told
    assert "listing datasets and adding a model also need a key for all models" in told
    assert "an admin downloads it in Discover; no key can" in told
    assert "No key has the Admin role" in told
    for spec in TOOLS:
        if spec.doing:
            assert spec.doing.lower() in told, spec.name


def test_a_viewer_key_is_told_the_role_a_tool_needs(harness: Harness) -> None:
    viewer = management_key(harness, role="viewer", name="reader")["secret"]
    refused = call(harness, viewer, "deploy_version", {"model": "anything", "version": 1})
    assert refused.is_error and text_of(refused) == DEPLOY_NEEDS
    assert role_needed(BY_NAME["deploy_version"]) == DEPLOY_NEEDS
    refused = call(harness, viewer, "add_model", {"name": "Triage", "dataset": dataset_slug(harness)})
    assert refused.is_error and text_of(refused).startswith("Adding a model needs a Builder key")
    with harness.sessions() as session:
        assert session.scalar(select(Model)) is None


def test_no_key_downloads_a_base_and_add_model_says_who_does(harness: Harness) -> None:
    assert not [spec.name for spec in TOOLS if "download" in spec.name or "base" in spec.name]
    builder = management_key(harness)["secret"]
    with harness.sessions() as session:
        entry = session.scalar(select(CatalogModel).where(CatalogModel.id.not_in(BASE_MODELS)).limit(1))
        assert entry is not None
        key, name = entry.id, entry.name
    refused = call(harness, builder, "add_model", {"name": "Triage", "base_model": key})
    assert (
        refused.is_error
        and text_of(refused) == f"409: {name} is not on this install; an admin downloads it in Discover"
    )


def test_no_key_gets_the_admin_role(harness: Harness) -> None:
    refused = harness.client.post("/api/keys", json={"name": "root", "all_models": True, "role": "admin"})
    assert refused.status_code == 422
