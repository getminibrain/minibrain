import json
from typing import Any

import pytest

from minibrain.data.mapping import ColumnMap, Condition, Turns, mapping_sql
from minibrain.data.proposal import Profile, Proposal, propose
from minibrain.data.sources import statement_tables
from minibrain.presets import presets

LABELS = ("billing", "bug", "refund", "account")


def table(rows: list[dict[str, Any]], types: dict[str, str] | None = None) -> list[Profile]:
    return [
        Profile(
            name,
            (types or {}).get(name, "VARCHAR"),
            tuple(None if row[name] is None else str(row[name]) for row in rows),
        )
        for name in rows[0]
    ]


TICKETS = table(
    [
        {
            "id": index,
            "subject": f"Issue {index}",
            "body": f"I have a long problem number {index} with my order and the app",
            "category": LABELS[index % 4],
            "split": "test" if index % 5 == 0 else "train",
        }
        for index in range(40)
    ],
    {"id": "BIGINT"},
)
INVOICES = table(
    [
        {
            "email": f"Invoice from Acme {index} total {index * 3} due 2026-01-{index % 28 + 1:02d}",
            "vendor": "Acme",
            "total": index * 3,
            "due_date": f"2026-01-{index % 28 + 1:02d}",
        }
        for index in range(30)
    ],
    {"total": "BIGINT", "due_date": "DATE"},
)
EXTRACTED = table(
    [{"text": f"Order {index} for Bob", "fields": json.dumps({"order": index, "name": "Bob"})} for index in range(30)]
)
REWRITES = table(
    [
        {
            "draft": f"hey we shipped your order {index} today and it arrives soon ok",
            "final": f"Hello, we shipped your order {index} today. It arrives soon.",
        }
        for index in range(30)
    ]
)
QUERIES = table(
    [
        {
            "question": f"How many orders did customer {index} place?",
            "query": f"SELECT count(*) FROM orders WHERE customer_id = {index}",
            "schema": "CREATE TABLE orders (id INT, customer_id INT)",
        }
        for index in range(30)
    ]
)
CHATS = table(
    [
        {
            "messages": json.dumps(
                [{"role": "user", "content": f"hi {index}"}, {"role": "assistant", "content": "hello"}]
            )
        }
        for index in range(20)
    ]
)
TURNS = table(
    [
        {
            "conversation_id": f"c{index // 4}",
            "speaker": "customer" if index % 2 == 0 else "agent",
            "text": f"turn {index} words here",
            "position": index % 4,
        }
        for index in range(40)
    ],
    {"position": "INTEGER"},
)
ANSWERS = table(
    [
        {
            "question": f"What is the refund window for plan {index}?",
            "answer": f"The refund window for plan {index} is thirty days from the purchase date, as the policy says.",
        }
        for index in range(30)
    ]
)
TEST_SPLIT = (Condition("split", "is", "test"),)
TICKET_MAP = ColumnMap(inputs=("subject", "body"), answers=("category",), skip_empty=True, hold_out=TEST_SPLIT)
INVOICE_MAP = ColumnMap(inputs=("email",), answers=("vendor", "total", "due_date"), skip_empty=True)
QUERY_MAP = ColumnMap(inputs=("question",), context=("schema",), answers=("query",), skip_empty=True)
CHAT_MAP = ColumnMap(messages="messages")
TURN_MAP = ColumnMap(turns=Turns("conversation_id", "speaker", "text", "position", "customer", "agent"))
ANSWER_MAP = ColumnMap(inputs=("question",), answers=("answer",), skip_empty=True)
REWRITE_MAP = ColumnMap(inputs=("draft",), answers=("final",), skip_empty=True)


