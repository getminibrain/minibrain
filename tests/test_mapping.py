import pytest

from minibrain.data.mapping import (
    ColumnMap,
    Condition,
    Turns,
    legacy_template,
    mapping_sql,
    pair_map,
    read_map,
    stored,
)
from minibrain.data.mapping_parse import parse_mapping
from minibrain.data.sources import SourceError, statement_tables
from minibrain.model_file.export import source_of
from minibrain.registry.models import Dataset, Source

KNOWN = {
    "tickets": ["Body", "subject", "category", "tier", "vendor", "total", "lang", "created", "split"],
    "more": ["Body", "category"],
    "chats": ["messages", "lang"],
    "log": ["conv", "speaker", "text", "pos"],
}

MAPPINGS = [
    (pair_map("Body", "category", skip_empty=True), ["tickets"]),
    (pair_map("Body", "category"), ["tickets", "more"]),
    (
        ColumnMap(
            inputs=("subject", "Body"),
            context=("tier",),
            answers=("vendor", "total"),
            skip_empty=True,
            filters=(
                Condition("lang", "is", "en"),
                Condition("tier", "contains", "gold"),
                Condition("subject", "filled"),
                Condition("created", "at_least", "2026-01-01"),
                Condition("total", "at_most", "100"),
                Condition("lang", "is_not", "it's"),
                Condition("vendor", "empty"),
            ),
            hold_out=(Condition("split", "is", "test"),),
            cleanup={"conflicts": "drop", "rare": "3"},
        ),
        ["tickets"],
    ),
    (
        ColumnMap(
            inputs=("Body",),
            answers=("category",),
            cleanup={"personal_data": "mask", "max_tokens": "512", "per_label": "40"},
        ),
        ["tickets", "more"],
    ),
    (
        ColumnMap(
            messages="messages", filters=(Condition("lang", "is_not", "de"),), hold_out=(Condition("lang", "is", "fr"),)
        ),
        ["chats"],
    ),
    (ColumnMap(turns=Turns("conv", "speaker", "text", "pos", "customer", "agent")), ["log"]),
    (ColumnMap(turns=Turns("conv", "speaker", "text", "pos"), filters=(Condition("text", "filled"),)), ["log"]),
]


@pytest.mark.parametrize(("mapping", "tables"), MAPPINGS)
def test_picked_columns_compile_to_sql_that_reads_back_as_the_same_columns(
    mapping: ColumnMap, tables: list[str]
) -> None:
    sql = mapping_sql(mapping, tables)
    assert statement_tables(sql) >= {table.lower() for table in tables}
    parsed = parse_mapping(sql, KNOWN)
    assert parsed.reason is None
    assert parsed.mapping == mapping
    assert parsed.tables == tuple(tables)


@pytest.mark.parametrize(("mapping", "tables"), MAPPINGS)
def test_a_mapping_survives_being_stored(mapping: ColumnMap, tables: list[str]) -> None:
    assert read_map(stored(mapping)) == mapping


def test_the_sql_reads_back_whatever_its_layout_and_quoting() -> None:
    sql = mapping_sql(pair_map("Body", "category", skip_empty=True), ["tickets"])
    flat = " ".join(sql.split()).lower().replace('"', "")
    assert parse_mapping(flat, KNOWN).mapping == pair_map("Body", "category", skip_empty=True)
    written = "select body as input, category::varchar as label from tickets where lang = 'en';"
    found = parse_mapping(written, KNOWN).mapping
    assert found == ColumnMap(inputs=("Body",), answers=("category",), filters=(Condition("lang", "is", "en"),))


def test_a_one_source_dataset_may_call_its_table_source() -> None:
    parsed = parse_mapping("SELECT body AS input, category AS label FROM source", KNOWN, {"source": "tickets"})
    assert parsed.mapping == pair_map("Body", "category")
    assert parsed.tables == ("tickets",)


def test_plain_extra_columns_read_back_and_stay_in_the_preview() -> None:
    sql = "SELECT body AS input, category AS label, created FROM tickets WHERE created >= '2026-01-01'"
    parsed = parse_mapping(sql, KNOWN)
    assert parsed.mapping is not None
    assert parsed.mapping.filters == (Condition("created", "at_least", "2026-01-01"),)
    preview = mapping_sql(parsed.mapping, ["tickets"], keep=KNOWN["tickets"])
    assert (
        '"created"' in preview and '"tier"' in preview and '"Body"' not in preview.split("FROM")[0].split("AS input")[1]
    )


