from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field, StringConstraints

from minibrain.api.access import viewer
from minibrain.api.deps import SessionDep
from minibrain.auth.identity import current_person
from minibrain.policy import load as load_policy
from minibrain.product_feedback import CONTACT_EMAIL, DISCUSSIONS, MAX_ROLE, MAX_TEXT, Send, payload, post, reach
from minibrain.registry.service import ConflictError

router = APIRouter(prefix="/api/product-feedback")

FeedbackKind = Literal["feature", "problem"]
NOT_SENT = f"The message could not be sent. Write to {CONTACT_EMAIL} instead, or try again later."


class ProductFeedbackInfo(BaseModel):
    can_send: bool = Field(description="Whether the network policy lets the coordinator send it.")
    reason: str | None = Field(description="Why it cannot be sent from here, when it cannot.")
    destination: str
    email: str | None = Field(description="Your email, offered for a reply; it is sent only when you tick it.")
    contact_email: str
    discussions: str


class ProductFeedbackRequest(BaseModel):
    kind: FeedbackKind = Field(description="A feature request or a problem report.")
    text: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_TEXT)] = Field(
        description="What you are trying to do."
    )
    reply: bool = Field(default=False, description="Send your email so we can reply; off unless ticked.")
    role: Annotated[str, StringConstraints(strip_whitespace=True, max_length=MAX_ROLE)] | None = Field(
        default=None, description="Your role or company, if you want to say."
    )


def sender() -> Send:
    return post


SendDep = Annotated[Send, Depends(sender)]


def own_email() -> str | None:
    person = current_person()
    return person.email if person is not None and person.email else None


@router.get("", dependencies=[Depends(viewer)], summary="Read where feature requests and problem reports go")
def product_feedback_info(session: SessionDep) -> ProductFeedbackInfo:
    found = reach(load_policy(session))
    return ProductFeedbackInfo(
        can_send=found.allowed,
        reason=found.reason,
        destination=found.destination,
        email=own_email(),
        contact_email=CONTACT_EMAIL,
        discussions=DISCUSSIONS,
    )


@router.post(
    "",
    status_code=204,
    dependencies=[Depends(viewer)],
    summary="Send a feature request or a problem report",
    description="The coordinator sends exactly the typed fields and the minibrain version to the minibrain "
    "team over HTTPS: "
    "your email only when `reply` is true. Refused with 409, sending nothing, when the network policy does not "
    "allow the destination.",
)
def send_product_feedback(body: ProductFeedbackRequest, session: SessionDep, send: SendDep) -> None:
    found = reach(load_policy(session))
    if not found.allowed:
        raise ConflictError(f"{found.reason}. Write to {CONTACT_EMAIL} instead.")
    email = own_email() if body.reply else None
    if not send(found.destination, payload(body.kind, body.text, body.role or None, email)):
        raise HTTPException(status_code=502, detail=NOT_SENT)
