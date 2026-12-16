import hashlib
import hmac
import re
import string
from collections.abc import Callable, Collection, Iterator

from minibrain.data.patterns import FRENCH_TYPES, GERMAN_SUFFIXES, GERMAN_WORDS, NANP_EXIT, NANP_NUMBER, luhn

KEY_NAME = "pii_fake_key"
FAKE_DRAWS = 8
FIRST_NAMES = (
    "Alex",
    "Amira",
    "Ben",
    "Carla",
    "Dev",
    "Elena",
    "Femi",
    "Grace",
    "Hugo",
    "Ines",
    "Jonah",
    "Kira",
    "Leo",
    "Maya",
    "Nico",
    "Olga",
    "Priya",
    "Quinn",
    "Rosa",
    "Sami",
    "Tara",
    "Umar",
    "Vera",
    "Wes",
    "Yara",
    "Zane",
)
LAST_NAMES = (
    "Abbott",
    "Brennan",
    "Castillo",
    "Dalton",
    "Ellison",
    "Fischer",
    "Garrido",
    "Hale",
    "Ito",
    "Jansen",
    "Keller",
    "Lindqvist",
    "Moreau",
    "Nakamura",
    "Okafor",
    "Petrov",
    "Quintero",
    "Rahman",
    "Sorensen",
    "Tanaka",
    "Ueda",
    "Varga",
    "Whitfield",
    "Xu",
    "Young",
    "Zielinski",
)
PLACES = (
    "Ashford",
    "Brightwater",
    "Calder Bay",
    "Dunmore",
    "Eastholm",
    "Fairhaven",
    "Glenrock",
    "Harrowgate",
    "Ivybridge",
    "Juniper Falls",
    "Kingsmere",
    "Larkfield",
    "Millbrook",
    "Northvale",
    "Oakhurst",
    "Pinecrest",
    "Queensbury",
    "Riverton",
    "Stonebridge",
    "Thornbury",
    "Upton Vale",
    "Westmarch",
    "Yarrow",
    "Zennor",
)
STREET_NAMES = ("Elm", "Mill", "Station", "Church", "Willow", "Orchard", "Chapel", "Meadow", "Harbour", "Cedar")
FRENCH_STREETS = ("des Lilas", "du Moulin", "de la Gare", "des Tilleuls", "du Port", "de la Fontaine")
GERMAN_STEMS = ("Linden", "Birken", "Garten", "Wiesen", "Schul", "Ahorn", "Tannen", "Rosen")
GERMAN_LEADS = ("Alte", "Neue", "Lange", "Kurze", "Hohe")
POSTCODE_LETTERS = "ABEHLNPRST"
EMAIL_DOMAINS = ("example.com", "example.org", "example.net")
CARD_PREFIX = "4"
NATIONAL_PREFIX_DIGITS = 3
NANP_DIGITS = 10
PHONE_TRIES = 20


def digits_of(value: str) -> str:
    return "".join(char for char in value if char.isdigit())


def normal(entity: str, value: str) -> str:
    if entity in {"PHONE_NUMBER", "CREDIT_CARD"}:
        return digits_of(value)
    if entity == "IBAN_CODE":
        return value.replace(" ", "").upper()
    return " ".join(value.casefold().split())


class Stream:
    def __init__(self, key: bytes, entity: str, value: str, draw: int = 0) -> None:
        again = f"\0{draw}" if draw else ""
        self.seed = hmac.new(key, f"{entity}\0{normal(entity, value)}{again}".encode(), hashlib.sha256).digest()
        self.blocks = self.generate()

    def generate(self) -> Iterator[int]:
        counter = 0
        while True:
            yield from hmac.new(self.seed, counter.to_bytes(4, "big"), hashlib.sha256).digest()
            counter += 1

    def pick(self, choices: tuple[str, ...]) -> str:
        return choices[(next(self.blocks) << 8 | next(self.blocks)) % len(choices)]

    def digit(self) -> str:
        return str(next(self.blocks) % 10)

    def letter(self) -> str:
        return string.ascii_uppercase[next(self.blocks) % 26]

    def letter_of(self, letters: str) -> str:
        return letters[next(self.blocks) % len(letters)]


def shaped(value: str, stream: Stream, letters: bool) -> str:
    out = []
    for char in value:
        if char.isdigit():
            out.append(stream.digit())
        elif letters and char.isascii() and char.isalpha():
            letter = stream.letter()
            out.append(letter if char.isupper() else letter.lower())
        else:
            out.append(char)
    return "".join(out)


def person(value: str, stream: Stream) -> str:
    first = stream.pick(FIRST_NAMES)
    return first if len(value.split()) == 1 else f"{first} {stream.pick(LAST_NAMES)}"


def place(_value: str, stream: Stream) -> str:
    return stream.pick(PLACES)


