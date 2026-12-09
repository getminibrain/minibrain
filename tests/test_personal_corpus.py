import json
import random
import string
from collections.abc import Callable, Sequence
from dataclasses import dataclass
from typing import Any

import pytest

from minibrain.data.fakes import FIRST_NAMES, KEY_NAME, LAST_NAMES, PLACES, Faker, digits_of
from minibrain.data.patterns import iban_valid, luhn
from minibrain.data.personal import NameFinder, Recogniser, Scanner, Span, scanner
from minibrain.data.sources import ExampleRow
from minibrain.data.splits import read_rows
from minibrain.data.steps import Context, apply_steps, checked_steps, row_of, texts_of
from minibrain.registry.files import dataset_version_location
from minibrain.registry.models import DatasetVersion
from minibrain.tasks.examples import Turn, encode_turns
from tests.conftest import Harness

KEY = "corpus-key"
TEMPLATES = (
    "Please write to {v} about the refund.",
    "{v}",
    "({v})",
    "<b>{v}</b>",
    "'{v}', thanks",
    "First line\n{v}\nlast line",
    "value:\t{v};",
)
EMAILS = (
    "ana@corp.io",
    "ana.maria+billing@corp.io",
    "first.last+tag+more@mail.eu.corp.co.uk",
    "bo_99%x@sub-domain.example.org",
    "ANA@CORP.IO",
    "o'brien@corp.io",
    "x@y.museum",
)
PHONES = (
    "+44 20 7946 0958",
    "+1 (415) 555-2671",
    "(415) 555-2671",
    "415-555-2671",
    "415.555.2671",
    "+1 415 555 2671",
    "+14155552671",
    "+49 30 901820",
    "+49 (0)30 901820",
    "+33 1 42 68 53 00",
    "+33142685300",
    "(020) 7946 0958",
    "020 7946 0958",
    "+61 2 9374 4000",
    "+81 3-1234-5678",
    "+91 98765 43210",
    "+353 1 234 5678",
    "+44 7700 900123",
    "07700 900123",
    "1-800-555-0199",
    "+86 138 0013 8000",
    "+7 495 123-45-67",
    "+55 11 91234-5678",
    "07700900123",
    "0612345678",
    "015112345678",
    "02079460958",
    "0151 12345678",
    "030 12345678",
    "089 1234567",
    "06 12345678",
    "4155550123",
    "0049 151 12345678",
    "0049 30 901820",
    "004915112345678",
    "0014155552671",
    "+49 15112345678",
    "+1 4155552671",
)
CARDS = (
    "4111 1111 1111 1111",
    "4111-1111-1111-1111",
    "4111111111111111",
    "5500 0000 0000 0004",
    "3400 000000 00009",
    "378282246310005",
    "6011 0009 9013 9424",
    "3530111333300000",
    "4222222222222",
)
IBANS = (
    "GB82 WEST 1234 5698 7654 32",
    "GB82WEST12345698765432",
    "DE89 3704 0044 0532 0130 00",
    "FR14 2004 1010 0505 0001 3M02 606",
    "NL91ABNA0417164300",
    "ES91 2100 0418 4502 0005 1332",
    "CH93 0076 2011 6238 5295 7",
    "DE65 4286 1790 7444 3260 67",
    "ES64 3449 4728 5761 3963 4101",
    "GB24WVHI17684878706524",
    "gb82west12345698765432",
    "gb82 west 1234 5698 7654 32",
    "de89 3704 0044 0532 0130 00",
    "nl91abna0417164300",
    "fr14 2004 1010 0505 0001 3m02 606",
)
STREETS = (
    "221B Baker Street",
    "10 Downing Street",
    "1600 Pennsylvania Avenue NW",
    "5 Main St.",
    "42 Elm Rd",
    "3 St Mary\u2019s Road",
    "12 rue de la Paix",
    "8 Rue de Rivoli",
    "12 rue d\u2019Alsace",
    "Kaiserstraße 12",
    "Hauptstr. 5",
    "Waldweg 3a",
    "Berliner Straße 10a",
)
POSTCODES = ("SW1A 2AA", "M1 1AE", "EC1A 1BB", "K1A 0B1", "H2X1Y4")
CLAIMED = (
    [("EMAIL_ADDRESS", value) for value in EMAILS]
    + [("PHONE_NUMBER", value) for value in PHONES]
    + [("CREDIT_CARD", value) for value in CARDS]
    + [("IBAN_CODE", value) for value in IBANS]
    + [("STREET_ADDRESS", value) for value in STREETS]
    + [("POSTCODE", value) for value in POSTCODES]
)
LOOKALIKES = (
    "Spring 2024 sale",
    "Top 10 Best Place",
    "the 3 Main Points",
    "in 2026 Q1 we grew",
    "Chapter 12 The Road",
    "CA 900 rows",
    "4111 1111 1111 1112",
    "1234 5678 9012 3456",
    "2026-12-01",
    "12/01/2026",
    "10:30:00",
    "192.168.1.10",
    "10.100.200.255",
    "ticket 12345",
    "v1.2.3",
    "1.5 kg for 12.99",
    "user@localhost",
    "@handle",
    "1733011200000",
    "1733011200",
    "20261201103000",
    "0000123456",
    "order 100245789",
    "036000291452",
    "012345678901234",
    "06123456",
    "3.0612345678",
    "0612345678.5",
    "INV-0612345678",
    "/files/0612345678",
    "0111111111",
    "ISO 9001",
    "id42 and then some more words",
    "is12 the best offer we have seen in years",
    "ab12cdef12345678901234",
    "gb82west1234569876543",
    "order 4155550123",
    "Order #4155550123",
    "invoice no. 4155550123",
    "ref: 004915112345678",
    "INV-4155550123",
    "1234567890",
    "9112345678",
    "4951234567",
    "2000000000",
    "0012345678",
    "001234567890",
    "0001-12345678",
    "1.20251201.3",
    "20261201 103000",
    "2026-12-01 10:30:00",
    "0.123456 0.12",
    "2026 12345678",
)
NOT_AS = (
    ("GB82 WEST 1234 5698 7654 33", "IBAN_CODE"),
    ("GB82WEST12345698765433", "IBAN_CODE"),
    ("4111 1111 1111 1112", "CREDIT_CARD"),
    ("1234-5678-9012-3456", "CREDIT_CARD"),
    ("gb82west12345698765433", "IBAN_CODE"),
    ("de89 3704 0044 0532 0130 01", "IBAN_CODE"),
)
NATIONAL = (
    Recogniser("US_SSN", r"\b\d{3}-\d{2}-\d{4}\b"),
    Recogniser("UK_NINO", r"\b[A-CEGHJ-PR-TW-Z]{2}\d{6}[A-D]\b"),
    Recogniser("IP_ADDRESS", r"\b(?:\d{1,3}\.){3}\d{1,3}\b"),
    Recogniser("CUSTOMER_ID", r"CUST-\d{6}"),
)
CUSTOM = (
    ("US_SSN", "078-05-1120"),
    ("UK_NINO", "JG103759A"),
    ("IP_ADDRESS", "10.100.200.255"),
    ("IP_ADDRESS", "192.168.1.10"),
    ("CUSTOMER_ID", "CUST-004512"),
)
NAMES = (
    ("PERSON", "Maria Gonzalez", "Please ask Maria Gonzalez to call me back."),
    ("PERSON", "John Smith", "Hi, I am John Smith from London."),
    ("PERSON", "Priya Natarajan", "Contact Priya Natarajan about the order."),
    ("LOCATION", "London", "Hi, I am John Smith from London."),
    ("LOCATION", "Paris", "We moved the office from Paris to Berlin last year."),
    ("LOCATION", "Berlin", "We moved the office from Paris to Berlin last year."),
    ("LOCATION", "Washington", "Ship to 1600 Pennsylvania Avenue NW, Washington, DC 20500."),
)


