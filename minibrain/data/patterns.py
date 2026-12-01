import re
from collections.abc import Callable, Iterator
from dataclasses import dataclass


def luhn(digits: str) -> bool:
    total = 0
    for index, char in enumerate(reversed(digits)):
        value = int(char)
        if index % 2:
            value = value * 2 - 9 if value > 4 else value * 2
        total += value
    return total % 10 == 0


IBAN_COUNTRIES = (
    "AD24 AE23 AL28 AT20 AZ28 BA20 BE16 BG22 BH22 BI27 BR29 BY28 CH21 CR22 CY28 CZ24 DE22 DJ27 DK18 DO28 "
    "EE20 EG29 ES24 FI18 FK18 FO18 FR27 GB22 GE22 GI23 GL18 GR27 GT28 HR21 HU28 IE22 IL23 IQ23 IS26 IT27 "
    "JO30 KW30 KZ20 LB28 LC32 LI21 LT20 LU20 LV21 LY25 MC27 MD24 ME22 MK19 MN20 MR27 MT31 MU30 NI28 NL18 "
    "NO15 OM23 PK24 PL28 PS29 PT25 QA29 RO24 RS22 RU33 SA24 SC31 SD18 SE24 SI19 SK24 SM27 SO23 ST25 SV28 "
    "TL23 TN24 TR26 UA29 VA22 VG24 XK20 YE30"
)
IBAN_LENGTHS = {entry[:2]: int(entry[2:]) for entry in IBAN_COUNTRIES.split()}


def iban_valid(text: str) -> bool:
    compact = text.replace(" ", "")
    if not 15 <= len(compact) <= 34:
        return False
    moved = compact[4:] + compact[:4]
    number = "".join(str(int(char, 36)) for char in moved)
    return int(number) % 97 == 1


def lower_iban_valid(text: str) -> bool:
    compact = text.replace(" ", "").upper()
    return IBAN_LENGTHS.get(compact[:2]) == len(compact) and iban_valid(compact)


def is_card(found: str) -> bool:
    digits = re.sub(r"\D", "", found)
    return 13 <= len(digits) <= 19 and luhn(digits)


def is_phone(found: str) -> bool:
    digits = re.sub(r"\D", "", found)
    plus = found.startswith("+")
    if not (8 if plus else 10) <= len(digits) <= 15 or IPV4.fullmatch(found):
        return False
    if plus or "(" in found:
        return True
    groups = len(DIGIT_RUN.findall(found))
    return not is_card(found) and (groups >= 3 or (groups == 2 and digits.startswith("0")))


def is_compact_phone(found: str) -> bool:
    return len(set(found)) > 2


def lengths(pattern: str, low: int, high: int) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern.replace("{n}", f"{{{n}}}")) for n in range(high, low - 1, -1))


def ranged(pattern: str, low: int, high: int) -> re.Pattern[str]:
    return re.compile(pattern.replace("{n}", f"{{{low},{high}}}"))


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+(?:'[A-Za-z0-9._%+-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(
    r"(?<![\w+])"
    r"(?:\+\d{8,15}|(?:\+\d{1,3}[ .-]?|(?=\()|(?<!\d[ .-]))(?:\(\d{1,5}\)[ .-]?)?\d{1,6}(?:[ .-]\d{1,6}){0,6})"
    r"(?!\w)(?![ .-]\d)"
)
COMPACT_PHONE = re.compile(r"(?<![\w+/])(?<![\w.,][.,-])(?:0[1-9]\d{8,9}|01[5-7]\d{9})(?!\w)(?![.,]\d)")
CLAIMED = "\x00"
IPV4 = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
DIGIT_RUN = re.compile(r"\d+")
CARD = r"(?<!\d)\d(?:[ -]?\d){n}(?!\d)"
IBAN = r"\b[A-Z]{2}\d{2}(?: ?[A-Z0-9]){n}\b"
LOWER_IBAN = r"\b[a-z]{2}\d{2}(?: ?[a-z0-9]){n}\b"
CARD_DIGITS = (12, 18)
IBAN_CHARACTERS = (11, 30)


@dataclass(frozen=True)
class Detector:
    name: str
    search: re.Pattern[str]
    valid: Callable[[str], bool]
    shorter: tuple[re.Pattern[str], ...] = ()

    def candidates(self, text: str, hit: re.Match[str]) -> Iterator[re.Match[str]]:
        tried = (pattern.match(text, hit.start()) for pattern in self.shorter) if self.shorter else iter((hit,))
        return (found for found in tried if found is not None and self.valid(found.group()))

    def resume(self, hit: re.Match[str]) -> int:
        return hit.start() + 1 if self.shorter else hit.end()


DETECTORS = (
    Detector("email address", EMAIL, bool),
    Detector("IBAN", ranged(IBAN, *IBAN_CHARACTERS), iban_valid, lengths(IBAN, *IBAN_CHARACTERS)),
    Detector("IBAN", ranged(LOWER_IBAN, *IBAN_CHARACTERS), lower_iban_valid, lengths(LOWER_IBAN, *IBAN_CHARACTERS)),
    Detector("card number", ranged(CARD, *CARD_DIGITS), is_card, lengths(CARD, *CARD_DIGITS)),
    Detector("phone number", COMPACT_PHONE, is_compact_phone),
    Detector("phone number", PHONE, is_phone),
)

Found = list[tuple[str, re.Match[str]]]


def overlapping(match: re.Match[str], found: Found) -> bool:
    return any(match.start() < other.end() and other.start() < match.end() for _, other in found)


def claimed(text: str, match: re.Match[str]) -> str:
    return text[: match.start()] + CLAIMED * (match.end() - match.start()) + text[match.end() :]


def matches(text: str) -> Found:
    found: Found = []
    for detector in DETECTORS:
        position = 0
        while (hit := detector.search.search(text, position)) is not None:
            chosen = next((one for one in detector.candidates(text, hit) if not overlapping(one, found)), None)
            if chosen is None:
                position = detector.resume(hit)
                continue
            found.append((detector.name, chosen))
            text = claimed(text, chosen)
            position = chosen.end()
    return found


def masked(text: str, found: Found) -> str:
    for name, match in sorted(found, key=lambda item: item[1].start(), reverse=True):
        text = f"{text[: match.start()]}[{name}]{text[match.end() :]}"
    return text


def has_personal_data(text: str) -> bool:
    return bool(matches(text))


def personal_data_masked(text: str) -> str:
    return masked(text, matches(text))
