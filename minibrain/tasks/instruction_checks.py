import json
import re
from collections import Counter
from collections.abc import Callable, Mapping
from typing import Any

LESS_THAN = "less than"
WORD = re.compile(r"\w+")
TOKEN = re.compile(r"\w+|[^\w\s]")
SENTENCE_END = re.compile(r"(?<=[.!?])[\"')\]]*\s+(?=\S)")
YES_NO_MAYBE = ("My answer is yes.", "My answer is no.", "My answer is maybe.")
FIRST_WORD_STOPS = frozenset(".,?!'\"")
JSON_FENCES = ("```json", "```Json", "```JSON", "```")

Check = Callable[[str, Mapping[str, Any]], bool]


def compared(actual: int, relation: str | None, wanted: int) -> bool:
    return actual < wanted if relation == LESS_THAN else actual >= wanted


def no_comma(text: str, _kwargs: Mapping[str, Any]) -> bool:
    return "," not in text


def number_words(text: str, kwargs: Mapping[str, Any]) -> bool:
    return compared(len(WORD.findall(text)), kwargs.get("relation"), int(kwargs["num_words"]))


def sentences(text: str) -> int:
    body = text.strip()
    return len([part for part in SENTENCE_END.split(body) if part.strip()]) if body else 0


def number_sentences(text: str, kwargs: Mapping[str, Any]) -> bool:
    return compared(sentences(text), kwargs.get("relation"), int(kwargs["num_sentences"]))


def forbidden_words(text: str, kwargs: Mapping[str, Any]) -> bool:
    return not any(
        re.search(r"\b" + re.escape(word) + r"\b", text, flags=re.IGNORECASE) for word in kwargs["forbidden_words"]
    )


def highlighted_sections(text: str, kwargs: Mapping[str, Any]) -> bool:
    single = [item for item in re.findall(r"\*[^\n\*]*\*", text) if item.strip("*").strip()]
    double = [
        item for item in re.findall(r"\*\*[^\n\*]*\*\*", text) if item.removeprefix("**").removesuffix("**").strip()
    ]
    return len(single) + len(double) >= int(kwargs["num_highlights"])


def keyword_frequency(text: str, kwargs: Mapping[str, Any]) -> bool:
    found = len(re.findall(re.escape(str(kwargs["keyword"])), text, flags=re.IGNORECASE))
    return compared(found, kwargs.get("relation"), int(kwargs["frequency"]))


def repeat_prompt(text: str, kwargs: Mapping[str, Any]) -> bool:
    return text.strip().lower().startswith(str(kwargs["prompt_to_repeat"]).strip().lower())


def quotation(text: str, _kwargs: Mapping[str, Any]) -> bool:
    body = text.strip()
    return len(body) > 1 and body[0] == '"' and body[-1] == '"'


def lowercase(text: str, _kwargs: Mapping[str, Any]) -> bool:
    return text.islower()


def capitals(text: str, _kwargs: Mapping[str, Any]) -> bool:
    return text.isupper()


def keywords_exist(text: str, kwargs: Mapping[str, Any]) -> bool:
    return all(re.search(re.escape(word), text, flags=re.IGNORECASE) for word in kwargs["keywords"])


def title(text: str, _kwargs: Mapping[str, Any]) -> bool:
    return any(item.lstrip("<").rstrip(">").strip() for item in re.findall(r"<<[^\n]+>>", text))


def letter_frequency(text: str, kwargs: Mapping[str, Any]) -> bool:
    letter = str(kwargs["letter"]).lower()
    found = Counter(text.lower())[letter]
    return compared(found, kwargs.get("let_relation"), int(kwargs["let_frequency"]))


def bullet_lists(text: str, kwargs: Mapping[str, Any]) -> bool:
    stars = re.findall(r"^\s*\*[^\*].*$", text, flags=re.MULTILINE)
    dashes = re.findall(r"^\s*-.*$", text, flags=re.MULTILINE)
    return len(stars) + len(dashes) == int(kwargs["num_bullets"])


def placeholders(text: str, kwargs: Mapping[str, Any]) -> bool:
    return len(re.findall(r"\[.*?\]", text)) >= int(kwargs["num_placeholders"])


def paragraphs(text: str, kwargs: Mapping[str, Any]) -> bool:
    parts = re.split(r"\s?\*\*\*\s?", text)
    found = len(parts)
    for index, part in enumerate(parts):
        if part.strip():
            continue
        if index not in (0, len(parts) - 1):
            return False
        found -= 1
    return found == int(kwargs["num_paragraphs"])