def found_in(scan: Scanner, text: str) -> list[tuple[str, str]]:
    return [(span.entity, text[span.start : span.end]) for span in scan.spans([text])[0]]


def covered(spans: Sequence[Span], text: str, value: str) -> bool:
    start = text.index(value)
    return any(span.start <= start and start + len(value) <= span.end for span in spans)


@pytest.mark.parametrize(("entity", "value"), CLAIMED)
def test_the_fallback_finds_every_kind_it_claims_in_any_surroundings(entity: str, value: str) -> None:
    for template in TEMPLATES:
        text = template.format(v=value)
        assert found_in(Scanner(), text) == [(entity, value)], text


@pytest.mark.parametrize("text", LOOKALIKES)
def test_lookalikes_are_not_flagged(text: str) -> None:
    assert found_in(Scanner(), f"Note: {text} done") == []


@pytest.mark.parametrize(("text", "entity"), NOT_AS)
def test_invalid_numbers_are_not_flagged_as_what_they_imitate(text: str, entity: str) -> None:
    assert entity not in {found for found, _ in found_in(Scanner(), f"Note: {text} done")}


def checked(country: str, bban: str) -> str:
    check = 98 - int("".join(str(int(char, 36)) for char in bban + country + "00")) % 97
    return f"{country}{check:02d}{bban}"


