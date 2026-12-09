import json
from collections.abc import Callable
from typing import Any

import mcp_types as types
from mcp.server.context import ServerRequestContext
from mcp.server.lowlevel import Server
from mcp.shared.exceptions import MCPError
from pydantic import ValidationError

from minibrain.auth.roles import LABELS, Role, allows, role_of
from minibrain.mcp import resources
from minibrain.mcp.calls import Api, ApiRefusal
from minibrain.mcp.tools import BY_NAME, TOOLS, ToolSpec
from minibrain.versions import library_version

SERVER_NAME = "minibrain"
JOURNEY = (
    "minibrain trains, evaluates and serves your own AI models on your infrastructure. The usual journey: "
    "list_datasets, then add_model on a base and a dataset (version 0 is scored at once) or with no data yet "
    "(version 0 is Not scored until a dataset or test examples are added), train_model for a trained version, "
    "get_job until it finishes, compare_versions against the deployed version or v0, deploy_version when it "
    "passes the deploy rule, then call_model. rollback_model goes back to the version deployed before. Tools that "
    "start jobs say Costly; deploy, roll back and undeploy change what apps get."
)
ROLES = (
    "This key lists only the tools its role allows. A Viewer key reads models, versions and jobs and calls "
    "deployed models. {builder} need a Builder key; listing datasets and adding a model also need a key for all "
    "models. When the user asks for one of these and its tool is not listed, say which key it needs, such as "
    '"deploying needs a Builder key; a Builder or Admin creates one under API keys", never only that no tool does it. '
    "No key has the Admin role."
)
BASES = (
    "add_model uses a base model already on this install. Downloading a base accepts its licence for the whole "
    "install, so an admin downloads it in Discover; no key can. When the user wants a base that is not here, say so."
)
NOT_SIGNED_IN = -32001
UNKNOWN_TOOL = "No tool called {name}"
ROLE_NEEDED = "{doing} needs a {role} key; a Builder or Admin creates one under API keys."

Context = ServerRequestContext[Any, Any]
ApiOf = Callable[[Context], Api]


def as_text(found: Any) -> str:
    return found if isinstance(found, str) else json.dumps(found, indent=1, default=str, ensure_ascii=False)


def failed(message: str) -> types.CallToolResult:
    return types.CallToolResult(content=[types.TextContent(text=message)], is_error=True)


def invalid(error: ValidationError) -> str:
    problems = []
    for item in error.errors():
        place = ".".join(str(part) for part in item["loc"])
        problems.append(f"{place}: {item['msg']}" if place else item["msg"])
    return "Invalid arguments: " + "; ".join(problems)


async def role_of_key(api: Api) -> Role | None:
    try:
        found = await api.get("/api/auth/session")
    except ApiRefusal as refusal:
        raise MCPError(NOT_SIGNED_IN, refusal.detail) from refusal
    person = (found or {}).get("person") or {}
    return role_of(person.get("role"))


def allowed(spec: ToolSpec, role: Role | None) -> bool:
    return allows(role, spec.role)


def builder_actions() -> str:
    found = [spec.doing.lower() for spec in TOOLS if spec.role == Role.BUILDER and spec.doing]
    return ", ".join(found[:-1]).capitalize() + f" and {found[-1]}"


def instructions() -> str:
    return " ".join([JOURNEY, ROLES.format(builder=builder_actions()), BASES])


def role_needed(spec: ToolSpec) -> str:
    return ROLE_NEEDED.format(doing=spec.doing or spec.title, role=LABELS[spec.role])


async def run_tool(api: Api, spec: ToolSpec, arguments: dict[str, Any] | None) -> types.CallToolResult:
    try:
        parsed = spec.arguments.model_validate(arguments or {})
    except ValidationError as error:
        return failed(invalid(error))
    try:
        found = await spec.run(api, parsed)
    except ApiRefusal as refusal:
        return failed(f"{refusal.status}: {refusal.detail}")
    return types.CallToolResult(content=[types.TextContent(text=as_text(found))])


def build_server(api_of: ApiOf) -> Server[Any]:
    async def list_tools(ctx: Context, _params: types.PaginatedRequestParams | None) -> types.ListToolsResult:
        role = await role_of_key(api_of(ctx))
        return types.ListToolsResult(tools=[spec.tool() for spec in TOOLS if allowed(spec, role)])

    async def call_tool(ctx: Context, params: types.CallToolRequestParams) -> types.CallToolResult:
        spec = BY_NAME.get(params.name)
        if spec is None:
            return failed(UNKNOWN_TOOL.format(name=params.name))
        api = api_of(ctx)
        if spec.role != Role.VIEWER and not allowed(spec, await role_of_key(api)):
            return failed(role_needed(spec))
        return await run_tool(api, spec, params.arguments)

    async def list_resources(ctx: Context, _params: types.PaginatedRequestParams | None) -> types.ListResourcesResult:
        try:
            found = await resources.model_cards(api_of(ctx))
        except ApiRefusal as refusal:
            raise MCPError(NOT_SIGNED_IN, refusal.detail) from refusal
        return types.ListResourcesResult(resources=found)

    async def list_templates(
        _ctx: Context, _params: types.PaginatedRequestParams | None
    ) -> types.ListResourceTemplatesResult:
        return types.ListResourceTemplatesResult(resource_templates=list(resources.TEMPLATES))

    async def read_resource(ctx: Context, params: types.ReadResourceRequestParams) -> types.ReadResourceResult:
        try:
            found = await resources.read(api_of(ctx), params.uri)
        except ApiRefusal as refusal:
            raise MCPError(types.INVALID_PARAMS, f"{refusal.status}: {refusal.detail}") from refusal
        return types.ReadResourceResult(contents=[found])

    return Server(
        SERVER_NAME,
        version=library_version(SERVER_NAME) or "unknown",
        title="minibrain",
        instructions=instructions(),
        on_list_tools=list_tools,
        on_call_tool=call_tool,
        on_list_resources=list_resources,
        on_list_resource_templates=list_templates,
        on_read_resource=read_resource,
    )
