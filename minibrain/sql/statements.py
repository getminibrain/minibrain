import hashlib
import re
from collections.abc import Iterator
from dataclasses import dataclass

TOKEN = re.compile(
    r"""
    (?P<space>\s+)
    | (?P<line>--(?=[ \t\r\n\f\v]|$)[^\r\n]*)
    | (?P<dashes>--)
    | (?P<block>/\*.*?(?:\*/|\Z))
    | (?P<quoted>'(?:[^']|'')*'|"(?:[^"]|"")*"|`(?:[^`]|``)*`)
    | (?P<bracket>\[[^\[\]]*\])
    | (?P<word>[A-Za-z_][A-Za-z0-9_$]*)
    | (?P<number>[0-9][0-9.eE]*)
    | (?P<symbol>.)
    """,
    re.DOTALL | re.VERBOSE,
)
FENCE = re.compile(r"```[A-Za-z]*[ \t]*\n?(.*?)(?:```|$)", re.DOTALL)
STARTS = frozenset({"select", "with"})
WRITES = frozenset(
    {
        "insert",
        "update",
        "delete",
        "merge",
        "upsert",
        "into",
        "create",
        "drop",
        "alter",
        "truncate",
        "grant",
        "revoke",
        "attach",
        "detach",
        "pragma",
        "vacuum",
        "call",
        "exec",
        "execute",
        "lock",
    }
)
LOCKING = frozenset({"share", "key", "no"})
POSTGRES = "postgres"
MYSQL = "mysql"
SQLITE = "sqlite"
POSTGRES_SIDE_EFFECTS = frozenset(
    {
        "pg_sleep",
        "pg_sleep_for",
        "pg_sleep_until",
        "pg_terminate_backend",
        "pg_cancel_backend",
        "pg_reload_conf",
        "pg_rotate_logfile",
        "pg_read_file",
        "pg_read_binary_file",
        "pg_ls_dir",
        "pg_stat_file",
        "pg_advisory_lock",
        "pg_advisory_xact_lock",
        "pg_notify",
        "pg_promote",
        "pg_import_system_collations",
        "lo_import",
        "lo_export",
        "dblink",
        "dblink_exec",
        "query_to_xml",
        "query_to_xml_and_xmlschema",
        "cursor_to_xml",
        "set_config",
        "nextval",
        "setval",
    }
)
POSTGRES_PREFIXES = (
    "pg_advisory",
    "pg_try_advisory",
    "pg_ls_",
    "pg_read_",
    "pg_file_",
    "pg_create_",
    "pg_drop_",
    "pg_replication_",
    "pg_logical_",
    "pg_switch_",
    "pg_wal_",
    "pg_backup_",
    "pg_start_backup",
    "pg_stop_backup",
    "lo_",
    "dblink",
)
MYSQL_SIDE_EFFECTS = frozenset(
    {
        "sleep",
        "benchmark",
        "load_file",
        "get_lock",
        "release_lock",
        "release_all_locks",
        "master_pos_wait",
        "source_pos_wait",
        "wait_for_executed_gtid_set",
        "wait_until_sql_thread_after_gtids",
        "sys_exec",
        "sys_eval",
    }
)
MYSQL_PREFIXES = ("sys_",)
SQLITE_SIDE_EFFECTS = frozenset({"load_extension", "readfile", "writefile"})
DIALECT_SIDE_EFFECTS = {
    POSTGRES: (POSTGRES_SIDE_EFFECTS, POSTGRES_PREFIXES),
    MYSQL: (MYSQL_SIDE_EFFECTS, MYSQL_PREFIXES),
    SQLITE: (SQLITE_SIDE_EFFECTS, ()),
}
SIDE_EFFECTS = POSTGRES_SIDE_EFFECTS | MYSQL_SIDE_EFFECTS | SQLITE_SIDE_EFFECTS
SIDE_EFFECT_PREFIXES = POSTGRES_PREFIXES + MYSQL_PREFIXES
QUOTES = frozenset({"'", '"', "`"})
NAME_QUOTES = frozenset({'"', "`"})
RUNNING_COMMENTS = ("/*!", "/*m!")
BRACKET_MARKS = ("'", '"', "`", "#", "--", "/*")