@pytest.mark.parametrize("value", IBANS)
def test_an_iban_is_found_in_either_case_by_the_same_check(value: str) -> None:
    for form in (value.upper(), value.lower()):
        assert found_in(Scanner(), f"Pay into {form} today") == [("IBAN_CODE", form)], form


@pytest.mark.parametrize(
    "value",
    [checked("XY", "WEST12345698765432"), checked("GB", "WEST1234569876543"), checked("DE", "3704004405320130")],
)
def test_a_checksum_alone_does_not_make_an_iban_in_either_case(value: str) -> None:
    for form in (value.upper(), value.lower()):
        assert "IBAN_CODE" not in {entity for entity, _ in found_in(Scanner(), f"Pay into {form} today")}, form


@pytest.mark.parametrize(
    ("text", "number"),
    [
        ("call 4155550123 after five", "4155550123"),
        ("my phone number: 4155550123", "4155550123"),
        ("phone no. 0612345678", "0612345678"),
        ("reorder 4155550123 now", "4155550123"),
        ("order 0612345678 from the shop", "0612345678"),
    ],
)
def test_a_reference_word_only_hides_numbers_without_a_national_prefix(text: str, number: str) -> None:
    assert found_in(Scanner(), text) == [("PHONE_NUMBER", number)]


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        (
            "Ship to 1600 Pennsylvania Avenue NW, Washington, DC 20500.",
            [("STREET_ADDRESS", "1600 Pennsylvania Avenue NW"), ("POSTCODE", "20500")],
        ),
        ("10 Downing Street, London SW1A 2AA", [("STREET_ADDRESS", "10 Downing Street"), ("POSTCODE", "SW1A 2AA")]),
        ("Kaiserstraße 12, 60311 Frankfurt", [("STREET_ADDRESS", "Kaiserstraße 12"), ("POSTCODE", "60311")]),
        ("12 rue de la Paix, 75002 Paris", [("STREET_ADDRESS", "12 rue de la Paix"), ("POSTCODE", "75002")]),
        ("Hoofdweg 4\n1012 AB Amsterdam", [("STREET_ADDRESS", "Hoofdweg 4"), ("POSTCODE", "1012 AB")]),
        ("Austin, TX 78701-1234", [("POSTCODE", "78701-1234")]),
    ],
)
def test_an_address_loses_its_street_line_and_postcode(text: str, expected: list[tuple[str, str]]) -> None:
    assert found_in(Scanner(), text) == expected
    scrubbed = run([(None, text, None)], {"STREET_ADDRESS": "mask", "POSTCODE": "mask"})
    assert all(value not in str(scrubbed.rows[0][1]) for _, value in expected)


@pytest.mark.parametrize("text", ["Order 78701 shipped", "Sold 60311 units", "Room 12345 is free"])
def test_five_digits_are_a_postcode_only_after_a_state_or_a_street(text: str) -> None:
    assert "POSTCODE" not in {entity for entity, _ in found_in(Scanner(), text)}


