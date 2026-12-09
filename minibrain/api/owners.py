from typing import Any

from sqlalchemy import ColumnElement, and_, case, exists, false, func, literal, or_, select
from sqlalchemy.orm import aliased

from minibrain.registry.models import BaseModel, Model, RequestLog

DELETED = "deleted:"


def split_token(token: str) -> tuple[str, bool]:
    return (token.removeprefix(DELETED), True) if token.startswith(DELETED) else (token, False)


def custom_owned(slug: Any, model_id: Any, token: str) -> ColumnElement[bool]:
    key, deleted = split_token(token)
    if deleted:
        return and_(slug == key, model_id.is_(None))
    return and_(slug == key, or_(model_id.is_not(None), ~exists().where(Model.slug == key)))


def custom_token(slug: Any, model_id: Any) -> ColumnElement[Any]:
    held = and_(model_id.is_(None), slug.in_(select(Model.slug)))
    return case((held, literal(DELETED) + slug), else_=slug)


def base_added(key: Any) -> Any:
    return select(BaseModel.created_at).where(BaseModel.id == key).scalar_subquery()


def named_by(model: Any) -> ColumnElement[bool]:
    unowned = and_(RequestLog.model_slug.is_(None), RequestLog.upstream_route_id.is_(None))
    return and_(unowned, model.slug == RequestLog.model, model.created_at <= RequestLog.at)


def named_slug() -> ColumnElement[Any]:
    model = aliased(Model)
    return select(model.slug).where(named_by(model)).scalar_subquery()


def named_model() -> ColumnElement[bool]:
    return exists().where(named_by(aliased(Model)))


def log_custom_owned(token: str) -> ColumnElement[bool]:
    key, deleted = split_token(token)
    held = custom_owned(RequestLog.model_slug, RequestLog.model_id, token)
    return held if deleted else or_(held, and_(RequestLog.model == key, named_model()))


def base_owned(token: str) -> ColumnElement[bool]:
    key, deleted = split_token(token)
    served = and_(RequestLog.model_slug.is_(None), RequestLog.model == key, ~named_model())
    added = base_added(key)
    if deleted:
        return and_(served, RequestLog.at < added)
    return and_(served, or_(added.is_(None), RequestLog.at >= added))


def base_token() -> ColumnElement[Any]:
    earlier = RequestLog.at < base_added(RequestLog.model)
    return case(
        (RequestLog.model_slug.is_not(None), None),
        (named_model(), None),
        (earlier, literal(DELETED) + RequestLog.model),
        else_=RequestLog.model,
    )


def log_owned(tokens: list[str]) -> ColumnElement[bool]:
    chosen = [or_(log_custom_owned(token), base_owned(token)) for token in tokens]
    return or_(*chosen) if chosen else false()


def log_custom_token() -> ColumnElement[Any]:
    return func.coalesce(custom_token(RequestLog.model_slug, RequestLog.model_id), named_slug())
