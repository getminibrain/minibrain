import re
import time
from collections.abc import Callable, Iterator
from dataclasses import dataclass

import regex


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
    "EE20 EG29 ES24 FI18 FK18 FO18 FR27 GB22 GE22 GI23 GL18 GR27 GT28 HN28 HR21 HU28 IE22 IL23 IQ23 IS26 "
    "IT27 JO30 KW30 KZ20 LB28 LC32 LI21 LT20 LU20 LV21 LY25 MC27 MD24 ME22 MK19 MN20 MR27 MT31 MU30 NI28 "
    "NL18 NO15 OM23 PK24 PL28 PS29 PT25 QA29 RO24 RS22 RU33 SA24 SC31 SD18 SE24 SI19 SK24 SM27 SO23 ST25 "
    "SV28 TL23 TN24 TR26 UA29 VA22 VG24 XK20 YE30"
)
IBAN_LENGTHS = {entry[:2]: int(entry[2:]) for entry in IBAN_COUNTRIES.split()}
NANP = r"[2-9](?!11)[0-8]\d[2-9](?!11)\d{6}"
NANP_NUMBER = re.compile(NANP)
EXIT_CODE = re.compile(r"00[1-9]")
TRUNK = re.compile(r"0[1-9]")
NANP_EXIT = "001"
LONGEST_GROUP = 6
REFERENCE_WORDS = (
    "order",
    "invoice",
    "inv",
    "ref",
    "reference",
    "ticket",
    "case",
    "account",
    "acct",
    "customer",
    "cust",
    "client",
    "member",
    "policy",
    "claim",
    "booking",
    "confirmation",
    "tracking",
    "shipment",
    "parcel",
    "receipt",
    "transaction",
    "txn",
    "payment",
    "sku",
    "item",
    "article",
    "product",
    "serial",
    "part",
    "batch",
    "lot",
    "po",
    "id",
)
REFERENCE = re.compile(
    rf"(?:\b(?:{'|'.join(REFERENCE_WORDS)})\b\.?(?:\s*(?:number|num|nr|no|id|code)\b\.?)?\s*[#:=]?|#)\s*$",
    re.IGNORECASE,
)
REFERENCE_REACH = 40


def iban_valid(text: str) -> bool:
    compact = text.replace(" ", "").upper()
    if IBAN_LENGTHS.get(compact[:2]) != len(compact):
        return False
    moved = compact[4:] + compact[:4]
    number = "".join(str(int(char, 36)) for char in moved)
    return int(number) % 97 == 1


def digits_in(found: str) -> str:
    return re.sub(r"\D", "", found)


def is_card(found: str) -> bool:
    digits = digits_in(found)
    return 13 <= len(digits) <= 19 and not digits.startswith("0") and luhn(digits)


def is_phone(found: str) -> bool:
    digits = digits_in(found)
    dialled_out = EXIT_CODE.match(found) is not None
    international = dialled_out or found.startswith("+")
    number = digits[2:] if dialled_out else digits
    if not (8 if international else 10) <= len(number) <= 15 or IPV4.fullmatch(found):
        return False
    if international or "(" in found:
        return True
    groups = DIGIT_RUN.findall(found)
    if max(len(group) for group in groups) > LONGEST_GROUP and TRUNK.match(digits) is None:
        return False
    return not is_card(found) and (len(groups) >= 3 or (len(groups) == 2 and digits.startswith("0")))


def is_compact_phone(found: str) -> bool:
    if len(set(found)) <= 2:
        return False
    return not found.startswith(NANP_EXIT) or NANP_NUMBER.fullmatch(found[len(NANP_EXIT) :]) is not None


def anywhere(_text: str, _start: int) -> bool:
    return True


def not_a_reference(text: str, start: int) -> bool:
    return REFERENCE.search(text[max(0, start - REFERENCE_REACH) : start]) is None


def lengths(pattern: str, low: int, high: int) -> tuple[regex.Pattern[str], ...]:
    return tuple(regex.compile(pattern.replace("{n}", f"{{{n}}}")) for n in range(high, low - 1, -1))