def test_several_values_in_one_row_are_all_found() -> None:
    text = "Ana (ana@corp.io, +44 20 7946 0958) paid with 4111 1111 1111 1111 from GB82 WEST 1234 5698 7654 32."
    assert found_in(Scanner(), text) == [
        ("EMAIL_ADDRESS", "ana@corp.io"),
        ("PHONE_NUMBER", "+44 20 7946 0958"),
        ("CREDIT_CARD", "4111 1111 1111 1111"),
        ("IBAN_CODE", "GB82 WEST 1234 5698 7654 32"),
    ]
    beside = "card 4111 1111 1111 1111 +37216684847 and CUST-259050 +82 2 49 37 42 46 end"
    assert [value for _, value in found_in(Scanner(), beside)] == [
        "4111 1111 1111 1111",
        "+37216684847",
        "+82 2 49 37 42 46",
    ]


def test_a_scrub_keeps_nothing_it_did_not_read_from_a_chat_row() -> None:
    turns = [
        {"role": "system", "content": "The customer is ana@corp.io on +44 20 7946 0958"},
        {"role": "user", "content": "Where is my order?", "name": "Ana Lopez"},
        {"role": "assistant", "content": "On its way."},
    ]
    raw: ExampleRow = (json.dumps(turns), "Ana Lopez, ana@corp.io: where is my order?", "late")
    found = run([raw, ("not json ana@corp.io", None, "late")], {"EMAIL_ADDRESS": "mask", "PHONE_NUMBER": "mask"})
    assert found.rows == [
        (
            encode_turns((Turn("user", "Where is my order?"), Turn("assistant", "On its way."))),
            "user: Where is my order?\nassistant: On its way.",
            "late",
        ),
        (None, None, "late"),
    ]
    assert found.changed_by == [(), ()]


@pytest.mark.parametrize(("entity", "value"), CUSTOM)
def test_national_ids_and_addresses_are_found_with_your_patterns(entity: str, value: str) -> None:
    for template in TEMPLATES:
        text = template.format(v=value)
        assert found_in(Scanner(recognisers=NATIONAL), text) == [(entity, value)], text


def test_a_value_two_patterns_find_in_part_is_hidden_whole() -> None:
    overlapping = Scanner(recognisers=(Recogniser("TICKET", r"corp\.io/\d+"),))
    text = "See ana@corp.io/48213 for details"
    spans = overlapping.spans([text])[0]
    assert [(span.entity, text[span.start : span.end]) for span in spans] == [("EMAIL_ADDRESS", "ana@corp.io/48213")]
    scrubbed = run([(None, text, None)], {"EMAIL_ADDRESS": "mask", "TICKET": "mask"}, overlapping.recognisers)
    assert scrubbed.rows[0][1] == "See [email address] for details"


@pytest.mark.pii
def test_presidio_finds_names_and_places_and_still_every_pattern(presidio: str) -> None:
    found = scanner()
    for entity, value, text in NAMES:
        spans = [span for span in found.spans([text])[0] if span.entity == entity]
        assert covered(spans, text, value), (entity, value, [text[span.start : span.end] for span in spans])
    for entity, value in CLAIMED:
        text = f"Please write to {value} about the refund."
        spans = found.spans([text])[0]
        assert covered(spans, text, value), (entity, value)


def run(rows: Sequence[ExampleRow], actions: dict[str, str], recognisers: Sequence[Recogniser] = (), key: str = KEY):
    steps = checked_steps([{"step": "pii_scrub", "actions": actions}])
    return apply_steps(rows, steps, Context(faker=Faker(key), recognisers=tuple(recognisers)))


