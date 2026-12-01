import hashlib
import hmac
import string
from collections.abc import Callable, Iterator

from minibrain.data.patterns import luhn

KEY_NAME = "pii_fake_key"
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
EMAIL_DOMAINS = ("example.com", "example.org", "example.net")
CARD_PREFIX = "4"
NATIONAL_PREFIX_DIGITS = 3


def digits_of(value: str) -> str:
    return "".join(char for char in value if char.isdigit())


def normal(entity: str, value: str) -> str:
    if entity in {"PHONE_NUMBER", "CREDIT_CARD"}:
        return digits_of(value)
    if entity == "IBAN_CODE":
        return value.replace(" ", "").upper()
    return " ".join(value.casefold().split())


class Stream:
    def __init__(self, key: bytes, entity: str, value: str) -> None:
        self.seed = hmac.new(key, f"{entity}\0{normal(entity, value)}".encode(), hashlib.sha256).digest()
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


def phone(value: str, stream: Stream) -> str:
    if value.startswith("0"):
        kept = after_digits(value, NATIONAL_PREFIX_DIGITS)
        return value[:kept] + shaped(value[kept:], stream, letters=False)
    lead = len(value) - len(value.lstrip("+0"))
    return value[:lead] + shaped(value[lead:], stream, letters=False)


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
    compact = bban.replace(" ", "")
    moved = compact + country + "00"
    check = 98 - int("".join(str(int(char, 36)) for char in moved)) % 97
    fake = f"{country}{check:02d}{bban}"
    return fake.lower() if value[:2].islower() else fake


def shape_only(value: str, stream: Stream) -> str:
    return shaped(value, stream, letters=not any(char.isdigit() for char in value))


FAKERS: dict[str, Callable[[str, Stream], str]] = {
    "PERSON": person,
    "LOCATION": place,
    "EMAIL_ADDRESS": email,
    "PHONE_NUMBER": phone,
    "CREDIT_CARD": card,
    "IBAN_CODE": iban,
}


class Faker:
    def __init__(self, key: str) -> None:
        self.key = key.encode()

    def fake(self, entity: str, value: str) -> str:
        return FAKERS.get(entity, shape_only)(value, Stream(self.key, entity, value))
