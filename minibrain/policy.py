import functools
import logging
import os
import re
from collections.abc import Callable
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import unquote, urlparse

import yaml
from sqlalchemy.orm import Session

from minibrain.models.hub import offline
from minibrain.models.rules import LICENCES, PUBLISHERS, licence_use
from minibrain.registry.models import AuditEvent
from minibrain.registry.settings_store import read, write
from minibrain.settings import home_folder

log = logging.getLogger("minibrain.policy")

PREFIX = "policy."
OTLP_HTTP = "http/protobuf"
HEADER_NAME = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")


class PolicyError(Exception):
    pass


class LockedError(Exception):
    pass


@dataclass(frozen=True)
class Field:
    name: str
    label: str
    description: str
    kind: str
    default: Any
    choices: tuple[str, ...] = ()
    editable: bool = True
    maximum: int | None = None
    minimum: int = 0
    detail: str = ""
    config_only: bool = False
    unit: str = ""

    @property
    def settable(self) -> bool:
        return self.editable and not self.config_only


FIELDS: tuple[Field, ...] = (
    Field(
        "network",
        "Network",
        "Offline blocks every outbound call.",
        "choice",
        "open",
        ("open", "allowlist", "offline"),
        detail="Allowlist only reaches the hosts listed below; Open reaches any.",
    ),
    Field(
        "allowed_hosts",
        "Allowed hosts",
        "Reached when Network is Allowlist.",
        "list",
        [],
        detail="Such as your Hugging Face mirror or bucket.",
    ),
    Field(
        "engine_tls",
        "Engine TLS",
        "Encrypt and check gateway calls to engines on other machines.",
        "bool",
        True,
        detail=(
            "On by default: the coordinator issues each engine on another machine a certificate, and "
            "gateways check it before "
            "they send a prompt. Turn it off only where the network already encrypts traffic, such as a service "
            "mesh. Engines that listen on localhost use plain HTTP either way. Changing it restarts the engines on "
            "other machines."
        ),
    ),
    Field(
        "gateway_stale_hours",
        "Gateway without coordinator",
        "Standalone gateways stop answering after this long alone.",
        "int",
        24,
        maximum=24 * 30,
        minimum=1,
        detail=(
            "A gateway answers from its saved configuration while no coordinator answers it, so keys deleted or "
            "models undeployed meanwhile keep working there until this ends; it then answers 503 until a coordinator "
            "answers again. A coordinator that refuses the gateway's token stops it at once."
        ),
        unit="hours",
    ),
    Field(
        "stream_minutes",
        "Longest call",
        "Gateways end an answer that runs longer than this.",
        "int",
        60,
        maximum=24 * 60,
        minimum=1,
        detail=(
            "It frees the call's place on the gateway and stops its generation. A slow machine may need long for a "
            "long answer, so keep it generous. A client that reads nothing for 60 seconds is ended at once."
        ),
        unit="minutes",
    ),
    Field(
        "load_hold_minutes",
        "Wait for a model to load",
        "Calls to an unloaded On demand model wait this long for it.",
        "int",
        5,
        maximum=60,
        minimum=1,
        detail=(
            "A call to an On demand model that is not loaded waits while it loads, then gets its answer. Past this "
            "long it gets a 503 with Retry-After that says what it waits for, such as a GPU an Always on model holds."
        ),
        unit="minutes",
    ),
    Field(
        "reference_models",
        "Reference models",
        "Score, label and route calls with OpenAI, Anthropic or Google.",
        "bool",
        False,
        detail=(
            "Off by default. When on, admins add reference models with their keys and upstream routes that forward "
            "apps' calls to them, and Builders score them on a model's held-out rows or have them label rows "
            "without answers; those rows and calls are sent to that provider. Every run and every route change is "
            "audited. MINIBRAIN_OFFLINE=1 turns it off."
        ),
    ),
    Field(
        "usage_statistics",
        "Usage statistics",
        "Send anonymous usage counts to minibrain's developers daily.",
        "bool",
        True,
        detail=(
            "The version, operating system, engines and accelerators, counts in ranges and the features in use, "
            "under a random install id; never prompts, answers, data, names, addresses or keys. They go to "
            "getminibrain.com over HTTPS. MINIBRAIN_TELEMETRY=0, telemetry: false in minibrain.yaml, "
            "MINIBRAIN_OFFLINE=1 and the Offline network policy turn them off."
        ),
    ),
    Field(
        "model_sources",
        "Model sources",
        "Approved publishers only, any model, or imported files only.",
        "choice",
        "approved",
        ("approved", "any", "imports"),
    ),
    Field(
        "licence_mode",
        "Allowed licences",
        "Downloads under other licences are refused.",
        "choice",
        "selected",
        ("selected", "all"),
    ),
    Field(
        "licences",
        "Selected licences",
        "Licences reviewed for commercial use.",
        "list",
        sorted(LICENCES),
        tuple(sorted(LICENCES)),
        detail="Non-commercial licences are not offered.",
    ),
    Field(
        "safetensors_only",
        "Safetensors weights only",
        "minibrain never loads pickle weights.",
        "bool",
        True,
        editable=False,
        detail="Pickle weights can run code when loaded.",
    ),
    Field(
        "request_bodies",
        "Request inputs and answers",
        "The default for new models: keep each input and answer.",
        "bool",
        False,
        detail=(
            "The input is the request's last user message. Both are kept with the request log, for feedback by "
            "response ID, distillation and the Requests tab, and deleted with it. Builders change it per model on "
            "its deployment page."
        ),
    ),
    Field(
        "request_bodies_locked",
        "Lock for every model",
        "Every model follows the setting above.",
        "bool",
        False,
        detail="Existing and new models alike; Builders cannot change it per model.",
    ),
    Field(
        "data_folders",
        "Folder sources",
        "Leave empty to allow none.",
        "folders",
        [],
        detail="Folder sources and Delta Lake tables may read these folders and everything under them.",
    ),
    Field(
        "log_retention_days",
        "Log retention",
        "Request logs and idle Playground chats are deleted after this.",
        "int",
        30,
        detail="A Playground chat is idle when it has had no new message for this long.",
        unit="days",
    ),
    Field(
        "key_expiry_days",
        "API key expiry",
        "New API keys expire after this. 0 means never.",
        "int",
        0,
        maximum=3650,
        detail="Existing keys keep their expiry.",
        unit="days",
    ),
    Field(
        "audit_retention_days",
        "Audit log retention",
        "Older audit events are deleted for good. 0 keeps all.",
        "int",
        0,
        detail="Most standards (PCI DSS, SOC 2, ISO 27001) expect at least 365 days.",
        unit="days",
    ),
    Field(
        "session_idle_minutes",
        "Sign-in idle timeout",
        "Sign people out after this long without use.",
        "int",
        8 * 60,
        maximum=90 * 24 * 60,
        detail="0 keeps them signed in until the session lifetime ends.",
        unit="minutes",
    ),
    Field(
        "session_hours",
        "Session lifetime",
        "People sign in again after this, however active.",
        "int",
        7 * 24,
        maximum=24 * 90,
        minimum=1,
        unit="hours",
    ),
    Field(
        "install_name",
        "Install name",
        "Shown under the logo on the sign-in page and in its tab.",
        "text",
        "",
        maximum=60,
        detail="Such as Acme · production, so people can tell installs apart before they sign in. Empty shows none.",
    ),
    Field(
        "default_role",
        "Role for new people",
        "For single sign-on or proxy sign-ins with no mapped group.",
        "choice",
        "none",
        ("none", "viewer", "builder", "admin"),
        detail=(
            "Groups are mapped in minibrain.yaml. With No role, people see Ask an admin for access until an admin "
            "gives them one."
        ),
    ),
    Field(
        "gpu_sharing",
        "GPU sharing",
        "Let engines and jobs share an NVIDIA GPU.",
        "bool",
        False,
        detail=(
            "Off by default: Always on and On demand models take whole GPUs, Fixed is not offered, and every "
            "training, scoring, judging or export job takes a whole GPU. On, a Fixed model reserves the size set on a "
            "shared GPU, On demand models pack onto any GPU with room at their smallest size, and a training run "
            "reserves its plan beside them, so the next version trains beside the live one on one GPU."
        ),
    ),
    Field(
        "coordinator_busy_percent",
        "CPU or memory busy at",
        "Coordinator CPU or memory at or above this share counts as busy.",
        "int",
        90,
        maximum=100,
        minimum=50,
        detail=(
            "Only the coordinator's own machine raises a resource alert: it serves the UI and the API. Machines "
            "in training and serving pools are meant to be busy and never raise one."
        ),
        unit="%",
    ),
    Field(
        "coordinator_busy_minutes",
        "Busy or slow for",
        "Minutes the coordinator is busy or slow before admins are told.",
        "int",
        5,
        maximum=60,
        minimum=1,
        detail="Free disk is checked at once. The API's p95 is measured over this window.",
        unit="minutes",
    ),
    Field(
        "coordinator_disk_free_gb",
        "Free disk below",
        "Free space on any disk minibrain uses. 0 turns it off.",
        "int",
        20,
        maximum=100_000,
        detail=(
            "The coordinator's disks and each joined machine's. Downloads, training checkpoints and dataset versions "
            "fail when a disk fills; with large models, set it above the size of the largest one."
        ),
        unit="GB",
    ),
    Field(
        "coordinator_api_p95_ms",
        "API p95 above",
        "The coordinator's API answer time at p95. 0 turns it off.",
        "int",
        1000,
        maximum=600_000,
        detail="Measured on the coordinator's own GET requests to /api, from arrival to the first byte of the answer.",
        unit="ms",
    ),
    Field(
        "siem_protocol",
        "SIEM export",
        "Send every audit event to your SIEM as syslog.",
        "choice",
        "off",
        ("off", "tls", "tcp", "udp"),
        detail=(
            "RFC 5424 syslog, in order. TLS checks the SIEM's certificate; UDP can lose events without notice. "
            "Off sends nothing."
        ),
    ),
    Field(
        "siem_host",
        "SIEM host",
        "Name or address of the syslog receiver.",
        "host",
        "",
        detail="Audit events go there and nowhere else.",
    ),
    Field(
        "siem_port",
        "SIEM port",
        "0 uses the standard port for the protocol.",
        "int",
        0,
        maximum=65535,
        detail="6514 for TLS, 514 for TCP and UDP.",
    ),
    Field(
        "siem_ca_bundle",
        "SIEM CA bundle",
        "PEM file of the CAs that sign the SIEM's certificate.",
        "text",
        "",
        detail="A file on this server. Empty trusts the system's CAs.",
    ),
    Field(
        "otel_protocol",
        "OpenTelemetry export",
        "Send traces and metrics to your OpenTelemetry collector.",
        "choice",
        "off",
        ("off", OTLP_HTTP),
        detail=(
            "Covers /v1 requests, jobs and workers, over OTLP. They go there and nowhere else, whatever the "
            "network policy, and never carry prompts or answers. Off sends nothing."
        ),
    ),
    Field(
        "otel_endpoint",
        "Collector endpoint",
        "Base URL of the collector's OTLP/HTTP receiver.",
        "url",
        "",
        detail=(
            "Such as https://otel-collector.internal:4318. Traces go to /v1/traces under it and metrics to /v1/metrics."
        ),
    ),
    Field(
        "otel_headers",
        "Collector headers",
        "Sent with every export, as name=value pairs.",
        "headers",
        "",
        detail=(
            "Separate pairs with commas, such as Authorization=Bearer <token>. The values are stored encrypted "
            "and never shown again; only the names are."
        ),
    ),
    Field(
        "otel_service_name",
        "Service name",
        "The service.name on every span and metric.",
        "text",
        "minibrain",
        detail="So the collector can tell installs apart.",
    ),
    Field(
        "otel_ca_bundle",
        "Collector CA bundle",
        "PEM file of the CAs that sign the collector's certificate.",
        "text",
        "",
        detail="A file on this server. Empty trusts the system's CAs.",
    ),
    Field(
        "encryption",
        "Master key",
        "Where the master key that wraps each file's data key lives.",
        "choice",
        "local",
        ("local", "vault", "hsm", "kms", "off"),
        detail=(
            "Files written before a change stay readable; Rotate master key re-wraps them under the new one. Off "
            "writes new files unencrypted."
        ),
    ),
    Field(
        "vault_address",
        "Vault address",
        "Vault's URL, for HashiCorp Vault Transit.",
        "text",
        "",
        detail=(
            "Such as https://vault.internal:8200. minibrain calls it whatever the network policy says, as it does "
            "artifact storage."
        ),
    ),
    Field("vault_mount", "Transit mount", "Path the Transit secrets engine is mounted at.", "text", "transit"),
    Field(
        "vault_key",
        "Transit key",
        "The aes256-gcm96 Transit key that wraps the data keys.",
        "text",
        "minibrain",
    ),
    Field("vault_namespace", "Vault namespace", "Vault Enterprise namespace. Empty for none.", "text", ""),
    Field(
        "vault_auth",
        "Vault sign-in",
        "How minibrain signs in to Vault.",
        "choice",
        "token",
        ("token", "approle"),
        detail=(
            "Token reads MINIBRAIN_VAULT_TOKEN, or the file MINIBRAIN_VAULT_TOKEN_FILE names. AppRole signs in "
            "with the role ID below and the secret ID from MINIBRAIN_VAULT_SECRET_ID or "
            "MINIBRAIN_VAULT_SECRET_ID_FILE."
        ),
    ),
    Field("vault_role_id", "AppRole role ID", "Not a secret: the secret ID stays in the environment.", "text", ""),
    Field("vault_auth_mount", "AppRole mount", "Path the AppRole auth method is mounted at.", "text", "approle"),
    Field(
        "vault_ca_bundle",
        "Vault CA bundle",
        "PEM file of the CAs that sign Vault's certificate.",
        "text",
        "",
        detail="A file on this server. Empty trusts the system's CAs.",
    ),
    Field(
        "hsm_library",
        "PKCS#11 library",
        "PKCS#11 module path, set only in minibrain.yaml or environment.",
        "text",
        "",
        detail=(
            "Set only as policy.hsm_library in minibrain.yaml or MINIBRAIN_POLICY_HSM_LIBRARY, never here: the "
            "server loads this file as code. Such as /usr/lib/softhsm/libsofthsm2.so. The user PIN comes from "
            "MINIBRAIN_HSM_PIN or the file MINIBRAIN_HSM_PIN_FILE names."
        ),
        config_only=True,
    ),
    Field("hsm_token", "HSM token", "Label of the token (partition) that holds the key.", "text", ""),
    Field(
        "hsm_key",
        "HSM key label",
        "Label of the AES-256 keys that wrap the data keys.",
        "text",
        "minibrain-master",
        detail="Each key version has its number as CKA_ID.",
    ),
    Field(
        "kms_key",
        "AWS KMS key",
        "ARN of the symmetric KMS key, or an alias, that wraps data keys.",
        "text",
        "",
        detail=(
            "Credentials come from the server's AWS environment: variables, profile, web identity or instance role."
        ),
    ),
    Field("kms_region", "AWS region", "Region of the key. Empty takes it from the key ARN.", "text", ""),
    Field(
        "kms_endpoint",
        "AWS KMS endpoint",
        "https:// URL of a VPC endpoint for KMS.",
        "text",
        "",
        detail="Empty uses AWS's endpoint for the region.",
    ),
    Field(
        "kms_fips",
        "FIPS endpoints",
        "Call KMS through its FIPS 140 validated endpoint.",
        "bool",
        False,
        detail="kms-fips.<region>.amazonaws.com",
    ),
)