FAKE_CHECKS: dict[str, Callable[[str, str], bool]] = {
    "EMAIL_ADDRESS": lambda _value, fake: fake.rsplit("@", 1)[1] in {"example.com", "example.org", "example.net"},
    "PHONE_NUMBER": lambda value, fake: (
        len(digits_of(fake)) == len(digits_of(value))
        and [c for c in fake if not c.isdigit()] == [c for c in value if not c.isdigit()]
    ),
    "CREDIT_CARD": lambda value, fake: (
        luhn(digits_of(fake))
        and len(fake) == len(value)
        and fake.startswith("4")
        and [c.isdigit() for c in fake] == [c.isdigit() for c in value]
    ),
    "IBAN_CODE": lambda value, fake: (
        iban_valid(fake.upper())
        and fake[:2] == value[:2]
        and len(fake) == len(value)
        and fake.islower() == value.islower()
    ),
    "STREET_ADDRESS": lambda value, fake: len(digits_of(fake)) == len(digits_of(value)),
    "POSTCODE": lambda value, fake: [c.isdigit() for c in fake] == [c.isdigit() for c in value],
}


@pytest.mark.parametrize(("entity", "value"), CLAIMED)
def test_a_fake_is_valid_keeps_the_shape_and_is_found_again(entity: str, value: str) -> None:
    fake = Faker(KEY).fake(entity, value)
    assert fake != value and value not in fake
    assert FAKE_CHECKS[entity](value, fake), fake
    assert [found for found, _ in found_in(Scanner(), f"Value {fake} here")] == [entity]


def test_names_places_and_your_patterns_get_fakes_of_the_same_kind() -> None:
    faker = Faker(KEY)
    person = faker.fake("PERSON", "Maria Gonzalez").split()
    assert len(person) == 2 and person[0] in FIRST_NAMES and person[1] in LAST_NAMES
    assert faker.fake("PERSON", "Maria") in FIRST_NAMES
    assert faker.fake("LOCATION", "London") in PLACES
    for entity, value in CUSTOM:
        fake = faker.fake(entity, value)
        assert fake != value and len(fake) == len(value)
        assert found_in(Scanner(recognisers=NATIONAL), f"Value {fake} here") == [(entity, fake)]


SAME_VALUES = (
    ("EMAIL_ADDRESS", ("Ana@Corp.io", "ana@corp.io", "ANA@CORP.IO")),
    ("PHONE_NUMBER", ("+44 20 7946 0958", "+44-20-7946-0958", "+44.20.7946.0958")),
    ("PHONE_NUMBER", ("415-555-2671", "415.555.2671", "4155552671")),
    ("CREDIT_CARD", ("4111 1111 1111 1111", "4111-1111-1111-1111", "4111111111111111")),
    ("IBAN_CODE", ("GB82 WEST 1234 5698 7654 32", "GB82WEST12345698765432")),
)
NORMAL: dict[str, Callable[[str], str]] = {
    "EMAIL_ADDRESS": str.casefold,
    "PHONE_NUMBER": digits_of,
    "CREDIT_CARD": digits_of,
    "IBAN_CODE": lambda text: text.replace(" ", ""),
}
ALL_FAKE = {"EMAIL_ADDRESS": "fake", "PHONE_NUMBER": "fake", "CREDIT_CARD": "fake", "IBAN_CODE": "fake"}


def test_the_same_value_gets_the_same_fake_in_every_row_and_every_version() -> None:
    rows: list[ExampleRow] = []
    for entity, forms in SAME_VALUES:
        rows += [(None, f"Row {index} for {entity}: {form} end", None) for index, form in enumerate(forms)]
    first, second = run(rows, ALL_FAKE), run(rows, ALL_FAKE)
    assert first.rows == second.rows
    position = 0
    for entity, forms in SAME_VALUES:
        fakes = [found_in(Scanner(), str(row[1]))[0][1] for row in first.rows[position : position + len(forms)]]
        position += len(forms)
        assert len({NORMAL[entity](fake) for fake in fakes}) == 1, (entity, fakes)
        assert not {NORMAL[entity](form) for form in forms} & {NORMAL[entity](fake) for fake in fakes}
    other = run(rows, ALL_FAKE, key="another-install")
    assert all(mine != theirs for mine, theirs in zip(first.rows, other.rows, strict=True))


@dataclass
class Generated:
    rows: list[ExampleRow]
    values: set[str]


