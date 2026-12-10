from collections.abc import Sequence
from dataclasses import dataclass
from datetime import datetime, timedelta

from cryptography import x509
from cryptography.exceptions import InvalidSignature
from cryptography.hazmat.primitives import hashes, serialization
from cryptography.hazmat.primitives.asymmetric import ec
from cryptography.x509.oid import ExtendedKeyUsageOID, NameOID
from sqlalchemy import ColumnElement, and_, delete, func, or_, select
from sqlalchemy.orm import Session

from minibrain import shared_secrets
from minibrain.auth.join_tokens import refuse
from minibrain.policy import Policy
from minibrain.registry.compute import ENGINE_FRESH, STOPPED
from minibrain.registry.models import SYSTEM_ACTOR, AuditEvent, EngineCertificate, EngineReplica, now
from minibrain.registry.settings_store import read, write
from minibrain.serve.tls import EngineTrust, fingerprint, general_name, host_of, secure, stays_plain
from minibrain.settings import Settings

KEY_NAME = "engine_ca_key"
AUTHORITY = "engine_tls.authority"
REVOKED = "engine_tls.revoked"
LIFETIME = timedelta(days=90)
AUTHORITY_LIFETIME = timedelta(days=3650)
BACKDATE = timedelta(minutes=5)
KEPT_AFTER_EXPIRY = timedelta(days=30)
STARTING = timedelta(minutes=5)
GATEWAY_SOURCE = "gateway token"
ISSUED = "engine_certificate.issue"
REFUSED = "engine_certificate.refused"
REVOKED_ACTION = "engine_certificate.revoke"
CREATED = "engine_certificate.authority"
MACHINE_REMOVED = "machine removed"
ROTATED = "join token rotated"
AUTHORITY_NAME = "minibrain engine CA"
ORGANISATION = "minibrain"
NAME_LIMIT = 64


class CertificateProblem(Exception):
    status = 422


class NameTakenError(CertificateProblem):
    status = 409


@dataclass(frozen=True)
class Authority:
    key: ec.EllipticCurvePrivateKey
    certificate: x509.Certificate

    @property
    def pem(self) -> str:
        return self.certificate.public_bytes(serialization.Encoding.PEM).decode()


@dataclass(frozen=True)
class CertificateAsk:
    engine_id: str
    pool: str
    host: str
    url: str
    csr: str


def key_usage(signs_certificates: bool) -> x509.KeyUsage:
    return x509.KeyUsage(
        digital_signature=not signs_certificates,
        content_commitment=False,
        key_encipherment=False,
        data_encipherment=False,
        key_agreement=False,
        key_cert_sign=signs_certificates,
        crl_sign=signs_certificates,
        encipher_only=False,
        decipher_only=False,
    )


def authority_identifier(authority: Authority) -> x509.AuthorityKeyIdentifier:
    return x509.AuthorityKeyIdentifier.from_issuer_public_key(authority.key.public_key())


def new_authority(moment: datetime) -> Authority:
    key = ec.generate_private_key(ec.SECP256R1())
    name = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, ORGANISATION),
            x509.NameAttribute(NameOID.COMMON_NAME, AUTHORITY_NAME),
        ]
    )
    certificate = (
        x509.CertificateBuilder()
        .subject_name(name)
        .issuer_name(name)
        .public_key(key.public_key())
        .serial_number(x509.random_serial_number())
        .not_valid_before(moment - BACKDATE)
        .not_valid_after(moment + AUTHORITY_LIFETIME)
        .add_extension(x509.BasicConstraints(ca=True, path_length=0), critical=True)
        .add_extension(key_usage(True), critical=True)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key.public_key()), critical=False)
        .add_extension(x509.AuthorityKeyIdentifier.from_issuer_public_key(key.public_key()), critical=False)
        .sign(key, hashes.SHA256())
    )
    return Authority(key, certificate)


def revocation_list(authority: Authority, revoked: Sequence[EngineCertificate], number: int, moment: datetime) -> str:
    builder = (
        x509.CertificateRevocationListBuilder()
        .issuer_name(authority.certificate.subject)
        .last_update(moment - BACKDATE)
        .next_update(authority.certificate.not_valid_after_utc)
        .add_extension(authority_identifier(authority), critical=False)
        .add_extension(x509.CRLNumber(number), critical=False)
    )
    for row in revoked:
        entry = x509.RevokedCertificateBuilder().serial_number(int(row.serial, 16))
        builder = builder.add_revoked_certificate(entry.revocation_date(row.revoked_at or moment).build())
    return builder.sign(authority.key, hashes.SHA256()).public_bytes(serialization.Encoding.PEM).decode()


