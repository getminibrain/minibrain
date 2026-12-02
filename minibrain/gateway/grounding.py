import logging
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

from fastapi import HTTPException

from minibrain.gateway.config import Grant, Route
from minibrain.retrieval.search import Access
from minibrain.retrieval.service import Plan, Retriever, grounded
from minibrain.tasks.sources import Source, cited, passages_in

log = logging.getLogger("minibrain.gateway")

NOT_COVERED = "The documents I can search do not answer this."


@dataclass(frozen=True)
class Grounding:
    sources: tuple[Source, ...]
    covered: bool = True
    given: bool = False

    def citations(self, text: str) -> list[dict[str, Any]]:
        used = set(cited(text, len(self.sources)))
        return [
            {
                "index": source.number,
                "document": source.document,
                "title": source.title,
                "page": source.page,
                "chunk": source.chunk,
                "score": source.score,
                "cited": source.number in used,
                "text": source.text,
            }
            for source in self.sources
        ]


def key_access(grant: Grant) -> Access:
    return Access(grant.all_documents, frozenset(grant.document_labels))


def question_of(conversation: Sequence[dict[str, Any]]) -> str:
    asked = [str(message.get("content") or "") for message in conversation if message.get("role") == "user"]
    found = [text for text in asked if text.strip()]
    return found[-1] if found else ""


def given_passages(route: Route, conversation: Sequence[dict[str, Any]]) -> tuple[Source, ...]:
    if route.kind == "base" or not route.prompting:
        return ()
    return passages_in(question_of(conversation))[1]


def ground(
    retriever: Retriever, route: Route, conversation: Sequence[dict[str, Any]], access: Access
) -> Grounding | None:
    given = given_passages(route, conversation)
    if given:
        return Grounding(given, given=True)
    if not route.retrieval:
        return None
    plan = Plan.from_dict(route.retrieval)
    try:
        hits = retriever.search(plan, question_of(conversation), access)
    except Exception as error:
        if plan.required:
            detail = f"the index of {route.slug} cannot be searched right now: {error}"
            raise HTTPException(status_code=503, detail=detail, headers={"Retry-After": "10"}) from error
        log.warning("answering %s without its index: %s", route.slug, error)
        return Grounding(())
    sources = tuple(grounded(plan, hits))
    return Grounding(sources, covered=bool(sources) or not plan.required)