@pytest.mark.parametrize(
    ("profiles", "preset", "found", "mapping"),
    [
        (TICKETS, "classify", "classify", TICKET_MAP),
        (TICKETS, "general", "general", TICKET_MAP),
        (TICKETS, None, "classify", TICKET_MAP),
        (INVOICES, "extract", "extract", INVOICE_MAP),
        (INVOICES, None, "extract", INVOICE_MAP),
        (EXTRACTED, "extract", "extract", ColumnMap(inputs=("text",), answers=("fields",), skip_empty=True)),
        (EXTRACTED, None, "extract", ColumnMap(inputs=("text",), answers=("fields",), skip_empty=True)),
        (REWRITES, "rewrite", "rewrite", REWRITE_MAP),
        (REWRITES, None, "rewrite", REWRITE_MAP),
        (QUERIES, "sql", "sql", QUERY_MAP),
        (QUERIES, None, "sql", QUERY_MAP),
        (CHATS, "general", "general", CHAT_MAP),
        (CHATS, "custom", "custom", CHAT_MAP),
        (CHATS, None, "general", CHAT_MAP),
        (TURNS, "general", "general", TURN_MAP),
        (TURNS, "custom", "custom", TURN_MAP),
        (TURNS, None, "general", TURN_MAP),
        (ANSWERS, "general", "general", ANSWER_MAP),
        (ANSWERS, "custom", "custom", ANSWER_MAP),
        (ANSWERS, None, "general", ANSWER_MAP),
    ],
)
def test_each_preset_gets_the_columns_its_data_holds(
    profiles: list[Profile], preset: str | None, found: str, mapping: ColumnMap
) -> None:
    proposal = propose(profiles, preset)
    assert (proposal.preset, proposal.mapping, proposal.note) == (found, mapping, None)
    assert proposal.confident
    assert statement_tables(mapping_sql(mapping, ["data"])) == {"data"}


def explained(proposal: Proposal) -> dict[str, str]:
    return {item.role: f"{', '.join(item.columns)}: {item.text}" for item in proposal.reasons}


def test_each_choice_is_explained_in_one_line() -> None:
    assert explained(propose(TICKETS)) == {
        "input": "subject, body: the title and the text, read together",
        "answer": "category: 4 short values that repeat, such as billing, bug and refund",
        "hold_out": "split: rows marked test are held out for scoring and never trained on",
    }
    assert explained(propose(QUERIES))["answer"] == "query: 100% of its values read as SQL queries"
    assert explained(propose(QUERIES))["input"] == "question: 100% of its values end in a question mark"
    assert "appear in email" in explained(propose(INVOICES))["answer"]
    assert explained(propose(EXTRACTED))["answer"] == "fields: JSON objects with keys such as order and name"
    assert "shares 82% of its words with draft" in explained(propose(REWRITES))["answer"]
    assert (
        explained(propose(TURNS))["role"]
        == "speaker: says who wrote each turn: customer is the user, agent the assistant"
    )
    assert all("\n" not in item.text for profiles in (TICKETS, TURNS, CHATS) for item in propose(profiles).reasons)


@pytest.mark.parametrize(
    ("profiles", "preset", "note"),
    [
        (REWRITES, "classify", "none looks like a label"),
        (ANSWERS, "extract", "No column holds JSON"),
        (TICKETS, "rewrite", "two text columns"),
        (TICKETS, "sql", "No column holds SQL"),
    ],
)
def test_data_that_does_not_fit_a_preset_says_why(profiles: list[Profile], preset: str, note: str) -> None:
    proposal = propose(profiles, preset)
    assert proposal.mapping is None
    assert note in (proposal.note or "")


def test_weak_guesses_are_shown_but_not_confident() -> None:
    proposal = propose(table([{"foo": f"hello {index}", "bar": f"world {index * 7}"} for index in range(12)]))
    assert proposal.mapping is not None and not proposal.confident


def test_every_preset_on_coordinator_has_a_proposal() -> None:
    for key in presets():
        proposal = propose(TICKETS, key)
        assert proposal.preset == key
        assert proposal.mapping is not None or proposal.note


def test_the_same_rows_give_the_same_proposal() -> None:
    assert propose(list(reversed(TICKETS))) == propose(list(reversed(TICKETS)))
