from minibrain.data.sources import filled, wrapped

EMPTY = "label IS NULL OR trim(CAST(label AS VARCHAR)) = ''"
INPUT = "CAST(input AS VARCHAR)"


def rows_of(sql: str) -> str:
    return f"({wrapped(sql)}) AS labelled"


def unanswered_sql(sql: str) -> str:
    return f"SELECT {INPUT} FROM {rows_of(sql)} WHERE ({EMPTY}) AND {filled(INPUT)}"


def answer_length_sql(sql: str) -> str:
    return f"SELECT avg(length(CAST(label AS VARCHAR))) FROM {rows_of(sql)} WHERE NOT ({EMPTY})"