CHOICE_LABELS = {
    "open": "Open",
    "allowlist": "Allowlist",
    "offline": "Offline",
    "approved": "Approved publishers",
    "any": "Any model",
    "imports": "Imports only",
    "selected": "Only selected licences",
    "all": "Any licence",
    "off": "Off",
    "tls": "TLS",
    "tcp": "TCP",
    "udp": "UDP",
    OTLP_HTTP: "OTLP over HTTP (protobuf)",
    "none": "No role",
    "viewer": "Viewer",
    "builder": "Builder",
    "admin": "Admin",
    "local": "Local key file",
    "vault": "HashiCorp Vault Transit",
    "hsm": "PKCS#11 HSM",
    "kms": "AWS KMS",
    "token": "Token",
    "approle": "AppRole",
} | {key: value[0] for key, value in LICENCES.items()}

BY_NAME = {field.name: field for field in FIELDS}
ENV = {field.name: f"MINIBRAIN_POLICY_{field.name.upper()}" for field in FIELDS}
OTEL_ENV = {
    "otel_protocol": "OTEL_EXPORTER_OTLP_PROTOCOL",
    "otel_endpoint": "OTEL_EXPORTER_OTLP_ENDPOINT",
    "otel_headers": "OTEL_EXPORTER_OTLP_HEADERS",
    "otel_service_name": "OTEL_SERVICE_NAME",
    "otel_ca_bundle": "OTEL_EXPORTER_OTLP_CERTIFICATE",
}
OTEL_SIGNAL_ENDPOINTS = ("OTEL_EXPORTER_OTLP_TRACES_ENDPOINT", "OTEL_EXPORTER_OTLP_METRICS_ENDPOINT")
TRUE = {"1", "true", "yes", "on"}
CONFIG_ONLY = "config only"
TELEMETRY_KEY = "telemetry"
TELEMETRY_ENV = "MINIBRAIN_TELEMETRY"
TELEMETRY_OFF = frozenset({"0", "false", "no", "off"})
Sealer = Callable[[str, str], str]


