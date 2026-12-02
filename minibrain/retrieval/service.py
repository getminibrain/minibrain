import logging
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any, Protocol

from sqlalchemy.orm import Session, sessionmaker

from minibrain.registry.models import BaseModel, Model, Retrieval
from minibrain.retrieval.embedders import UNKNOWN_SIMILARITY, Embedders, recipe_of, shared
from minibrain.retrieval.index import SNAPSHOTS, Snapshots, embedder_spec, index_of
from minibrain.retrieval.search import Access, Hit, Passage
from minibrain.settings import Settings
from minibrain.tasks.sources import Source, fitted

log = logging.getLogger("minibrain.retrieval")

WIDER = 3


@dataclass(frozen=True)
class Plan:
    model_id: int
    generation: int
    mode: str
    top_k: int
    context_tokens: int
    embedder: str
    min_similarity: float = UNKNOWN_SIMILARITY

    @property
    def required(self) -> bool:
        return self.mode == Retrieval.REQUIRED

    def as_dict(self) -> dict[str, Any]:
        return {
            "model_id": self.model_id,
            "generation": self.generation,
            "mode": self.mode,
            "top_k": self.top_k,
            "context_tokens": self.context_tokens,
            "embedder": self.embedder,
            "min_similarity": self.min_similarity,
        }

    @staticmethod
    def from_dict(data: dict[str, Any]) -> "Plan":
        return Plan(
            model_id=int(data["model_id"]),
            generation=int(data["generation"]),
            mode=str(data["mode"]),
            top_k=int(data["top_k"]),
            context_tokens=int(data["context_tokens"]),
            embedder=str(data["embedder"]),
            min_similarity=float(data.get("min_similarity", UNKNOWN_SIMILARITY)),
        )


def model_plan(session: Session, model: Model) -> Plan | None:
    index = index_of(session, model)
    if index is None or index.retrieval == Retrieval.OFF:
        return None
    base = session.get(BaseModel, index.embedder)
    recipe = recipe_of(base.repo if base is not None else None)
    threshold = recipe.min_similarity if recipe is not None else UNKNOWN_SIMILARITY
    return Plan(
        index.model_id, index.generation, index.retrieval, index.top_k, index.context_tokens, index.embedder, threshold
    )


def source_of(hit: Hit) -> Source:
    passage = hit.passage
    return Source(0, passage.title, passage.location, passage.chunk, passage.text, hit.score, passage.page)


def grounded(plan: Plan, hits: Sequence[Hit]) -> list[Source]:
    usable = [hit for hit in hits if hit.relevant(plan.min_similarity)] if plan.required else list(hits)
    return fitted([source_of(hit) for hit in usable], plan.context_tokens, plan.top_k)


class Retriever(Protocol):
    def search(self, plan: Plan, query: str, access: Access) -> list[Hit]: ...


def search_with(
    session: Session,
    settings: Settings,
    plan: Plan,
    queries: Sequence[str],
    access: Access,
    embedders: Embedders | None = None,
    snapshots: Snapshots = SNAPSHOTS,
) -> list[list[Hit]]:
    spec = embedder_spec(session, settings, plan.embedder)
    snapshot = snapshots.get(session, plan.model_id, plan.generation)
    asked = [query.strip() for query in queries]
    if not len(snapshot) or not any(asked):
        return [[] for _ in queries]
    vectors = (embedders or shared()).get(spec).queries([query or " " for query in asked])
    return [
        snapshot.search(vector, query, access, plan.top_k * WIDER) if query else []
        for vector, query in zip(vectors, asked, strict=True)
    ]


def sources_with(
    session: Session, settings: Settings, plan: Plan, queries: Sequence[str], access: Access
) -> list[list[Source]]:
    return [grounded(plan, hits) for hits in search_with(session, settings, plan, queries, access)]


class LocalRetriever:
    def __init__(self, sessions: sessionmaker[Session], settings: Settings) -> None:
        self.sessions = sessions
        self.settings = settings

    def search(self, plan: Plan, query: str, access: Access) -> list[Hit]:
        with self.sessions() as session:
            return search_with(session, self.settings, plan, [query], access)[0]


Fetch = Callable[[dict[str, Any]], list[dict[str, Any]]]


def hit_dict(hit: Hit) -> dict[str, Any]:
    passage = hit.passage
    return {
        "chunk": passage.chunk,
        "document": passage.document,
        "title": passage.title,
        "location": passage.location,
        "labels": list(passage.labels),
        "position": passage.position,
        "page": passage.page,
        "text": passage.text,
        "score": hit.score,
        "similarity": hit.similarity,
        "lexical": hit.lexical,
    }


def page_of(value: Any) -> int | None:
    return int(value) if isinstance(value, int) and not isinstance(value, bool) else None


def hit_of(data: dict[str, Any]) -> Hit:
    passage = Passage(
        int(data["chunk"]),
        int(data["document"]),
        str(data["title"]),
        str(data["location"]),
        tuple(data.get("labels") or ()),
        int(data.get("position") or 0),
        str(data["text"]),
        page_of(data.get("page")),
    )
    return Hit(passage, float(data["score"]), float(data["similarity"]), float(data["lexical"]))


def access_dict(access: Access) -> dict[str, Any]:
    return {"everything": access.everything, "labels": sorted(access.labels)}


def access_of(data: dict[str, Any]) -> Access:
    return Access(bool(data.get("everything")), frozenset(str(label) for label in data.get("labels") or ()))


class RemoteRetriever:
    def __init__(self, fetch: Fetch) -> None:
        self.fetch = fetch

    def search(self, plan: Plan, query: str, access: Access) -> list[Hit]:
        body = {"plan": plan.as_dict(), "query": query, "access": access_dict(access)}
        return [hit_of(item) for item in self.fetch(body)]