def stored_authority(session: Session, settings: Settings) -> Authority | None:
    pem = read(session, AUTHORITY)
    key = shared_secrets.stored(session, settings, KEY_NAME) if pem else None
    if not pem or key is None:
        return None
    loaded = serialization.load_pem_private_key(key.encode(), password=None)
    if not isinstance(loaded, ec.EllipticCurvePrivateKey):
        raise CertificateProblem("the stored engine CA key is not an elliptic-curve key")
    return Authority(loaded, x509.load_pem_x509_certificate(str(pem).encode()))


def authority(session: Session, settings: Settings) -> Authority:
    found = stored_authority(session, settings)
    if found is not None:
        return found
    moment = now()
    made = new_authority(moment)
    private = made.key.private_bytes(
        serialization.Encoding.PEM, serialization.PrivateFormat.PKCS8, serialization.NoEncryption()
    )
    shared_secrets.create(session, settings, KEY_NAME, private.decode())
    write(session, AUTHORITY, made.pem)
    write(session, REVOKED, {"pem": revocation_list(made, [], 1, moment), "number": 1})
    expires = made.certificate.not_valid_after_utc.isoformat()
    detail = {"fingerprint": fingerprint(made.certificate), "expires_at": expires}
    session.add(AuditEvent(actor=SYSTEM_ACTOR, action=CREATED, target=AUTHORITY_NAME, detail=detail))
    session.flush()
    return made


def certified_name(url: str) -> str:
    name = host_of(url)
    if not secure(url) or not name:
        raise CertificateProblem("an engine asks for a certificate for its https:// address")
    if stays_plain(url):
        raise CertificateProblem("an engine that listens on localhost serves plain HTTP and needs no certificate")
    if not name.isascii():
        raise CertificateProblem(f"{name} is not an ASCII host name; advertise its punycode form or an address")
    return name


def requested_key(csr: str) -> ec.EllipticCurvePublicKey:
    try:
        request = x509.load_pem_x509_csr(csr.encode())
    except ValueError as error:
        raise CertificateProblem("the certificate request is not a PEM certificate signing request") from error
    try:
        valid = request.is_signature_valid
    except InvalidSignature:
        valid = False
    key = request.public_key()
    if not valid or not isinstance(key, ec.EllipticCurvePublicKey) or not isinstance(key.curve, ec.SECP256R1):
        raise CertificateProblem("the certificate request must be signed by its own P-256 key")
    return key


def holder(session: Session, name: str, pool: str) -> EngineCertificate | None:
    moment = now()
    serving = select(EngineReplica.id).where(
        EngineReplica.id == EngineCertificate.engine_id,
        EngineReplica.state != STOPPED,
        EngineReplica.seen_at >= moment - ENGINE_FRESH,
    )
    live = select(EngineCertificate).where(
        EngineCertificate.name == name,
        EngineCertificate.pool != pool,
        EngineCertificate.revoked_at.is_(None),
        EngineCertificate.expires_at > moment,
        or_(serving.exists(), EngineCertificate.issued_at >= moment - STARTING),
    )
    return session.scalar(live.order_by(EngineCertificate.id).limit(1))


def taken_text(name: str, held: EngineCertificate) -> str:
    return (
        f"the coordinator certified {name} for a live engine on {held.host} in pool {held.pool}, and an "
        f"address serves one pool "
        "at a time; stop that engine or advertise another address for this machine"
    )


def leaf(
    authority: Authority, key: ec.EllipticCurvePublicKey, name: str, pool: str, moment: datetime
) -> x509.Certificate:
    subject = x509.Name(
        [
            x509.NameAttribute(NameOID.ORGANIZATION_NAME, ORGANISATION),
            x509.NameAttribute(NameOID.ORGANIZATIONAL_UNIT_NAME, pool[:NAME_LIMIT]),
            x509.NameAttribute(NameOID.COMMON_NAME, name[:NAME_LIMIT]),
        ]
    )
    expires = min(moment + LIFETIME, authority.certificate.not_valid_after_utc)
    return (
        x509.CertificateBuilder()
        .subject_name(subject)
        .issuer_name(authority.certificate.subject)
        .public_key(key)
        .serial_number(x509.random_serial_number())
        .not_valid_before(moment - BACKDATE)
        .not_valid_after(expires)
        .add_extension(x509.BasicConstraints(ca=False, path_length=None), critical=True)
        .add_extension(key_usage(False), critical=True)
        .add_extension(x509.ExtendedKeyUsage([ExtendedKeyUsageOID.SERVER_AUTH]), critical=False)
        .add_extension(x509.SubjectAlternativeName([general_name(name)]), critical=False)
        .add_extension(x509.SubjectKeyIdentifier.from_public_key(key), critical=False)
        .add_extension(authority_identifier(authority), critical=False)
        .sign(authority.key, hashes.SHA256())
    )