def config_path() -> Path:
    explicit = os.environ.get("MINIBRAIN_CONFIG")
    if explicit:
        return Path(explicit).expanduser()
    return home_folder() / "minibrain.yaml"


def config_file() -> dict[str, Any]:
    path = config_path()
    if not path.is_file():
        return {}
    loaded = yaml.safe_load(path.read_text()) or {}
    return loaded if isinstance(loaded, dict) else {}


def mapping(found: Any) -> dict[str, Any]:
    return found if isinstance(found, dict) else {}


def config_section(name: str) -> dict[str, Any]:
    return mapping(config_file().get(name))


def header_pairs(text: str) -> list[tuple[str, str]]:
    pairs: list[tuple[str, str]] = []
    for item in text.split(","):
        if not item.strip():
            continue
        name, equals, raw = item.partition("=")
        name, raw = name.strip(), raw.strip()
        if not equals or not HEADER_NAME.fullmatch(name) or not raw:
            raise PolicyError("Collector headers are name=value pairs separated by commas, such as X-Tenant=acme")
        found = unquote(raw)
        if any(character in found for character in "\r\n\0"):
            raise PolicyError(f"Collector header {name} cannot contain line breaks")
        pairs.append((name, found))
    return pairs


def header_names(value: Any) -> list[str]:
    return list(value.get("names", [])) if isinstance(value, dict) else []