class Values:
    def __init__(self, seed: int) -> None:
        self.chooser = random.Random(seed)

    def digits(self, count: int) -> str:
        return "".join(self.chooser.choice(string.digits) for _ in range(count))

    def letters(self, count: int) -> str:
        return "".join(self.chooser.choice(string.ascii_uppercase) for _ in range(count))

    def email(self) -> str:
        local = self.chooser.choice(["ana", "bo.li", "x_9", "first.last+tag", "o'neil", "a-b"]) + self.digits(3)
        hosts = [self.chooser.choice(["mail", "eu", "corp", "shop-1"]) for _ in range(self.chooser.randint(1, 3))]
        return f"{local}@{'.'.join(hosts)}.{self.chooser.choice(['io', 'com', 'co.uk', 'de'])}"

    def phone(self) -> str:
        shapes = (
            lambda: f"+{self.chooser.randint(1, 99)} {self.digits(2)} {self.digits(4)} {self.digits(4)}",
            lambda: f"+1 ({self.digits(3)}) {self.digits(3)}-{self.digits(4)}",
            lambda: f"({self.digits(3)}) {self.digits(3)}-{self.digits(4)}",
            lambda: f"{self.chooser.randint(2, 9)}{self.digits(2)}-{self.digits(3)}-{self.digits(4)}",
            lambda: f"0{self.digits(4)} {self.digits(6)}",
            lambda: f"+{self.chooser.randint(30, 49)}{self.digits(9)}",
            lambda: (
                f"+{self.chooser.randint(30, 99)} {self.chooser.randint(1, 9)} "
                + " ".join(self.digits(2) for _ in range(4))
            ),
            lambda: f"07{self.chooser.randint(1, 9)}{self.digits(8)}",
            lambda: f"0{self.chooser.choice('67')}{self.digits(8)}",
            lambda: f"01{self.chooser.choice('567')}{self.digits(9)}",
        )
        return self.chooser.choice(shapes)()

    def card(self) -> str:
        prefix, length = self.chooser.choice([("4", 16), ("4", 13), ("51", 16), ("37", 15), ("6011", 16), ("4", 19)])
        body = prefix + self.digits(length - len(prefix) - 1)
        number = next(body + check for check in string.digits if luhn(body + check))
        joint = self.chooser.choice(["", " ", "-"])
        return joint.join(number[index : index + 4] for index in range(0, len(number), 4))

    def iban(self) -> str:
        shapes = {
            "GB": lambda: self.letters(4) + self.digits(14),
            "DE": lambda: self.digits(18),
            "NL": lambda: self.letters(4) + self.digits(10),
            "FR": lambda: self.digits(10) + self.letters(1) + self.digits(12),
            "ES": lambda: self.digits(20),
        }
        country = self.chooser.choice(list(shapes))
        bban = shapes[country]()
        check = 98 - int("".join(str(int(char, 36)) for char in bban + country + "00")) % 97
        compact = f"{country}{check:02d}{bban}"
        if self.chooser.random() < 0.3:
            compact = compact.lower()
        if self.chooser.random() < 0.5:
            return compact
        return " ".join(compact[index : index + 4] for index in range(0, len(compact), 4))

    def customer(self) -> str:
        return f"CUST-{self.digits(6)}"

    def value(self) -> str:
        return self.chooser.choice([self.email, self.phone, self.card, self.iban, self.customer])()

    def sentence(self, values: set[str]) -> str:
        found = [self.value() for _ in range(self.chooser.randint(0, 3))]
        values.update(found)
        words = ["Hello", "the order", "arrived late;", "refund to", "call", "thanks!", "\n", "(see below)"]
        parts = [self.chooser.choice(words) for _ in range(self.chooser.randint(2, 5))]
        for value in found:
            parts.insert(self.chooser.randint(0, len(parts)), self.chooser.choice(TEMPLATES).format(v=value))
        return " ".join(parts)

    def rows(self, count: int) -> Generated:
        values: set[str] = set()
        rows: list[ExampleRow] = []
        for _ in range(count):
            question, answer = self.sentence(values), self.sentence(values)
            if self.chooser.random() < 0.5:
                turns = (Turn("system", self.sentence(values)), Turn("user", question))
                rows.append((encode_turns(turns), None, answer))
            else:
                rows.append((None, question, answer))
        return Generated(rows, values)


