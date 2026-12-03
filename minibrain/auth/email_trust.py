from sqlalchemy.orm import Session

from minibrain.auth.config import AuthConfig
from minibrain.registry.models import SYSTEM_ACTOR, AuditEvent
from minibrain.registry.settings_store import read, write

TRUST_EMAIL = "auth.oidc.trust_email"
CHANGED = "auth.trust_email"
FROM_FILE = "config file"


def email_trusted(config: AuthConfig) -> bool:
    return config.oidc is not None and config.oidc.trust_email


def audit_email_trust(session: Session, config: AuthConfig) -> None:
    trusted = email_trusted(config)
    before = read(session, TRUST_EMAIL, False) is True
    if trusted == before:
        return
    write(session, TRUST_EMAIL, trusted)
    detail = {"from": before, "to": trusted, "source": FROM_FILE}
    session.add(AuditEvent(actor=SYSTEM_ACTOR, action=CHANGED, target=TRUST_EMAIL, detail=detail))