def plain_url(field: Field, value: Any) -> str:
    text = str(value).strip().rstrip("/")
    if not text:
        return ""
    parsed = urlparse(text)
    if parsed.scheme not in ("http", "https") or not parsed.hostname:
        raise PolicyError(f"{field.label} is an http:// or https:// URL, such as https://otel-collector.internal:4318")
    if parsed.username or parsed.password:
        raise PolicyError(f"{field.label} cannot carry a user name or password; send credentials as headers")
    if parsed.query or parsed.fragment:
        raise PolicyError(f"{field.label} takes no query string or fragment")
    try:
        port = parsed.port
    except ValueError:
        port = 0
    if port == 0:
        raise PolicyError(f"{field.label} has an invalid port")
    return text


def whole_number(field: Field, value: Any) -> int:
    whole = isinstance(value, int | str) or (isinstance(value, float) and value.is_integer())
    if isinstance(value, bool) or not whole:
        raise PolicyError(f"{field.label} is a whole number")
    try:
        return int(value)
    except ValueError as error:
        raise PolicyError(f"{field.label} is a whole number") from error


def list_items(field: Field, value: Any) -> list[Any]:
    if isinstance(value, str):
        return value.split(",")
    if isinstance(value, list) and all(isinstance(item, str | int) and not isinstance(item, bool) for item in value):
        return value
    raise PolicyError(f"{field.label} is a list of names")


