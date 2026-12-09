import datetime

from fastapi import APIRouter, Depends, HTTPException
from fastapi.responses import FileResponse
from pydantic import BaseModel, Field

from minibrain.api.access import signed_in
from minibrain.changelog import COUNTED, MOST_HIGHLIGHTS, running_release, screenshot_file
from minibrain.changelog import Highlight as ChangelogHighlight
from minibrain.changelog import Screenshot as ChangelogScreenshot
from minibrain.versions import library_version

router = APIRouter(prefix="/api/system/whats-new")
SCREENSHOTS = f"{router.prefix}/screenshots"


class WhatsNewScreenshot(BaseModel):
    light: str = Field(description="Address of the screenshot for light mode.")
    dark: str = Field(description="Address of the screenshot for dark mode.")
    alt: str = Field(description="What the screenshot shows, for screen readers.")


class WhatsNewHighlight(BaseModel):
    title: str | None = Field(description="Its title, or empty for a release written before highlights had titles.")
    text: str = Field(description="One or two sentences on what changed, in Markdown.")
    screenshot: WhatsNewScreenshot | None = Field(description="A screenshot of it, if the changelog has one.")


class WhatsNewSection(BaseModel):
    section: str = Field(description=f"A section of the changelog entry: {', '.join(COUNTED)}.")
    count: int = Field(description="How many changes it lists.")


class WhatsNew(BaseModel):
    version: str | None = Field(description="The minibrain version this install runs.")
    date: datetime.date | None = Field(description="When it was released; empty when its changelog has no entry.")
    summary: str | None = Field(description="The paragraph that opens its changelog entry, in Markdown, if any.")
    highlights: list[WhatsNewHighlight] = Field(
        description=f"Up to {MOST_HIGHLIGHTS} highlights from the changelog that ships with this version."
    )
    sections: list[WhatsNewSection] = Field(description="How many other changes the entry lists, by section.")


def addressed(picture: ChangelogScreenshot | None) -> WhatsNewScreenshot | None:
    if picture is None or screenshot_file(picture.light) is None or screenshot_file(picture.dark) is None:
        return None
    return WhatsNewScreenshot(
        light=f"{SCREENSHOTS}/{picture.light}", dark=f"{SCREENSHOTS}/{picture.dark}", alt=picture.alt
    )


def shown(found: ChangelogHighlight) -> WhatsNewHighlight:
    return WhatsNewHighlight(title=found.title, text=found.text, screenshot=addressed(found.screenshot))


@router.get("", dependencies=[Depends(signed_in)], summary="Read what's new in the version this install runs")
def whats_new() -> WhatsNew:
    version = library_version("minibrain")
    found = running_release(version)
    if found is None:
        return WhatsNew(version=version, date=None, summary=None, highlights=[], sections=[])
    return WhatsNew(
        version=version,
        date=found.date,
        summary=found.summary,
        highlights=[shown(item) for item in found.highlights],
        sections=[WhatsNewSection(section=name, count=count) for name, count in found.counts.items()],
    )


@router.get(
    "/screenshots/{name}",
    dependencies=[Depends(signed_in)],
    response_class=FileResponse,
    summary="Read a screenshot of a highlight in What's new",
)
def whats_new_screenshot(name: str) -> FileResponse:
    found = screenshot_file(name)
    if found is None:
        raise HTTPException(status_code=404, detail="No such screenshot")
    return FileResponse(found, headers={"Cache-Control": "private, max-age=86400"})