def ranged(pattern: str, low: int, high: int) -> regex.Pattern[str]:
    return regex.compile(pattern.replace("{n}", f"{{{low},{high}}}"))


EMAIL_LOCAL_MOST = 64
LOCAL_CHARS = frozenset("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789._%+-")
EMAIL = regex.compile(
    rf"(?=[A-Za-z0-9._%+'-]{{1,{EMAIL_LOCAL_MOST}}}@)"
    r"[A-Za-z0-9._%+-]+(?:'[A-Za-z0-9._%+-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}"
)
PHONE = regex.compile(
    r"(?<![\w+])"
    r"(?:\+\d{8,15}|(?:\+|00)\d{1,3}[ .-]\d{6,13}"
    r"|(?:\+\d{1,3}[ .-]?|00\d{1,3}[ .-]|(?=\()|(?<!\d[ .-])(?!0\.))(?:\(\d{1,5}\)[ .-]?)?\d{1,8}(?:[ .-]\d{1,8}){0,6})"
    r"(?!\w)(?![ .-]\d)(?!:\d)"
)
COMPACT_LEAD = (
    r"(?<![\w+/#])(?<![\w.,][.,-])"
    r"(?<!\+\d[ .-])(?<!\+\d\d[ .-])(?<!\+\d{3}[ .-])(?<!00\d[ .-])(?<!00\d\d[ .-])(?<!00\d{3}[ .-])"
)
COMPACT_END = r"(?!\w)(?![.,]\d)"
COMPACT_PHONE = regex.compile(rf"{COMPACT_LEAD}(?:0[1-9]\d{{8,9}}|01[5-7]\d{{9}}){COMPACT_END}")
BARE_PHONE = regex.compile(rf"{COMPACT_LEAD}(?:00[1-9]\d{{9,12}}|{NANP}){COMPACT_END}")
CLAIMED = "\x00"
IPV4 = re.compile(r"\d{1,3}(?:\.\d{1,3}){3}")
DIGIT_RUN = re.compile(r"\d+")
CARD = r"(?<![\d+])[1-9](?:[ -]?\d){n}(?!\d)"
IBAN = r"\b(?:[A-Z]{2}\d{2}(?: ?[A-Z0-9]){n}|[a-z]{2}\d{2}(?: ?[a-z0-9]){n})\b"
CARD_DIGITS = (12, 18)
IBAN_CHARACTERS = (11, 30)