def end_phrase(text: str, kwargs: Mapping[str, Any]) -> bool:
    return text.strip().strip('"').lower().endswith(str(kwargs["end_phrase"]).strip().lower())


def postscript(text: str, kwargs: Mapping[str, Any]) -> bool:
    marker = str(kwargs["postscript_marker"])
    if marker == "P.P.S":
        pattern = r"\s*p\.\s?p\.\s?s.*$"
    elif marker == "P.S.":
        pattern = r"\s*p\.\s?s\..*$"
    else:
        pattern = r"\s*" + re.escape(marker.lower()) + r".*$"
    return bool(re.findall(pattern, text.lower(), flags=re.MULTILINE))


def capital_words(text: str, kwargs: Mapping[str, Any]) -> bool:
    found = sum(word.isupper() for word in TOKEN.findall(text))
    return compared(found, kwargs.get("capital_relation"), int(kwargs["capital_frequency"]))


def two_responses(text: str, _kwargs: Mapping[str, Any]) -> bool:
    parts = text.split("******")
    answered: list[str] = []
    for index, part in enumerate(parts):
        if part.strip():
            answered.append(part)
        elif index not in (0, len(parts) - 1):
            return False
    return len(answered) == 2 and answered[0].strip() != answered[1].strip()


def unfenced(text: str) -> str:
    body = text.strip()
    for fence in JSON_FENCES:
        body = body.removeprefix(fence)
    return body.removesuffix("```").strip()


def json_format(text: str, _kwargs: Mapping[str, Any]) -> bool:
    try:
        json.loads(unfenced(text))
    except ValueError:
        return False
    return True


def sections(text: str, kwargs: Mapping[str, Any]) -> bool:
    splitter = r"\s?" + re.escape(str(kwargs["section_spliter"])) + r"\s?\d+\s?"
    return len(re.split(splitter, text)) - 1 >= int(kwargs["num_sections"])


def first_word_of(paragraph: str) -> str:
    word = paragraph.split()[0].strip().lstrip("'").lstrip('"')
    found = ""
    for letter in word:
        if letter in FIRST_WORD_STOPS:
            break
        found += letter.lower()
    return found


def nth_paragraph_first_word(text: str, kwargs: Mapping[str, Any]) -> bool:
    parts = re.split(r"\n\n", text)
    found = sum(1 for part in parts if part.strip())
    wanted, nth = int(kwargs["num_paragraphs"]), int(kwargs["nth_paragraph"])
    if nth > found:
        return False
    paragraph = parts[nth - 1].strip()
    if not paragraph:
        return False
    return found == wanted and first_word_of(paragraph) == str(kwargs["first_word"]).lower()


def constrained(text: str, _kwargs: Mapping[str, Any]) -> bool:
    body = text.strip()
    return any(option in body for option in YES_NO_MAYBE)


CHECKS: dict[str, Check] = {
    "punctuation:no_comma": no_comma,
    "length_constraints:number_words": number_words,
    "length_constraints:number_sentences": number_sentences,
    "length_constraints:number_paragraphs": paragraphs,
    "length_constraints:nth_paragraph_first_word": nth_paragraph_first_word,
    "keywords:forbidden_words": forbidden_words,
    "keywords:frequency": keyword_frequency,
    "keywords:existence": keywords_exist,
    "keywords:letter_frequency": letter_frequency,
    "detectable_format:number_highlighted_sections": highlighted_sections,
    "detectable_format:title": title,
    "detectable_format:number_bullet_lists": bullet_lists,
    "detectable_format:json_format": json_format,
    "detectable_format:multiple_sections": sections,
    "detectable_format:constrained_response": constrained,
    "detectable_content:number_placeholders": placeholders,
    "detectable_content:postscript": postscript,
    "combination:repeat_prompt": repeat_prompt,
    "combination:two_responses": two_responses,
    "startend:quotation": quotation,
    "startend:end_checker": end_phrase,
    "change_case:english_lowercase": lowercase,
    "change_case:english_capital": capitals,
    "change_case:capital_word_frequency": capital_words,
}


def followed(text: str, check: Mapping[str, Any]) -> bool:
    found = CHECKS.get(str(check.get("id")))
    if found is None:
        raise KeyError(f"no instruction check called {check.get('id')}")
    return found(text, check.get("kwargs") or {})