def forget_expired(session: Session) -> None:
    session.execute(delete(EngineCertificate).where(EngineCertificate.expires_at < now() - KEPT_AFTER_EXPIRY))


def issue(session: Session, settings: Settings, asked: CertificateAsk, source: str, address: str | None) -> str:
    name = certified_name(asked.url)
    key = requested_key(asked.csr)
    held = holder(session, name, asked.pool)
    if held is not None:
        problem = taken_text(name, held)
        detail = {"pool": asked.pool, "host": asked.host, "reason": problem, "address": address}
        refuse(session, name, detail, action=REFUSED)
        raise NameTakenError(problem)
    forget_expired(session)
    made = authority(session, settings)
    moment = now()
    certificate = leaf(made, key, name, asked.pool, moment)
    row = EngineCertificate(
        serial=format(certificate.serial_number, "x"),
        fingerprint=fingerprint(certificate),
        pool=asked.pool,
        host=asked.host,
        name=name,
        engine_id=asked.engine_id,
        source=source,
        issued_at=moment,
        expires_at=certificate.not_valid_after_utc,
    )
    session.add(row)
    detail = {
        "pool": asked.pool,
        "host": asked.host,
        "serial": row.serial,
        "fingerprint": row.fingerprint,
        "expires_at": row.expires_at.isoformat(),
        "source": source,
        "address": address,
    }
    session.add(AuditEvent(actor=SYSTEM_ACTOR, action=ISSUED, target=name, detail=detail))
    return certificate.public_bytes(serialization.Encoding.PEM).decode()


def republish(session: Session, settings: Settings) -> None:
    made = stored_authority(session, settings)
    if made is None:
        return
    moment = now()
    live = select(EngineCertificate).where(
        EngineCertificate.revoked_at.is_not(None), EngineCertificate.expires_at > moment
    )
    revoked = list(session.scalars(live.order_by(EngineCertificate.id)))
    current = read(session, REVOKED) or {}
    number = int(current.get("number", 0)) + 1
    write(session, REVOKED, {"pem": revocation_list(made, revoked, number, moment), "number": number})


def revoke(
    session: Session, settings: Settings, which: ColumnElement[bool], reason: str, actor: str, target: str
) -> int:
    found = list(session.scalars(select(EngineCertificate).where(which, EngineCertificate.revoked_at.is_(None))))
    if not found:
        return 0
    moment = now()
    for row in found:
        row.revoked_at = moment
        row.revoked_reason = reason
    session.flush()
    republish(session, settings)
    detail = {"reason": reason, "serials": [row.serial for row in found], "names": sorted({row.name for row in found})}
    session.add(AuditEvent(actor=actor, action=REVOKED_ACTION, target=target, detail=detail))
    return len(found)


def revoke_machine(
    session: Session, settings: Settings, pool: str, host: str, actor: str, approvals: Sequence[str] = ()
) -> int:
    which = or_(
        and_(EngineCertificate.pool == pool, EngineCertificate.host == host),
        and_(EngineCertificate.pool == pool, EngineCertificate.source.in_(approvals)),
    )
    return revoke(session, settings, which, MACHINE_REMOVED, actor, f"{pool}/{host}")


def revoke_issued_by(session: Session, settings: Settings, source: str, actor: str) -> int:
    return revoke(session, settings, EngineCertificate.source == source, ROTATED, actor, source)


def engine_trust(session: Session, policy: Policy) -> EngineTrust:
    revoked = read(session, REVOKED) or {}
    return EngineTrust(
        required=bool(policy["engine_tls"]),
        authority=str(read(session, AUTHORITY) or ""),
        revoked=str(revoked.get("pem") or ""),
    )


@dataclass(frozen=True)
class AuthoritySummary:
    fingerprint: str | None
    expires_at: datetime | None
    live: int


def summary(session: Session) -> AuthoritySummary:
    pem = read(session, AUTHORITY)
    live = select(func.count(EngineCertificate.id)).where(
        EngineCertificate.revoked_at.is_(None), EngineCertificate.expires_at > now()
    )
    count = int(session.scalar(live) or 0)
    if not pem:
        return AuthoritySummary(None, None, count)
    certificate = x509.load_pem_x509_certificate(str(pem).encode())
    return AuthoritySummary(fingerprint(certificate), certificate.not_valid_after_utc, count)