def plain_text(field: Field, value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool) or not isinstance(value, str | int | float):
        raise PolicyError(f"{field.label} is a single value")
    return str(value).strip()


def folder_list(field: Field, value: Any) -> list[str]:
    found: list[str] = []
    for item in list_items(field, value):
        path = str(item).strip()
        if not path:
            continue
        if not path.startswith(("/", "~")):
            raise PolicyError(f"{field.label}: {path} is not a full path; start it with /")
        clean = path.rstrip("/") or "/"
        if clean not in found:
            found.append(clean)
    return found


def amount(field: Field, number: int) -> str:
    if not field.unit:
        return str(number)
    return f"{number}{field.unit}" if field.unit == "%" else f"{number} {field.unit}"


def coerce(field: Field, value: Any) -> Any:
    if field.kind in ("url", "host", "text"):
        value = plain_text(field, value)
    if field.kind == "bool":
        if isinstance(value, str):
            return value.strip().lower() in TRUE
        return bool(value)
    if field.kind == "url":
        return plain_url(field, value)
    if field.kind == "headers":
        text = str(value or "").strip()
        return {"names": [name for name, _ in header_pairs(text)], "plain": text}
    if field.kind == "int":
        number = whole_number(field, value)
        if number < field.minimum:
            raise PolicyError(
                f"{field.label} cannot be less than {amount(field, field.minimum)}"
                if field.minimum
                else f"{field.label} cannot be negative"
            )
        if field.maximum is not None and number > field.maximum:
            raise PolicyError(f"{field.label} cannot be more than {amount(field, field.maximum)}")
        return number
    if field.kind == "host":
        host = str(value).strip()
        if any(character.isspace() or character in "/@" for character in host):
            raise PolicyError(f"{field.label} is a host name or address, without a scheme, path or spaces")
        if host.count(":") == 1:
            raise PolicyError(f"{field.label} takes the host alone; the port has its own setting")
        return host
    if field.kind == "text":
        text = str(value).strip()
        if field.maximum is not None and len(text) > field.maximum:
            raise PolicyError(f"{field.label} is at most {field.maximum} characters")
        return text
    if field.kind == "folders":
        return folder_list(field, value)
    if field.kind == "list":
        items = list_items(field, value)
        cleaned = [str(item).strip() for item in items if str(item).strip()]
        unknown = [item for item in cleaned if field.choices and item not in field.choices]
        if unknown:
            raise PolicyError(f"{field.label}: unknown {', '.join(unknown)}")
        return cleaned
    choice = str(value).strip().lower()
    if choice not in field.choices:
        raise PolicyError(f"{field.label} must be one of {', '.join(field.choices)}")
    return choice


