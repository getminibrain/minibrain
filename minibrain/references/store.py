import math
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlparse

from sqlalchemy import func, select
from sqlalchemy.orm import Session

from minibrain.connections.vault import VaultError, seal, unseal
from minibrain.models.hub import offline
from minibrain.policy import PolicyError, locked_sources
from minibrain.policy import load as load_policy
from minibrain.providers.bedrock import ACCESS_KEY, API_KEY, REGION, AwsKeys
from minibrain.providers.chat import PROVIDER_LABELS, PROVIDERS, Endpoint, provider_label
from minibrain.providers.clients import auths_of, default_url, public_url, regional
from minibrain.registry.models import AuditEvent, ReferenceModel, ReferenceRun, UpstreamRoute, now
from minibrain.registry.service import ConflictError, NotFoundError
from minibrain.settings import Settings

POLICY = "reference_models"
NAME_LENGTH = 80
MODEL_LENGTH = 200
OFFLINE = "This install is offline (MINIBRAIN_OFFLINE=1), so reference models are off"
OFF = "Reference models are off. An admin turns them on under Settings, Security, Reference models"
LOCKED_OFF = "Reference models are off, set by configuration"
SAVED_ADDRESS = "the saved key goes only to {saved}; give the key again to use {draft}"
SAVED_AUTH = "the saved credentials are {saved}; give {draft} to switch"
AUTH_LABELS = {API_KEY: "an API key", ACCESS_KEY: "an access key"}
WANTED = {API_KEY: "the API key", ACCESS_KEY: "the access key ID and secret access key"}
REGION_EXAMPLE = "us-east-1"
PUBLIC = "{label}'s own API is not inside your network; mark only a private endpoint, such as a VPC endpoint"


class ReferenceProblem(Exception):
    pass


@dataclass(frozen=True)
class Draft:
    name: str
    provider: str
    base_url: str
    model: str
    input_price: float
    output_price: float
    region: str | None = None
    auth: str = API_KEY
    inside_network: bool = False


def context(reference: ReferenceModel) -> str:
    return f"minibrain.reference_model.{reference.id}"


def refusal(session: Session) -> str | None:
    if offline():
        return OFFLINE
    if load_policy(session)[POLICY]:
        return None
    return LOCKED_OFF if POLICY in locked_sources() else OFF


def require_allowed(session: Session, url: str) -> None:
    found = refusal(session)
    if found is not None:
        raise PolicyError(found)
    try:
        load_policy(session).outbound(url)
    except PolicyError as error:
        raise PolicyError(f"{error}. Add the host under Settings, Security, Allowed hosts") from error


def blocked(session: Session, url: str) -> str | None:
    try:
        require_allowed(session, url)
    except PolicyError as error:
        return str(error)
    return None


def clean_url(provider: str, url: str, region: str | None = None) -> str:
    text = (url or "").strip().rstrip("/") or default_url(provider, region)
    if not text:
        raise ReferenceProblem(
            "an OpenAI-compatible reference model needs its base URL, such as https://llm.internal/v1"
        )
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise ReferenceProblem("the base URL starts with https:// or http:// and names a host")
    if parsed.username or parsed.password:
        raise ReferenceProblem("the base URL cannot carry a user name or password; the key goes in its own field")
    if parsed.query or parsed.fragment:
        raise ReferenceProblem("the base URL takes no query string or fragment")
    return text


def clean_price(label: str, value: float) -> float:
    if not math.isfinite(value) or value < 0:
        raise ReferenceProblem(f"the {label} price is a number of zero or more")
    return float(value)


def clean_region(provider: str, region: str | None) -> str | None:
    if not regional(provider):
        return None
    chosen = (region or "").strip().lower()
    if not chosen:
        raise ReferenceProblem(f"give the AWS region, such as {REGION_EXAMPLE}")
    if not REGION.match(chosen):
        raise ReferenceProblem(f"{chosen} is not an AWS region name, such as {REGION_EXAMPLE}")
    return chosen


def clean_auth(provider: str, auth: str) -> str:
    if auth not in auths_of(provider):
        raise ReferenceProblem(f"{PROVIDER_LABELS[provider]} takes an API key")
    return auth


