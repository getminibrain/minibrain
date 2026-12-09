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


def lengths(pattern: str, low: int, high: int) -> tuple[re.Pattern[str], ...]:
    return tuple(re.compile(pattern.replace("{n}", f"{{{n}}}")) for n in range(high, low - 1, -1))


def ranged(pattern: str, low: int, high: int) -> re.Pattern[str]:
    return re.compile(pattern.replace("{n}", f"{{{low},{high}}}"))


EMAIL = re.compile(r"[A-Za-z0-9._%+-]+(?:'[A-Za-z0-9._%+-]+)*@[A-Za-z0-9-]+(?:\.[A-Za-z0-9-]+)*\.[A-Za-z]{2,}")
PHONE = re.compile(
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
COMPACT_PHONE = re.compile(rf"{COMPACT_LEAD}(?:0[1-9]\d{{8,9}}|01[5-7]\d{{9}}){COMPACT_END}")
BARE_PHONE = re.compile(rf"{COMPACT_LEAD}(?:00[1-9]\d{{9,12}}|{NANP}){COMPACT_END}")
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
STREET_EN = re.compile(
    rf"{HOUSE}{NOT_A_NAME}(?:{STREET_WORD} ){{1,3}}(?:{STREET_TYPES})\b\.?(?: (?:NE|NW|SE|SW|N|S|E|W)\b)?"
)
FRENCH_NAME = r"[A-ZÉÈ][\w-]*(?:['\u2019][\w-]+)*"
STREET_FR = re.compile(
    rf"(?<![\w.,-])\d{{1,4}}(?: ?(?:bis|ter))?,? (?i:{FRENCH_TYPES}) "
    r"(?:(?:de la|de l['\u2019]|des|du|de|d['\u2019]|la|le|l['\u2019]) ?)?"
    rf"{FRENCH_NAME}(?: {FRENCH_NAME}){{0,3}}"
)
HOUSE_NUMBER_DE = r"\d{1,4}(?: ?[a-z](?![\w-]))?(?![\w-])"
STREET_DE = re.compile(rf"(?<![\w-])[A-ZÄÖÜ][a-zäöüß]+(?:-[A-ZÄÖÜ][a-zäöüß]+)*(?:{GERMAN_SUFFIXES}) {HOUSE_NUMBER_DE}")
STREET_DE_WORDS = re.compile(rf"(?<![\w-])[A-ZÄÖÜ][a-zäöüß]+ (?:{GERMAN_WORDS}) {HOUSE_NUMBER_DE}")
UK_POSTCODE = re.compile(r"(?<![\w-])(?:[A-PR-UWYZ][A-HK-Y]?\d[A-Z\d]?) ?\d[ABD-HJLNP-UW-Z]{2}(?![\w-])")
CA_POSTCODE = re.compile(r"(?<![\w-])[ABCEGHJ-NPRSTVXY]\d[ABCEGHJ-NPRSTV-Z] ?\d[ABCEGHJ-NPRSTV-Z]\d(?![\w-])")
US_STATES = (
    "AL AK AZ AR CA CO CT DE DC FL GA HI ID IL IN IA KS KY LA ME MD MA MI MN MS MO MT NE NV NH NJ NM NY NC ND "
    "OH OK OR PA PR RI SC SD TN TX UT VT VA WA WV WI WY"
)
US_STATE_BEFORE = re.compile(rf"\b(?:{'|'.join(US_STATES.split())}),? $")
ZIP = re.compile(r"(?<![\w-])\d{5}(?:-\d{4})?(?![\w-])")
AFTER_STREET = re.compile(
    rf"(?:(?<={CLAIMED}, )|(?<={CLAIMED} )|(?<={CLAIMED}\n)|(?<={CLAIMED},\n))"
    r"(?:\d{4} ?[A-Z]{2}|\d{4,5})(?![\w-])"
)


def after_state(text: str, start: int) -> bool:
    return US_STATE_BEFORE.search(text[max(0, start - 6) : start]) is not None


@dataclass(frozen=True)
class Detector:
    name: str
    search: re.Pattern[str]
    valid: Callable[[str], bool]
    shorter: tuple[re.Pattern[str], ...] = ()
    fits: Callable[[str, int], bool] = anywhere

    def candidates(self, text: str, hit: re.Match[str]) -> Iterator[re.Match[str]]:
        tried = (pattern.match(text, hit.start()) for pattern in self.shorter) if self.shorter else iter((hit,))
        return (
            found
            for found in tried
            if found is not None and self.valid(found.group()) and self.fits(text, found.start())
        )

    def resume(self, hit: re.Match[str]) -> int:
        return hit.start() + 1 if self.shorter else hit.end()


DETECTORS = (
    Detector("email address", EMAIL, bool),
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
