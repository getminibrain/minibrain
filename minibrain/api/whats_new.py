import datetime

from fastapi import APIRouter, Depends
from pydantic import BaseModel, Field

from minibrain.api.access import signed_in
from minibrain.changelog import MOST_HIGHLIGHTS, running_release
from minibrain.versions import library_version

router = APIRouter(prefix="/api/system/whats-new")


class WhatsNew(BaseModel):
    version: str | None = Field(description="The minibrain version this install runs.")
    date: datetime.date | None = Field(description="When it was released; empty when its changelog has no entry.")
    summary: str | None = Field(description="The paragraph that opens its changelog entry, in Markdown, if any.")
    highlights: list[str] = Field(
        description=f"Up to {MOST_HIGHLIGHTS} changes from the changelog that ships with this version, in Markdown."
    )


@router.get("", dependencies=[Depends(signed_in)], summary="Read what's new in the version this install runs")
def whats_new() -> WhatsNew:
    version = library_version("minibrain")
    found = running_release(version)
    if found is None:
        return WhatsNew(version=version, date=None, summary=None, highlights=[])
    return WhatsNew(version=version, date=found.date, summary=found.summary, highlights=found.highlights)