def clean_inside(provider: str, url: str, inside: bool) -> bool:
    if inside and public_url(provider, url):
        raise ReferenceProblem(PUBLIC.format(label=PROVIDER_LABELS[provider]))
    return inside


def drafted(
    name: str,
    provider: str,
    base_url: str | None,
    model: str,
    input_price: float,
    output_price: float,
    region: str | None = None,
    auth: str = API_KEY,
    inside_network: bool = False,
) -> Draft:
    cleaned = " ".join((name or "").split())
    if not cleaned:
        raise ReferenceProblem("give the reference model a name")
    if len(cleaned) > NAME_LENGTH:
        raise ReferenceProblem(f"keep the name under {NAME_LENGTH} characters")
    if provider not in PROVIDERS:
        raise ReferenceProblem(f"a reference model is one of {', '.join(PROVIDER_LABELS.values())}")
    chosen = (model or "").strip()
    if not chosen or len(chosen) > MODEL_LENGTH or any(character.isspace() for character in chosen):
        raise ReferenceProblem("give the provider's model ID, such as gpt-5-mini, without spaces")
    chosen_region = clean_region(provider, region)
    url = clean_url(provider, base_url or "", chosen_region)
    return Draft(
        name=cleaned,
        provider=provider,
        base_url=url,
        model=chosen,
        input_price=clean_price("input", input_price),
        output_price=clean_price("output", output_price),
        region=chosen_region,
        auth=clean_auth(provider, auth),
        inside_network=clean_inside(provider, url, inside_network),
    )


def draft_of(reference: ReferenceModel) -> Draft:
    return Draft(
        reference.name,
        reference.provider,
        reference.base_url,
        reference.model,
        reference.input_price,
        reference.output_price,
        reference.region,
        reference.auth,
        reference.inside_network,
    )


def given_secret(
    auth: str,
    key: str | None,
    access_key_id: str | None = None,
    secret_access_key: str | None = None,
    session_token: str | None = None,
) -> str | None:
    if auth != ACCESS_KEY:
        return (key or "").strip() or None
    parts = [(value or "").strip() for value in (access_key_id, secret_access_key, session_token)]
    if not any(parts):
        return None
    identity, secret, token = parts
    if not identity or not secret:
        raise ReferenceProblem("give both the access key ID and the secret access key")
    return AwsKeys(identity, secret, token).sealed()


def list_references(session: Session) -> list[ReferenceModel]:
    return list(session.scalars(select(ReferenceModel).order_by(func.lower(ReferenceModel.name))))


def get_reference(session: Session, reference_id: int) -> ReferenceModel:
    found = session.get(ReferenceModel, reference_id)
    if found is None:
        raise NotFoundError(f"no reference model {reference_id}")
    return found


def runs_of(session: Session, reference: ReferenceModel) -> int:
    query = select(func.count(ReferenceRun.id)).where(ReferenceRun.reference_model_id == reference.id)
    return int(session.scalar(query) or 0)


def require_free_name(session: Session, name: str, keep: ReferenceModel | None = None) -> None:
    taken = session.scalar(select(ReferenceModel).where(func.lower(ReferenceModel.name) == name.lower()))
    if taken is not None and taken is not keep:
        raise ConflictError(f"a reference model called {taken.name} already exists")


def key_of(settings: Settings, reference: ReferenceModel) -> str:
    if not reference.secret:
        raise ReferenceProblem(f"{reference.name} has no key saved yet")
    try:
        return unseal(settings, reference.secret, context(reference))
    except VaultError as error:
        raise ReferenceProblem(f"{reference.name}: {error}") from error


def key_problem(settings: Settings, reference: ReferenceModel) -> str | None:
    try:
        key_of(settings, reference)
    except ReferenceProblem as error:
        return str(error)
    return None


def endpoint_of(draft: Draft, key: str) -> Endpoint:
    return Endpoint(
        provider=draft.provider, base_url=draft.base_url, model=draft.model, key=key, region=draft.region or ""
    )


def resolve(session: Session, settings: Settings, reference: ReferenceModel) -> Endpoint:
    require_allowed(session, reference.base_url)
    return endpoint_of(draft_of(reference), key_of(settings, reference))