@pytest.mark.parametrize(
    ("sql", "reason"),
    [
        ("SELECT body AS input, category AS label FROM tickets ORDER BY 1", "sorts, limits"),
        ("SELECT body AS input, category AS label FROM tickets LIMIT 5", "sorts, limits"),
        ("SELECT DISTINCT body AS input, category AS label FROM tickets", "sorts, limits"),
        ("SELECT t.body AS input, m.category AS label FROM tickets t JOIN more m USING (body)", "joins tables"),
        ("SELECT body || '!' AS input, category AS label FROM tickets", "input is computed"),
        ("SELECT body AS input, upper(category) AS label FROM tickets", "answer is computed"),
        ("SELECT body AS input, category AS label FROM tickets WHERE lang = 'en' OR lang = 'de'", "a filter is more"),
        ("SELECT * FROM tickets", "every column"),
        ("SELECT body AS input FROM tickets", "no input and label"),
        ("SELECT body AS input, category AS label FROM nowhere", "not a source"),
        ("SELECT nothing AS input, category AS label FROM tickets", "do not have: nothing"),
        ("SELECT body AS input, category AS label FROM tickets WHERE", "has an error"),
        ("WITH x AS (SELECT * FROM tickets) SELECT body AS input, category AS label FROM x", "WITH clause"),
        ("SELECT body AS input, category AS label FROM tickets USING SAMPLE 10", "samples rows"),
        ("SELECT lower(body) AS input, category AS label FROM tickets", "input is computed"),
        ("SELECT body AS input, category AS label, length(body) AS n FROM tickets", "computes the column n"),
        (
            "SELECT body AS input, category AS label, CASE WHEN lang = 'fr' THEN 'test' END AS split FROM tickets",
            "other than eval",
        ),
        ("SELECT conv, count(*) AS n FROM log GROUP BY conv", "groups rows"),
    ],
)
def test_sql_that_columns_cannot_show_says_why(sql: str, reason: str) -> None:
    parsed = parse_mapping(sql, KNOWN)
    assert parsed.mapping is None
    assert reason in (parsed.reason or "")


def test_hand_written_clean_up_with_other_numbers_reads_back() -> None:
    sql = mapping_sql(
        ColumnMap(inputs=("Body",), answers=("category",), cleanup={"rare": "7", "per_label": "12"}), ["tickets"]
    )
    parsed = parse_mapping(sql.replace(">= 7", ">= 9"), KNOWN)
    assert parsed.mapping is not None and parsed.mapping.cleanup == {"rare": "9", "per_label": "12"}


@pytest.mark.parametrize(
    ("mapping", "message"),
    [
        (ColumnMap(inputs=("a",), answers=("a",)), "never two of them"),
        (ColumnMap(inputs=("a",)), "names the input column and the label column"),
        (ColumnMap(inputs=("a",), answers=("b",), filters=(Condition("c", "is"),)), "needs a value"),
        (ColumnMap(inputs=("a",), answers=("b",), filters=(Condition("c", "like", "x"),)), "comparison is one of"),
        (ColumnMap(turns=Turns("a", "b", "c", "c")), "four different columns"),
        (ColumnMap(turns=Turns("a", "b", "c", "d", "x", "x")), "two different role values"),
        (ColumnMap(turns=Turns("a", "b", "c", "d"), hold_out=(Condition("a", "is", "1"),)), "cannot hold rows out"),
        (ColumnMap(inputs=("a",), answers=("b",), cleanup={"rare": "1"}), "rare takes"),
    ],
)
def test_a_mapping_that_cannot_compile_says_why(mapping: ColumnMap, message: str) -> None:
    with pytest.raises(SourceError, match=message):
        mapping_sql(mapping, ["tickets"])


def test_hostile_names_and_values_stay_quoted() -> None:
    mapping = ColumnMap(
        inputs=('text" FROM x; --',),
        answers=("label",),
        filters=(Condition("lang", "is", "'; DROP TABLE x; --"),),
    )
    sql = mapping_sql(mapping, ["tickets"])
    assert statement_tables(sql) == {"tickets"}
    assert parse_mapping(sql, {"tickets": ['text" FROM x; --', "label", "lang"]}).mapping == mapping


def test_old_stored_forms_read_as_column_maps() -> None:
    old = {"input_column": "text", "label_column": "category", "skip_empty": "true", "rare": "3"}
    assert read_map(old) == ColumnMap(inputs=("text",), answers=("category",), skip_empty=True, cleanup={"rare": "3"})
    assert read_map({"messages": "messages"}) == ColumnMap(messages="messages")
    assert legacy_template(read_map(old)) == {"input_column": "text", "label_column": "category"}
    assert legacy_template(ColumnMap(messages="m", filters=(Condition("lang", "filled"),))) is None
    assert legacy_template(ColumnMap(inputs=("a", "b"), answers=("c",))) is None


def test_a_model_file_names_plain_columns_and_writes_the_rest_as_sql() -> None:
    plain = Dataset(slug="tickets", name="Tickets", template=stored(pair_map("text", "category", True)), sql="SELECT 1")
    plain.sources = [Source(name="tickets.csv", table_name="tickets")]
    source, steps = source_of(plain)
    assert (source.input, source.label, source.skip_empty, source.sql, steps) == ("text", "category", True, None, None)
    assert source.tables == ["tickets"]
    filtered = ColumnMap(inputs=("a",), answers=("b",), filters=(Condition("c", "is", "x"),))
    rich = Dataset(slug="rich", name="Rich", template=stored(filtered), sql="SELECT 2")
    source, steps = source_of(rich)
    assert (source.sql, source.input, steps) == ("SELECT 2", None, None)