STREET_TYPES = (
    "Street|St|Road|Rd|Avenue|Ave|Boulevard|Blvd|Lane|Ln|Drive|Dr|Terrace|Crescent|Highway|Hwy|Parkway|Pkwy|Court|Ct"
)
FRENCH_TYPES = "rue|avenue|av\\.|boulevard|bd|place|chemin|allée|impasse|quai|route|cours"
GERMAN_SUFFIXES = "straße|strasse|str\\.|weg|gasse|platz|allee|damm|ufer"
GERMAN_WORDS = "Straße|Strasse|Str\\.|Weg|Platz|Allee"
HOUSE = r"(?<![\w.,-])\d{1,5}[A-Za-z]?(?:-\d{1,5})?,? "
NOT_A_NAME = r"(?!(?:The|A|An|Of|And|In|On|At|To)\b)"
STREET_WORD = r"[A-Z][a-z]*(?:['\u2019][a-z]+)*"
STREET_EN = regex.compile(
    rf"{HOUSE}{NOT_A_NAME}(?:{STREET_WORD} ){{1,3}}(?:{STREET_TYPES})\b\.?(?: (?:NE|NW|SE|SW|N|S|E|W)\b)?"
)
FRENCH_NAME = r"[A-ZÉÈ][\w-]*(?:['\u2019][\w-]+)*"
STREET_FR = regex.compile(
    rf"(?<![\w.,-])\d{{1,4}}(?: ?(?:bis|ter))?,? (?i:{FRENCH_TYPES}) "
    r"(?:(?:de la|de l['\u2019]|des|du|de|d['\u2019]|la|le|l['\u2019]) ?)?"
    rf"{FRENCH_NAME}(?: {FRENCH_NAME}){{0,3}}"
)
HOUSE_NUMBER_DE = r"\d{1,4}(?: ?[a-z](?![\w-]))?(?![\w-])"
STREET_DE = regex.compile(
    rf"(?<![\w-])[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*(?:{GERMAN_SUFFIXES}) {HOUSE_NUMBER_DE}"
)
STREET_DE_WORDS = regex.compile(rf"(?<![\w-])[A-ZÄÖÜ][a-zäöüß]+ (?:{GERMAN_WORDS}) {HOUSE_NUMBER_DE}")
UK_POSTCODE = regex.compile(r"(?<![\w-])(?:[A-PR-UWYZ][A-HK-Y]?\d[A-Z\d]?) ?\d[ABD-HJLNP-UW-Z]{2}(?![\w-])")
CA_POSTCODE = regex.compile(r"(?<![\w-])[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z] ?\d[ABCEGHJ-NPRSTV-Z]\d(?![\w-])")
US_STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
    "OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY"
)
US_STATE_BEFORE = re.compile(rf"\b(?:{'|'.join(US_STATES.split())}),? $")
ZIP = regex.compile(r"(?<![\w-])\d{5}(?:-\d{4})?(?![\w-])")
AFTER_STREET = regex.compile(
    rf"(?:(?<={CLAIMED}, )|(?<={CLAIMED} )|(?<={CLAIMED}\n)|(?<={CLAIMED},\n))"
    r"(?:\d{4} ?[A-Z]{2}|\d{4,5})(?![\w-])"
)


def local_part_start(text: str, start: int, floor: int) -> int:
    position = start
    while position > floor:
        before = text[position - 1]
        if before in LOCAL_CHARS or (before == "'" and position - 2 >= floor and text[position - 2] in LOCAL_CHARS):
            position -= 1
            continue
        break
    return position


def same_start(_text: str, start: int, _floor: int) -> int:
    return start


def after_state(text: str, start: int) -> bool:
    return US_STATE_BEFORE.search(text[max(0, start - 6) : start]) is not None


CELL_SECONDS = 5.0
CONTEXT = 48
SPAN = 512
UNCHECKED = "personal data"


class Unsettled(Exception):
    pass


class Budget:
    def __init__(self, seconds: float) -> None:
        self.deadline = time.monotonic() + seconds

    def left(self) -> float:
        remaining = self.deadline - time.monotonic()
        if remaining <= 0:
            raise TimeoutError
        return remaining


@dataclass(frozen=True)
class Hit:
    start: int
    end: int
    text: str