def described(draft: Draft) -> dict[str, Any]:
    return {
        "name": draft.name,
        "provider": draft.provider,
        "model": draft.model,
        "address": draft.base_url,
        "input_price": draft.input_price,
        "output_price": draft.output_price,
        "region": draft.region,
        "auth": draft.auth,
        "inside_network": draft.inside_network,
    }


def audit(session: Session, actor: str, action: str, reference: ReferenceModel, **detail: Any) -> None:
    facts = described(draft_of(reference)) | detail
    session.add(AuditEvent(actor=actor, action=action, target=f"reference_model:{reference.id}", detail=facts))


def apply(reference: ReferenceModel, draft: Draft) -> None:
    reference.name = draft.name
    reference.provider = draft.provider
    reference.base_url = draft.base_url
    reference.model = draft.model
    reference.input_price = draft.input_price
    reference.output_price = draft.output_price
    reference.region = draft.region
    reference.auth = draft.auth
    reference.inside_network = draft.inside_network


def create_reference(session: Session, settings: Settings, draft: Draft, key: str | None, actor: str) -> ReferenceModel:
    require_free_name(session, draft.name)
    require_allowed(session, draft.base_url)
    if not (key or "").strip():
        raise ReferenceProblem(f"give {WANTED[draft.auth]}")
    reference = ReferenceModel(name=draft.name, provider=draft.provider, base_url=draft.base_url, model=draft.model)
    apply(reference, draft)
    session.add(reference)
    session.flush()
    reference.secret = seal(settings, (key or "").strip(), context(reference))
    audit(session, actor, "reference_model.create", reference)
    return reference


def moved(saved: Draft, draft: Draft) -> bool:
    return saved.provider != draft.provider or saved.base_url != draft.base_url


def require_same_key(saved: Draft, draft: Draft) -> None:
    if moved(saved, draft):
        raise ReferenceProblem(SAVED_ADDRESS.format(saved=saved.base_url, draft=draft.base_url))
    if saved.auth != draft.auth:
        raise ReferenceProblem(SAVED_AUTH.format(saved=AUTH_LABELS[saved.auth], draft=WANTED[draft.auth]))


def update_reference(
    session: Session, settings: Settings, reference: ReferenceModel, draft: Draft, key: str | None, actor: str
) -> ReferenceModel:
    require_free_name(session, draft.name, reference)
    require_allowed(session, draft.base_url)
    saved = draft_of(reference)
    replaced = bool((key or "").strip())
    if not replaced:
        require_same_key(saved, draft)
    before, after = described(saved), described(draft)
    changed = sorted(name for name in after if before[name] != after[name])
    apply(reference, draft)
    if replaced:
        reference.secret = seal(settings, (key or "").strip(), context(reference))
    reference.updated_at = now()
    audit(session, actor, "reference_model.update", reference, changed=changed, key="replaced" if replaced else "kept")
    return reference


def delete_reference(session: Session, reference: ReferenceModel, actor: str) -> None:
    query = select(UpstreamRoute.name).where(UpstreamRoute.reference_model_id == reference.id)
    routes = list(session.scalars(query.order_by(UpstreamRoute.name)))
    if routes:
        raise ConflictError(
            f"the upstream routes {', '.join(routes)} forward to {reference.name}; "
            "point them at another reference model or delete them first"
        )
    audit(session, actor, "reference_model.delete", reference, runs=runs_of(session, reference))
    session.delete(reference)


def draft_endpoint(
    session: Session, settings: Settings, draft: Draft, key: str | None, saved_id: int | None
) -> Endpoint:
    require_allowed(session, draft.base_url)
    given = (key or "").strip()
    if given:
        return endpoint_of(draft, given)
    if saved_id is None:
        raise ReferenceProblem(f"give {WANTED[draft.auth]} to test with")
    saved = get_reference(session, saved_id)
    require_same_key(draft_of(saved), draft)
    return endpoint_of(draft, key_of(settings, saved))


def reference_label(reference: ReferenceModel) -> str:
    return f"Reference model {reference.name} ({provider_label(reference.provider)})"


def reference_destinations(session: Session) -> list[tuple[ReferenceModel, bool]]:
    return [(reference, blocked(session, reference.base_url) is None) for reference in list_references(session)]
