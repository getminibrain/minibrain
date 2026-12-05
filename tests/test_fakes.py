import re

from minibrain.data.fakes import FIRST_NAMES, LAST_NAMES, PLACES, Faker
from minibrain.data.patterns import iban_valid, is_card, luhn


def test_the_same_value_always_gets_the_same_fake() -> None:
    first, again = Faker("key"), Faker("key")
    for entity, value in [
        ("PERSON", "Jane Doe"),
        ("EMAIL_ADDRESS", "jane@corp.io"),
        ("PHONE_NUMBER", "+44 20 7946 0958"),
        ("CREDIT_CARD", "4111 1111 1111 1111"),
        ("IBAN_CODE", "GB82 WEST 1234 5698 7654 32"),
        ("LOCATION", "Leeds"),
        ("CUSTOMER_ID", "CUST-004512"),
    ]:
        assert first.fake(entity, value) == again.fake(entity, value) != value


def test_fakes_ignore_case_spacing_and_separators_but_not_the_value() -> None:
    faker = Faker("key")
    assert faker.fake("PERSON", "Jane  Doe") == faker.fake("PERSON", "jane doe")
    assert faker.fake("EMAIL_ADDRESS", "Jane@Corp.io") == faker.fake("EMAIL_ADDRESS", "jane@corp.io")
    spaced, plain = faker.fake("PHONE_NUMBER", "020 7946 0958"), faker.fake("PHONE_NUMBER", "02079460958")
    assert re.sub(r"\D", "", spaced) == re.sub(r"\D", "", plain)
    names = {faker.fake("PERSON", f"Person {index}") for index in range(40)}
    assert len(names) > 10


def test_a_fake_is_never_a_real_value_found_in_the_same_data() -> None:
    faker = Faker("key")
    for entity, value in [("CUSTOMER_ID", "CUST-004512"), ("PHONE_NUMBER", "+44 20 7946 0958"), ("PERSON", "Jane Doe")]:
        first = faker.fake(entity, value)
        assert faker.fake(entity, value, {"unrelated"}) == first
        other = faker.fake(entity, value, {first, value})
        assert other not in (first, value)
        assert faker.fake(entity, value, {first, value}) == other


def test_another_install_key_gives_other_fakes() -> None:
    values = [f"Customer {index}" for index in range(10)]
    assert [Faker("one").fake("PERSON", value) for value in values] != [
        Faker("two").fake("PERSON", value) for value in values
    ]


def test_fakes_look_like_the_kind_they_replace() -> None:
    faker = Faker("key")
    first, last = faker.fake("PERSON", "Jane Doe").split()
    assert first in FIRST_NAMES and last in LAST_NAMES
    assert faker.fake("PERSON", "Jane") in FIRST_NAMES
    assert faker.fake("LOCATION", "Leeds") in PLACES
    assert re.fullmatch(r"[a-z]+\.[a-z]+\d\d@example\.(com|org|net)", faker.fake("EMAIL_ADDRESS", "a@b.io"))
    phone = faker.fake("PHONE_NUMBER", "+44 20 7946 0958")
    assert re.fullmatch(r"\+\d\d \d\d \d{4} \d{4}", phone)
    card = faker.fake("CREDIT_CARD", "4111-1111-1111-1111")
    assert re.fullmatch(r"\d{4}-\d{4}-\d{4}-\d{4}", card) and is_card(card)
    assert luhn(re.sub(r"\D", "", card))
    iban = faker.fake("IBAN_CODE", "GB82 WEST 1234 5698 7654 32")
    assert iban.startswith("GB") and iban_valid(iban) and len(iban) == len("GB82 WEST 1234 5698 7654 32")
    custom = faker.fake("CUSTOMER_ID", "CUST-004512")
    assert re.fullmatch(r"CUST-\d{6}", custom)
    assert re.fullmatch(r"[A-Z][a-z]{3}", faker.fake("CODE_NAME", "Kilo"))