class StatementRefused(ValueError):
    pass


@dataclass(frozen=True)
class Token:
    kind: str
    text: str

    @property
    def lowered(self) -> str:
        return self.text.lower()


def tokens(sql: str) -> Iterator[Token]:
    for found in TOKEN.finditer(sql):
        kind = found.lastgroup or "symbol"
        yield Token(kind, found.group())


def code_tokens(sql: str, hash_is_comment: bool = True) -> list[Token]:
    found: list[Token] = []
    for token in tokens(sql):
        if token.kind in ("space", "line"):
            continue
        if token.kind == "block":
            if not closed_comment(token.text):
                raise StatementRefused("a comment is not closed")
            if token.text.lower().startswith(RUNNING_COMMENTS):
                raise StatementRefused("comments that run code (/*! … */) are not allowed")
            if "/*" in token.text[2:-2]:
                raise StatementRefused("nested comments are not allowed, because databases read them apart")
            continue
        if token.kind == "bracket":
            found += bracketed(token.text[1:-1])
            continue
        if token.kind == "dashes":
            raise StatementRefused("write a space after -- in a comment, because databases read it apart")
        if token.kind == "symbol" and token.text == "#" and hash_is_comment:
            raise StatementRefused("# outside quotes is not allowed, because MySQL reads it as a comment")
        if token.kind == "symbol" and token.text in QUOTES:
            raise StatementRefused("a quote is not closed")
        if token.kind == "quoted" and "\\" in token.text:
            raise StatementRefused("backslashes inside quotes are not allowed, because databases read them apart")
        if token.kind == "symbol" and token.text == "$":
            raise StatementRefused("dollar quoting and parameters ($) are not allowed")
        found.append(token)
    return found


def bracketed(inner: str) -> list[Token]:
    if any(mark in inner for mark in BRACKET_MARKS):
        raise StatementRefused("quotes and comments inside [ ] are not allowed: SQLite reads brackets as a name")
    return [Token("symbol", "["), *code_tokens(inner), Token("symbol", "]")]


def closed_comment(text: str) -> bool:
    return len(text) >= 4 and text.endswith("*/")


def stripped_token(found: re.Match[str]) -> str:
    text = found.group()
    if found.lastgroup in ("quoted", "line") or (found.lastgroup == "block" and closed_comment(text)):
        return ""
    return text


def unclosed_comment(sql: str) -> bool:
    return "/*" in TOKEN.sub(stripped_token, sql)


def statement_of(sql: str) -> list[Token]:
    if unclosed_comment(sql):
        raise StatementRefused("a comment is not closed")
    found = code_tokens(sql)
    while found and found[-1].text == ";":
        found.pop()
    if not found:
        raise StatementRefused("the query is empty")
    if any(token.text == ";" for token in found):
        raise StatementRefused("write one query, without a second statement after a semicolon")
    return found


def first_word(found: list[Token]) -> str:
    return next((token.lowered for token in found if token.text != "("), "")


def refusal(found: list[Token], dialect: str | None = None, place: str = "a scored query") -> str | None:
    start = first_word(found)
    if start not in STARTS:
        shown = start.upper() or "nothing"
        return f"only a read-only SELECT runs, and this query starts with {shown}"
    for index, token in enumerate(found):
        following = found[index + 1] if index + 1 < len(found) else None
        called = (following is not None and following.text == "(") or bracket_called(found, index)
        if token.kind == "quoted" and token.text[0] in NAME_QUOTES and called and side_effect(unquoted(token), dialect):
            return f"{unquoted(token)}() is not allowed in {place}"
        if token.kind != "word":
            continue
        word = token.lowered
        if word == "uescape":
            return "UESCAPE is not allowed, because it hides what a quoted name says"
        if word in WRITES:
            return f"only a read-only SELECT runs, and this query has {word.upper()}"
        if word == "for" and following is not None and following.lowered in LOCKING:
            return "only a read-only SELECT runs, and this query locks rows (FOR SHARE)"
        if called and side_effect(word, dialect):
            return f"{word}() is not allowed in {place}"
    return None


