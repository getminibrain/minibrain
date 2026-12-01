from collections.abc import Callable, Sequence

import pytest

from minibrain.data.fakes import FIRST_NAMES, LAST_NAMES, PLACES, Faker, digits_of
from minibrain.data.patterns import iban_valid, luhn
from minibrain.data.personal import Recogniser, Scanner, Span, scanner
from minibrain.data.sources import ExampleRow
from minibrain.data.steps import Context, apply_steps, checked_steps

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
)
CLAIMED = (
    [("EMAIL_ADDRESS", value) for value in EMAILS]
    + [("PHONE_NUMBER", value) for value in PHONES]
    + [("CREDIT_CARD", value) for value in CARDS]
    + [("IBAN_CODE", value) for value in IBANS]
)
LOOKALIKES = (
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
    "02079460958",
    "1733011200000",
    "ISO 9001",
)
NOT_AS = (
    ("GB82 WEST 1234 5698 7654 33", "IBAN_CODE"),
    ("GB82WEST12345698765433", "IBAN_CODE"),
    ("4111 1111 1111 1112", "CREDIT_CARD"),
    ("1234-5678-9012-3456", "CREDIT_CARD"),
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
    "IBAN_CODE": lambda value, fake: iban_valid(fake) and fake[:2] == value[:2].upper() and len(fake) == len(value),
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