@dataclass(frozen=True)
class Detector:
    name: str
    search: regex.Pattern[str]
    valid: Callable[[str], bool]
    shorter: tuple[regex.Pattern[str], ...] = ()
    fits: Callable[[str, int], bool] = anywhere
    widen: Callable[[str, int, int], int] = same_start

    def tried(self, text: str, hit: regex.Match[str], budget: Budget) -> Iterator[regex.Match[str] | None]:
        if not self.shorter:
            yield hit
            return
        for pattern in self.shorter:
            yield pattern.match(text, hit.start(), timeout=budget.left(), concurrent=True)

    def candidates(self, text: str, hit: regex.Match[str], budget: Budget) -> Iterator[regex.Match[str]]:
        return (
            found
            for found in self.tried(text, hit, budget)
            if found is not None and self.valid(found.group()) and self.fits(text, found.start())
        )

    def resume(self, hit: regex.Match[str]) -> int:
        return hit.start() + 1 if self.shorter else hit.end()

    def adjacent(self, text: str, found: list[Hit], budget: Budget) -> Hit | None:
        end = found[-1].end
        first = max(0, end - CONTEXT)
        before = list(text[first:end])
        for hit in reversed(found):
            if hit.end <= first:
                break
            before[max(hit.start, first) - first : hit.end - first] = CLAIMED * (hit.end - max(hit.start, first))
        last = min(len(text), end + CONTEXT + SPAN)
        local = "".join(before) + text[end:last]
        floor, offset = len(before), first
        position = floor
        while (
            hit := self.search.search(local, position, timeout=budget.left(), concurrent=True, partial=last < len(text))
        ) is not None:
            if hit.start() >= floor + CONTEXT:
                return None
            if hit.partial:
                raise Unsettled
            chosen = next((one for one in self.candidates(local, hit, budget) if one.start() >= floor), None)
            if chosen is None:
                position = self.resume(hit)
                continue
            if chosen.start() >= floor + CONTEXT:
                return None
            start = self.widen(local, chosen.start(), floor) + offset
            return Hit(start, chosen.end() + offset, text[start : chosen.end() + offset])
        return None

    def hits(self, text: str, budget: Budget) -> tuple[list[Hit], str]:
        found: list[Hit] = []
        view, settled, checked = text, 0, 0
        position = 0
        while True:
            if checked < len(found) and settled < len(found):
                checked = len(found)
                try:
                    near = self.adjacent(text, found, budget)
                except Unsettled:
                    view, settled = claimed(text, found), len(found)
                    near = None
                if near is not None:
                    found.append(near)
                    position = near.end
                    continue
            hit = self.search.search(view, position, timeout=budget.left(), concurrent=True)
            if hit is None:
                return found, claimed(text, found)
            after = found[-1].end if found else 0
            chosen = next((one for one in self.candidates(view, hit, budget) if one.start() >= after), None)
            if chosen is None:
                position = self.resume(hit)
                continue
            start = self.widen(view, chosen.start(), after)
            found.append(Hit(start, chosen.end(), text[start : chosen.end()]))
            position = chosen.end()


DETECTORS = (
    Detector("email address", EMAIL, bool, widen=local_part_start),
    Detector("IBAN", ranged(IBAN, *IBAN_CHARACTERS), iban_valid, lengths(IBAN, *IBAN_CHARACTERS)),
    Detector("card number", ranged(CARD, *CARD_DIGITS), is_card, lengths(CARD, *CARD_DIGITS)),
    Detector("phone number", COMPACT_PHONE, is_compact_phone),
    Detector("phone number", BARE_PHONE, is_compact_phone, fits=not_a_reference),
    Detector("phone number", PHONE, is_phone),
    Detector("street address", STREET_EN, bool),
    Detector("street address", STREET_FR, bool),
    Detector("street address", STREET_DE, bool),
    Detector("street address", STREET_DE_WORDS, bool),
    Detector("postcode", AFTER_STREET, bool),
    Detector("postcode", UK_POSTCODE, bool),
    Detector("postcode", CA_POSTCODE, bool),
    Detector("postcode", ZIP, bool, fits=after_state),
)

Found = list[tuple[str, Hit]]


def claimed(text: str, hits: list[Hit]) -> str:
    pieces: list[str] = []
    position = 0
    for hit in hits:
        pieces += [text[position : hit.start], CLAIMED * (hit.end - hit.start)]
        position = hit.end
    pieces.append(text[position:])
    return "".join(pieces)


def scanned(text: str, budget: Budget) -> Found:
    found: Found = []
    for detector in DETECTORS:
        hits, text = detector.hits(text, budget)
        found += [(detector.name, hit) for hit in hits]
    return found


def matches(text: str) -> Found:
    try:
        return scanned(text, Budget(CELL_SECONDS))
    except TimeoutError:
        return [(UNCHECKED, Hit(0, len(text), text))] if text else []


def masked(text: str, found: Found) -> str:
    pieces: list[str] = []
    position = 0
    for name, hit in sorted(found, key=lambda item: item[1].start):
        if hit.start < position:
            continue
        pieces += [text[position : hit.start], f"[{name}]"]
        position = hit.end
    pieces.append(text[position:])
    return "".join(pieces)


def has_personal_data(text: str) -> bool:
    return bool(matches(text))


def personal_data_masked(text: str) -> str:
    return masked(text, matches(text))
