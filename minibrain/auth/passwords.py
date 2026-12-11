import base64
import secrets
import unicodedata
from functools import cache
from importlib.resources import files

from cryptography.exceptions import InvalidKey
from cryptography.hazmat.primitives import hashes
from cryptography.hazmat.primitives.kdf.pbkdf2 import PBKDF2HMAC

SCHEME = "pbkdf2-sha256"
ITERATIONS = 600_000
SALT_BYTES = 16
KEY_BYTES = 32
MIN_LENGTH = 12
MAX_LENGTH = 1024
UNUSED_SALT = bytes(SALT_BYTES)
COMMON_LIST = "common_passwords.txt"
TOO_COMMON = "This password is too common. Choose a less common one"


class PasswordError(Exception):
    pass


def check_strength(password: str) -> None:
    if len(password) < MIN_LENGTH:
        raise PasswordError(f"Use at least {MIN_LENGTH} characters")
    if len(password) > MAX_LENGTH:
        raise PasswordError(f"Use at most {MAX_LENGTH} characters")
    if not password.strip():
        raise PasswordError("A password cannot be only spaces")
    if is_common(password):
        raise PasswordError(TOO_COMMON)


@cache
def common_passwords() -> frozenset[str]:
    text = files("minibrain.auth").joinpath(COMMON_LIST).read_text(encoding="utf-8")
    return frozenset(line for line in text.split("\n") if line)


def is_common(password: str) -> bool:
    return unicodedata.normalize("NFKC", password).casefold() in common_passwords()


def normalized(password: str) -> bytes:
    return unicodedata.normalize("NFKC", password).encode()


def kdf(salt: bytes, iterations: int) -> PBKDF2HMAC:
    return PBKDF2HMAC(algorithm=hashes.SHA256(), length=KEY_BYTES, salt=salt, iterations=iterations)


def encoded(raw: bytes) -> str:
    return base64.urlsafe_b64encode(raw).decode().rstrip("=")


def decoded(text: str) -> bytes:
    return base64.urlsafe_b64decode(text + "=" * (-len(text) % 4))


def hash_password(password: str) -> str:
    salt = secrets.token_bytes(SALT_BYTES)
    key = kdf(salt, ITERATIONS).derive(normalized(password))
    return f"{SCHEME}${ITERATIONS}${encoded(salt)}${encoded(key)}"


def needs_rehash(stored: str | None) -> bool:
    parts = (stored or "").split("$")
    if len(parts) != 4 or parts[0] != SCHEME or not parts[1].isdigit():
        return True
    _, iterations, salt, key = parts
    return int(iterations) < ITERATIONS or len(decoded(salt)) < SALT_BYTES or len(decoded(key)) < KEY_BYTES


def verify_password(password: str, stored: str | None) -> bool:
    parts = (stored or "").split("$")
    if len(parts) != 4 or parts[0] != SCHEME:
        kdf(UNUSED_SALT, ITERATIONS).derive(normalized(password))
        return False
    _, iterations, salt, key = parts
    try:
        kdf(decoded(salt), int(iterations)).verify(normalized(password), decoded(key))
    except InvalidKey:
        return False
    return True
