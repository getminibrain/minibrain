import json
import re
from dataclasses import dataclass

import mcp_types as types

from minibrain.mcp.calls import Api, ApiRefusal
from minibrain.mcp.tools import model_path, version_in, versions_of
from minibrain.mcp.views import version_view

SCHEME = "minibrain://"
MARKDOWN = "text/markdown"
JSON = "application/json"
CARD = re.compile(r"^minibrain://models/(?P<model>[A-Za-z0-9][A-Za-z0-9._-]{0,199})/card$")
VERSION = re.compile(
    r"^minibrain://models/(?P<model>[A-Za-z0-9][A-Za-z0-9._-]{0,199})/versions/(?P<version>[0-9]{1,6})/"
    r"(?P<part>card|evaluation)$"
)

TEMPLATES = (
    types.ResourceTemplate(
        name="model-card",
        title="Model card",
        uri_template="minibrain://models/{model}/card",
        description="The model card of a custom model's deployed version, else its newest ready version, as Markdown.",
        mime_type=MARKDOWN,
    ),
    types.ResourceTemplate(
        name="version-card",
        title="Version card",
        uri_template="minibrain://models/{model}/versions/{version}/card",
        description="One version's model card, as Markdown.",
        mime_type=MARKDOWN,
    ),
    types.ResourceTemplate(
        name="version-evaluation",
        title="Version evaluation",
        uri_template="minibrain://models/{model}/versions/{version}/evaluation",
        description="One version's evaluation: scores per metric, latency and the deploy rule's checks, as JSON.",
        mime_type=JSON,
    ),
)


@dataclass(frozen=True)
class Wanted:
    model: str
    version: int | None
    part: str


def wanted(uri: str) -> Wanted:
    card = CARD.match(uri)
    if card is not None:
        return Wanted(card["model"], None, "card")
    found = VERSION.match(uri)
    if found is None:
        raise ApiRefusal(404, f"No resource {uri}")
    return Wanted(found["model"], int(found["version"]), found["part"])


def card_version(versions: list[dict[str, object]]) -> int | None:
    ready = [item for item in versions if item.get("status") == "ready"]
    current = [item for item in ready if item.get("current")]
    chosen = current or ready
    number = chosen[0]["number"] if chosen else None
    return number if isinstance(number, int) else None


async def model_cards(api: Api) -> list[types.Resource]:
    rows = await api.get("/api/models", {"kind": "custom"})
    return [
        types.Resource(
            name=f"{row['key']}-card",
            title=f"{row['name']} model card",
            uri=f"{SCHEME}models/{row['key']}/card",
            mime_type=MARKDOWN,
        )
        for row in rows
        if row.get("ready_version") is not None or row.get("current_version") is not None
    ]


async def read(api: Api, uri: str) -> types.TextResourceContents:
    asked = wanted(uri)
    versions = await versions_of(api, asked.model)
    number = asked.version if asked.version is not None else card_version(versions)
    if number is None:
        raise ApiRefusal(404, f"{asked.model} has no ready version with a card yet")
    if asked.part == "evaluation":
        found = version_view(version_in(versions, asked.model, number))
        return types.TextResourceContents(uri=uri, mime_type=JSON, text=json.dumps(found, indent=1, default=str))
    text = await api.text(f"{model_path(asked.model)}/versions/{number}/card.md")
    return types.TextResourceContents(uri=uri, mime_type=MARKDOWN, text=text)