EVERY_KIND = ("EMAIL_ADDRESS", "PHONE_NUMBER", "CREDIT_CARD", "IBAN_CODE", "CUSTOMER_ID")
CUSTOMER = (Recogniser("CUSTOMER_ID", r"CUST-\d{6}"),)


def leaks(rows: Sequence[ExampleRow], values: set[str]) -> list[str]:
    text = json.dumps(rows, ensure_ascii=False)
    return sorted(value for value in values if value in text or json.dumps(value)[1:-1] in text)


def scanned_texts(rows: Sequence[ExampleRow]) -> list[str]:
    return [text for raw in rows for text in texts_of(row_of(raw))]


MIXED: dict[str, str] = dict(zip(EVERY_KIND, ("fake", "mask", "drop", "fake", "mask"), strict=True))


def missed(texts: Sequence[str], values: set[str]) -> list[str]:
    spans = Scanner(recognisers=CUSTOMER).spans(texts)
    return sorted(
        value
        for text, found in zip(texts, spans, strict=True)
        for value in values
        if value in text and not covered(found, text, value)
    )


@pytest.mark.parametrize("seed", range(6))
@pytest.mark.parametrize("action", ["fake", "mask", "mixed"])
def test_no_found_value_survives_a_scrub_anywhere_in_a_row(seed: int, action: str) -> None:
    generated = Values(seed).rows(120)
    assert missed(scanned_texts(generated.rows), generated.values) == []
    actions: dict[str, str] = MIXED if action == "mixed" else dict.fromkeys(EVERY_KIND, action)
    scrubbed = run(generated.rows, actions, CUSTOMER)
    assert leaks(scrubbed.rows, generated.values) == []
    assert 0 < len(scrubbed.rows) <= len(generated.rows)
    assert missed(scanned_texts(scrubbed.rows), generated.values) == []


SQL = "SELECT text AS input, reply AS label FROM mail"
PATTERNS = [{"name": "CUSTOMER_ID", "pattern": r"CUST-\d{6}"}]
SCRUB = {"step": "pii_scrub", "actions": dict.fromkeys(EVERY_KIND, "fake")}


@dataclass
class Mailbox:
    data: bytes
    values: set[str]
    emails: list[str]


def mailbox(rows: int = 60) -> Mailbox:
    values: set[str] = set()
    maker = Values(99)
    lines = []
    for index in range(rows):
        email = maker.email()
        values.add(email)
        record = {"text": f"{maker.sentence(values)} from {email}", "reply": maker.sentence(values) or "ok"}
        lines.append(json.dumps(record | {"n": index}))
    emails = sorted(value for value in values if "@" in value)
    return Mailbox(("\n".join(lines) + "\n").encode(), values, emails)


def shown(response: Any) -> str:
    assert response.status_code in (200, 201), response.text
    return response.text


def surfaces(harness: Harness, slug: str, model: str, version: int) -> dict[str, str]:
    client = harness.client
    body = {"sql": SQL, "steps": [SCRUB], "recognisers": PATTERNS}
    found = {
        path: shown(client.get(path))
        for path in (
            "/api/datasets",
            f"/api/datasets/{slug}/versions",
            f"/api/datasets/{slug}/preview?rows=500",
            f"/api/dataset-versions/{version}/rows?rows=500",
            f"/api/dataset-versions/{version}/transcripts",
            f"/api/dataset-versions/{version}/stats",
            f"/api/models/{model}",
            f"/api/models/{model}/preview",
            f"/api/models/{model}/golden",
            f"/api/models/{model}/versions",
        )
    }
    found["query transcripts"] = shown(client.post("/api/query/transcripts", json=body))
    found["dataset transcripts"] = shown(client.post(f"/api/datasets/{slug}/query/transcripts", json=body))
    return found


