from collections.abc import Iterable


def agree(count: int, one: str, many: str) -> str:
    return one if count == 1 else many


def plural(count: int, noun: str, many: str | None = None) -> str:
    return f"{count:,} {agree(count, noun, many or noun + 's')}"


def listed(items: Iterable[str], joiner: str = "and") -> str:
    found = list(items)
    if len(found) <= 1:
        return "".join(found)
    return f"{', '.join(found[:-1])} {joiner} {found[-1]}"