def implied_locks(found: dict[str, tuple[str, Any]]) -> dict[str, tuple[str, Any]]:
    if "request_bodies" in found and "request_bodies_locked" not in found:
        return {"request_bodies_locked": (found["request_bodies"][0], True)}
    return {}


def referenced_secret(field: Field, value: Any) -> str:
    keys = set(value) if isinstance(value, dict) else set()
    if len(keys) != 1 or not keys <= {"secret_env", "secret_file"}:
        raise PolicyError(
            f"minibrain.yaml never holds secrets; name {field.label.lower()} with secret_env: NAME or "
            "secret_file: /path, or set OTEL_EXPORTER_OTLP_HEADERS"
        )
    if "secret_env" in value:
        found = os.environ.get(str(value["secret_env"]), "").strip()
        where = f"the environment variable {value['secret_env']}"
    else:
        path = Path(str(value["secret_file"])).expanduser()
        try:
            found = path.read_text().strip() if path.is_file() else ""
        except OSError:
            found = ""
        where = f"the file {path}"
    if not found:
        raise PolicyError(f"{field.label} not found in {where}")
    return found


def from_config(field: Field, value: Any) -> Any:
    return coerce(field, referenced_secret(field, value) if field.kind == "headers" else value)


def telemetry_environment() -> bool | None:
    raw = os.environ.get(TELEMETRY_ENV, "").strip().lower()
    return None if not raw else raw not in TELEMETRY_OFF


