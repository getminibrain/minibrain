from collections.abc import Iterator

DATA = "data:"
DONE = "[DONE]"


def sse_events(lines: Iterator[str]) -> Iterator[str]:
    gathered: list[str] = []
    for line in lines:
        if line:
            gathered.append(line)
            continue
        if gathered:
            yield "\n".join(gathered)
            gathered = []
    if gathered:
        yield "\n".join(gathered)


def payload_of(event: str) -> str | None:
    lines = [line[len(DATA) :].strip() for line in event.splitlines() if line.startswith(DATA)]
    return "\n".join(lines) if lines else None
