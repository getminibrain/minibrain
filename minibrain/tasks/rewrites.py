import statistics
from collections.abc import Sequence

from minibrain.tasks.graders import token_f1

MIN_PAIRS = 10
OVERLAP = 0.4
COPIED_SHARE = 0.5
BASIS = "the answers rewrite their inputs"


def rewrites_inputs(pairs: Sequence[tuple[str, str]]) -> bool:
    found = [(text.strip(), answer.strip()) for text, answer in pairs if text.strip() and answer.strip()]
    if len(found) < MIN_PAIRS:
        return False
    copied = sum(1 for text, answer in found if text == answer)
    overlap = statistics.median(token_f1(answer, text) for text, answer in found)
    return overlap >= OVERLAP and copied < COPIED_SHARE * len(found)