def bracket_called(found: list[Token], index: int) -> bool:
    around = [token.text for token in found[index - 1 : index + 3]] if index > 0 else []
    return around[:1] == ["["] and around[2:] == ["]", "("]


def unquoted(token: Token) -> str:
    mark = token.text[0]
    return token.text[1:-1].replace(mark * 2, mark).lower()


def side_effect(name: str, dialect: str | None = None) -> bool:
    names, prefixes = DIALECT_SIDE_EFFECTS.get(dialect or "", (SIDE_EFFECTS, SIDE_EFFECT_PREFIXES))
    return name in names or name.startswith(prefixes)


def without_separators(sql: str) -> str:
    cleaned = sql.strip()
    while cleaned.endswith(";"):
        cleaned = cleaned[:-1].rstrip()
    return cleaned


def balanced(found: list[Token]) -> bool:
    depth = 0
    for token in found:
        depth += {"(": 1, ")": -1}.get(token.text, 0) if token.kind == "symbol" else 0
        if depth < 0:
            return False
    return depth == 0


def source_checked(sql: str, dialect: str) -> str:
    cleaned = without_separators(sql)
    if dialect == MYSQL and any(
        token.kind in ("line", "block", "dashes") or (token.kind == "symbol" and token.text == "#")
        for token in tokens(cleaned)
    ):
        raise StatementRefused("comments are not allowed in a MySQL query")
    if unclosed_comment(cleaned):
        raise StatementRefused("a comment is not closed")
    found = code_tokens(cleaned, hash_is_comment=dialect != POSTGRES)
    if not found:
        raise StatementRefused("the query is empty")
    if any(token.text == ";" for token in found):
        raise StatementRefused("write one query, without a second statement after a semicolon")
    if not balanced(found):
        raise StatementRefused("the brackets in the query do not pair up outside its quotes")
    problem = refusal(found, dialect, "a database source query")
    if problem is not None:
        raise StatementRefused(problem)
    return cleaned


def without_trailing(sql: str) -> str:
    found = list(tokens(sql))
    while found and (found[-1].kind in ("space", "line", "block") or found[-1].text == ";"):
        found.pop()
    return "".join(token.text for token in found).strip()


def checked(sql: str) -> str:
    found = statement_of(sql)
    problem = refusal(found)
    if problem is not None:
        raise StatementRefused(problem)
    return without_trailing(sql)


def ordered(sql: str) -> bool:
    try:
        found = code_tokens(sql)
    except StatementRefused:
        return False
    depth = 0
    for index, token in enumerate(found):
        if token.text == "(":
            depth += 1
        elif token.text == ")":
            depth -= 1
        elif depth == 0 and token.lowered == "order":
            following = found[index + 1] if index + 1 < len(found) else None
            if following is not None and following.lowered == "by":
                return True
    return False


def query_of(answer: str) -> str:
    text = answer.strip()
    fenced = FENCE.search(text)
    if fenced is not None:
        text = fenced.group(1).strip()
    return text.rstrip(";").strip()


def normalized_sql(sql: str) -> str:
    text = query_of(sql)
    try:
        found = code_tokens(text)
    except StatementRefused:
        return " ".join(text.lower().split())
    while found and found[-1].text == ";":
        found.pop()
    return " ".join(token.lowered for token in found)


def query_key(sql: str) -> str:
    return hashlib.sha256(query_of(sql).encode()).hexdigest()


SQL_SHARE = 0.8
SQL_ANSWERS = 10
SQL_BASIS = "the answers are SQL queries"


def reads_as_sql(answer: str) -> bool:
    try:
        checked(query_of(answer))
    except StatementRefused:
        return False
    return True


def sql_answers(answers: list[str]) -> bool:
    found = [answer for answer in answers if answer.strip()]
    return len(found) >= SQL_ANSWERS and sum(reads_as_sql(answer) for answer in found) >= SQL_SHARE * len(found)