def stored_text(harness: Harness, version: int) -> str:
    with harness.sessions() as session:
        found = session.get(DatasetVersion, version)
        assert found is not None
        location = dataset_version_location(session, harness.app.state.store, found)
        return json.dumps(read_rows(location), ensure_ascii=False)


def leaked_in(text: str, values: set[str]) -> list[str]:
    return sorted(value for value in values if value in text or json.dumps(value)[1:-1] in text)


def test_no_original_value_shows_in_any_response_or_file_after_a_scrub(harness: Harness) -> None:
    box = mailbox()
    source = harness.client.post("/api/sources", files={"file": ("mail.jsonl", box.data, "application/x-ndjson")})
    assert source.status_code == 201, source.text
    body = {"name": "Mail", "source_id": source.json()["id"], "sql": SQL, "steps": [SCRUB], "recognisers": PATTERNS}
    created = harness.client.post("/api/datasets", json=body)
    assert created.status_code == 201, created.text
    first = created.json()["dataset_version"]["id"]
    model = harness.client.post("/api/models", json={"dataset": "mail", "preset": "rewrite", "name": "Mail Writer"})
    assert model.status_code == 201, model.text
    slug = model.json()["slug"]
    changed = harness.client.put(
        "/api/datasets/mail/mapping", json={"sql": SQL, "steps": [{"step": "strip_html"}, SCRUB]}
    )
    assert changed.status_code == 200, changed.text
    second = changed.json()["dataset_version"]["id"]
    assert second != first
    places = surfaces(harness, "mail", slug, second)
    places["first version file"] = stored_text(harness, first)
    places["second version file"] = stored_text(harness, second)
    places["diff"] = shown(harness.client.get(f"/api/dataset-versions/{second}/diff/{first}"))
    assert {place: leaked_in(text, box.values) for place, text in places.items() if leaked_in(text, box.values)} == {}
    faker = Faker(harness.settings.secret(KEY_NAME))
    fakes = [faker.fake("EMAIL_ADDRESS", email) for email in box.emails]
    for place in ("first version file", "second version file"):
        assert all(fake in places[place] for fake in fakes), place


NEW_SHAPES = (
    ("PHONE_NUMBER", "07700900123"),
    ("PHONE_NUMBER", "0612345678"),
    ("PHONE_NUMBER", "015112345678"),
    ("IBAN_CODE", "gb82west12345698765432"),
    ("IBAN_CODE", "fr14 2004 1010 0505 0001 3m02 606"),
)
PATTERN_KINDS = {"EMAIL_ADDRESS", "PHONE_NUMBER", "CREDIT_CARD", "IBAN_CODE"}


class TaggingFinder(NameFinder):
    def __init__(self) -> None:
        self.model = "tagging"

    def spans(self, texts: Sequence[str]) -> list[list[Span]]:
        return [[Span(0, 3, "PERSON"), Span(text.index(" ") + 1, len(text), "LOCATION")] for text in texts]


@pytest.mark.parametrize(("entity", "value"), NEW_SHAPES)
def test_the_presidio_path_keeps_compact_phones_and_lowercase_ibans(entity: str, value: str) -> None:
    text = f"Ana {value}"
    spans = Scanner(finder=TaggingFinder()).spans([text])[0]
    assert [(span.entity, text[span.start : span.end]) for span in spans] == [("PERSON", "Ana"), (entity, value)]


@pytest.mark.pii
def test_presidio_flags_no_lookalike_as_a_pattern(presidio: str) -> None:
    found = scanner()
    for text in LOOKALIKES:
        line = f"Note: {text} done"
        assert {span.entity for span in found.spans([line])[0]} & PATTERN_KINDS == set(), text


def test_values_side_by_side_are_each_found() -> None:
    text = (
        "+43988058683 07754433099 and ES79 7348 0230 5690 6740 3350 04974 329356 or gb82west12345698765432 0612345678"
    )
    assert [value for _, value in found_in(Scanner(), text)] == [
        "+43988058683",
        "07754433099",
        "ES79 7348 0230 5690 6740 3350",
        "04974 329356",
        "gb82west12345698765432",
        "0612345678",
    ]