def locked_sources() -> dict[str, tuple[str, Any]]:
    found: dict[str, tuple[str, Any]] = {}
    config = config_file()
    for name, value in mapping(config.get("policy")).items():
        if name in BY_NAME:
            found[name] = ("config file", from_config(BY_NAME[name], value))
    if isinstance(config.get(TELEMETRY_KEY), bool):
        found["usage_statistics"] = ("config file", config[TELEMETRY_KEY])
    auth = mapping(config.get("auth"))
    if "default_role" in auth:
        found["default_role"] = ("config file", coerce(BY_NAME["default_role"], auth["default_role"]))
    found |= otel_environment(found)
    for name, variable in ENV.items():
        if os.environ.get(variable):
            found[name] = ("environment", coerce(BY_NAME[name], os.environ[variable]))
    telemetry_env = telemetry_environment()
    if telemetry_env is not None:
        found["usage_statistics"] = ("environment", telemetry_env)
    if offline():
        found["network"] = ("environment", "offline")
        found["reference_models"] = ("environment", False)
        found["usage_statistics"] = ("environment", False)
    return found | implied_locks(found)


@functools.cache
def unsupported_protocol(value: str) -> str:
    log.warning("OTEL_EXPORTER_OTLP_PROTOCOL is %s; minibrain exports only %s, so export stays off", value, OTLP_HTTP)
    return "off"


def otel_value(name: str, raw: str) -> Any:
    if name == "otel_protocol" and raw.strip().lower() not in BY_NAME[name].choices:
        return unsupported_protocol(raw.strip().lower())
    return coerce(BY_NAME[name], raw)


def otel_environment(locked: dict[str, tuple[str, Any]]) -> dict[str, tuple[str, Any]]:
    found: dict[str, tuple[str, Any]] = {}
    for name, variable in OTEL_ENV.items():
        if os.environ.get(variable, "").strip():
            found[name] = ("environment", otel_value(name, os.environ[variable]))
    aimed = "otel_endpoint" in found or any(os.environ.get(variable, "").strip() for variable in OTEL_SIGNAL_ENDPOINTS)
    if aimed and "otel_protocol" not in found and "otel_protocol" not in locked:
        found["otel_protocol"] = ("environment", OTLP_HTTP)
    if os.environ.get("OTEL_SDK_DISABLED", "").strip().lower() in TRUE:
        found["otel_protocol"] = ("environment", "off")
    return found