def email(_value: str, stream: Stream) -> str:
    first, last = stream.pick(FIRST_NAMES).lower(), stream.pick(LAST_NAMES).lower()
    return f"{first}.{last}{stream.digit()}{stream.digit()}@{stream.pick(EMAIL_DOMAINS)}"


def after_digits(value: str, count: int) -> int:
    seen = 0
    for index, char in enumerate(value):
        seen += char.isdigit()
        if seen == count:
            return index + 1
    return len(value)


def dialable(fake: str) -> bool:
    digits = digits_of(fake)
    if len(set(digits)) <= 2:
        return False
    if fake.startswith("+"):
        return True
    if digits.startswith(NANP_EXIT):
        return NANP_NUMBER.fullmatch(digits[len(NANP_EXIT) :]) is not None
    return digits.startswith("0") or len(digits) != NANP_DIGITS or NANP_NUMBER.fullmatch(digits) is not None


def phone(value: str, stream: Stream) -> str:
    kept = (
        after_digits(value, NATIONAL_PREFIX_DIGITS) if value.startswith("0") else len(value) - len(value.lstrip("+0"))
    )
    fake = value
    for _ in range(PHONE_TRIES):
        fake = value[:kept] + shaped(value[kept:], stream, letters=False)
        if dialable(fake):
            return fake
    return fake


def with_check_digit(digits: str) -> str:
    return next(digits + check for check in string.digits if luhn(digits + check))


def card(value: str, stream: Stream) -> str:
    count = len(digits_of(value))
    body = CARD_PREFIX + "".join(stream.digit() for _ in range(count - 2))
    filled = iter(with_check_digit(body))
    return "".join(next(filled) if char.isdigit() else char for char in value)


def iban(value: str, stream: Stream) -> str:
    country, rest = value[:2].upper(), value[4:]
    bban = shaped(rest, stream, letters=True).upper()
    moved = "".join(char for char in bban + country + "00" if char.isascii() and char.isalnum())
    check = 98 - int("".join(str(int(char, 36)) for char in moved)) % 97
    fake = f"{country}{check:02d}{bban}"
    return fake.lower() if value[:2].islower() else fake


FRENCH_LEAD = re.compile(rf"\d{{1,4}}(?: ?(?:bis|ter))?,? (?i:{FRENCH_TYPES}) ")
HOUSE_LEAD = re.compile(r"\d{1,5}[A-Za-z]?(?:-\d{1,5})?,? ")
STREET_TAIL = re.compile(r" (\S+\.?(?: (?:NE|NW|SE|SW|N|S|E|W))?)$")
GERMAN_JOINED = re.compile(rf"\S+?({GERMAN_SUFFIXES})( .*)$")
GERMAN_APART = re.compile(rf"\S+ ((?:{GERMAN_WORDS}) .*)$")


def numbers_only(value: str, stream: Stream) -> str:
    return shaped(value, stream, letters=False)


def street(value: str, stream: Stream) -> str:
    if french := FRENCH_LEAD.match(value):
        return numbers_only(french.group(), stream) + stream.pick(FRENCH_STREETS)
    if (house := HOUSE_LEAD.match(value)) and (tail := STREET_TAIL.search(value)):
        return f"{numbers_only(house.group(), stream)}{stream.pick(STREET_NAMES)} {tail.group(1)}"
    if joined := GERMAN_JOINED.fullmatch(value):
        return f"{stream.pick(GERMAN_STEMS)}{joined.group(1)}{numbers_only(joined.group(2), stream)}"
    if apart := GERMAN_APART.fullmatch(value):
        return f"{stream.pick(GERMAN_LEADS)} {numbers_only(apart.group(1), stream)}"
    return numbers_only(value, stream)


def postcode(value: str, stream: Stream) -> str:
    return "".join(
        stream.digit() if char.isdigit() else stream.letter_of(POSTCODE_LETTERS) if char.isalpha() else char
        for char in value
    )


def shape_only(value: str, stream: Stream) -> str:
    return shaped(value, stream, letters=not any(char.isdigit() for char in value))


FAKERS: dict[str, Callable[[str, Stream], str]] = {
    "PERSON": person,
    "LOCATION": place,
    "EMAIL_ADDRESS": email,
    "PHONE_NUMBER": phone,
    "CREDIT_CARD": card,
    "IBAN_CODE": iban,
    "STREET_ADDRESS": street,
    "POSTCODE": postcode,
}


class Faker:
    def __init__(self, key: str) -> None:
        self.key = key.encode()

    def fake(self, entity: str, value: str, real: Collection[str] = ()) -> str:
        made = value
        for draw in range(FAKE_DRAWS):
            made = FAKERS.get(entity, shape_only)(value, Stream(self.key, entity, value, draw))
            if made not in real:
                return made
        return made