@dataclass(frozen=True)
class Policy:
    values: dict[str, Any]

    def __getitem__(self, name: str) -> Any:
        return self.values[name]

    def outbound(self, url: str) -> None:
        host = (urlparse(url).hostname or "").lower()
        if self["network"] == "offline":
            raise PolicyError(f"Network policy is Offline: minibrain does not contact {host or url}")
        if self["network"] == "allowlist" and host not in {item.lower() for item in self["allowed_hosts"]}:
            raise PolicyError(f"Network policy is Allowlist and {host} is not on it")

    def outbound_allowed(self, url: str) -> bool:
        try:
            self.outbound(url)
        except PolicyError:
            return False
        return True

    def download(self, repo: str, licence: str, origin: str) -> None:
        sources = self["model_sources"]
        if sources == "imports":
            raise PolicyError("Model sources policy is Imports only: download the files elsewhere and import them")
        if sources == "approved" and (origin != "catalogue" or repo.split("/", 1)[0] not in PUBLISHERS):
            raise PolicyError("Model sources policy allows approved publishers only")
        if self["licence_mode"] == "all" or licence in self["licences"]:
            return
        if licence in LICENCES:
            raise PolicyError(f"Licence {licence} is not on the allowed list")
        raise PolicyError(f"Licence {licence} has not been reviewed; an admin can allow any licence")

    def add_from_hub(self) -> None:
        if self["model_sources"] != "any":
            raise PolicyError("Model sources policy does not allow adding models from Hugging Face")

    def keeps_bodies(self, chosen: bool) -> bool:
        return bool(self["request_bodies"]) if self["request_bodies_locked"] else chosen


def stored(session: Session, field: Field) -> Any:
    return read(session, PREFIX + field.name, field.default) if field.settable else field.default


def value(session: Session, name: str) -> Any:
    locked = locked_sources()
    if name in locked:
        return locked[name][1]
    return stored(session, BY_NAME[name])


def load(session: Session) -> Policy:
    values = {field.name: stored(session, field) for field in FIELDS}
    for name, (_, value) in locked_sources().items():
        values[name] = value
    values["safetensors_only"] = True
    return Policy(values)


def bodies_choice(session: Session, chosen: bool) -> tuple[bool, str | None]:
    policy = load(session)
    if not policy["request_bodies_locked"]:
        return chosen, None
    source = locked_sources().get("request_bodies_locked", ("ui", True))[0]
    return bool(policy["request_bodies"]), source


def choice_of(field: Field, choice: str) -> dict[str, Any]:
    described: dict[str, Any] = {"value": choice, "label": CHOICE_LABELS.get(choice, choice)}
    if field.name == "licences":
        described["use"] = licence_use(choice)
    return described


def shown(field: Field, value: Any) -> Any:
    return header_names(value) if field.kind == "headers" else value


def describe(session: Session) -> list[dict[str, Any]]:
    locked = locked_sources()
    policy = load(session)
    return [
        {
            "name": field.name,
            "label": field.label,
            "description": field.description,
            "detail": field.detail,
            "kind": field.kind,
            "choices": [choice_of(field, choice) for choice in field.choices],
            "maximum": field.maximum,
            "minimum": field.minimum,
            "unit": field.unit,
            "value": shown(field, policy[field.name]),
            "locked": field.name in locked or not field.settable,
            "source": locked[field.name][0] if field.name in locked else unlocked_source(field),
        }
        for field in FIELDS
    ]


def unlocked_source(field: Field) -> str:
    if not field.editable:
        return "built in"
    return CONFIG_ONLY if field.config_only else "ui"


def sealed(field: Field, value: dict[str, Any], seal: Sealer | None) -> dict[str, Any]:
    if not value["plain"]:
        return {"names": [], "sealed": ""}
    if seal is None:
        raise PolicyError(f"{field.label} can only be set where secrets can be encrypted")
    return {"names": value["names"], "sealed": seal(value["plain"], PREFIX + field.name)}


def update(session: Session, name: str, value: Any, actor: str, seal: Sealer | None = None) -> Any:
    field = BY_NAME.get(name)
    if field is None:
        raise PolicyError(f"No policy called {name}")
    if field.config_only:
        raise LockedError(f"{field.label} can only be set in minibrain.yaml or {ENV[name]}, never here")
    if not field.editable or name in locked_sources():
        raise LockedError(f"{field.label} is set by configuration and cannot be changed here")
    before = shown(field, load(session)[name])
    after = coerce(field, value)
    if field.kind == "headers":
        after = sealed(field, after, seal)
    write(session, PREFIX + name, after)
    detail = {"from": before, "to": shown(field, after)}
    session.add(AuditEvent(actor=actor, action="policy.update", target=name, detail=detail))
    return after
