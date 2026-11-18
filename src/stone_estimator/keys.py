"""Per-tenant API keys.

A key looks like ``sek.<tenant_id>.<secret>``. The tenant id is part of the key so a
request can bind Postgres row-level security before the lookup. The table stores
``sha256`` of the whole key, never the key. The secret is 256 bits from
``secrets.token_urlsafe``; a password hash would only slow every request.

The management CLI prints the key once, on stdout, after the row commits:

    python -m stone_estimator.keys create --tenant <id> --name <label>
    python -m stone_estimator.keys revoke --tenant <id> --key-id <id>
"""

import argparse
import hashlib
import secrets
import sys
from datetime import UTC, datetime

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError, OperationalError
from sqlalchemy.orm import Session

from stone_estimator.db.models import ApiKeyRow, Tenant
from stone_estimator.db.repository import NotFound
from stone_estimator.db.session import (
    get_session_factory,
    open_tenant_session,
    validate_tenant_id,
)

KEY_SCHEME = "sek"
_SECRET_MIN = 32
_PREFIX_LEN = 8


def hash_api_key(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


def parse_api_key(raw: str) -> str | None:
    """Return the tenant id embedded in a well-formed key, otherwise None."""
    parts = raw.split(".", 2)
    if len(parts) != 3 or parts[0] != KEY_SCHEME:
        return None
    tenant_id, secret = parts[1], parts[2]
    if len(secret) < _SECRET_MIN:
        return None
    try:
        return validate_tenant_id(tenant_id)
    except ValueError:
        return None


def generate_api_key(tenant_id: str) -> str:
    tenant_id = validate_tenant_id(tenant_id)
    return f"{KEY_SCHEME}.{tenant_id}.{secrets.token_urlsafe(32)}"


def issue_api_key(session: Session, tenant_id: str, name: str) -> tuple[ApiKeyRow, str]:
    """Insert a key for this tenant and return the row plus the plaintext key.

    The caller has to be the one who shows the plaintext. This function does not
    print it.
    """
    label = name.strip()
    if not label:
        raise ValueError("name is required")
    tenant_id = validate_tenant_id(tenant_id)
    raw = generate_api_key(tenant_id)
    secret = raw.split(".", 2)[2]
    row = ApiKeyRow(
        tenant_id=tenant_id,
        name=label,
        key_hash=hash_api_key(raw),
        key_prefix=secret[:_PREFIX_LEN],
    )
    session.add(row)
    session.flush()
    return row, raw


def remember_configured_key(session: Session, raw: str) -> None:
    """Store the hash of an environment key when that hash is not already stored.

    The plaintext is not written. A revoked row with the same hash stays revoked.
    """
    from stone_estimator.db.repository import create_tenant

    tenant_id = parse_api_key(raw)
    if tenant_id is None:
        return
    if session.get(Tenant, tenant_id) is None:
        try:
            with session.begin_nested():
                create_tenant(session, tenant_id, tenant_id)
        except IntegrityError:
            pass
    digest = hash_api_key(raw)
    if session.scalar(select(ApiKeyRow).where(ApiKeyRow.key_hash == digest)) is not None:
        return
    secret = raw.split(".", 2)[2]
    try:
        with session.begin_nested():
            session.add(
                ApiKeyRow(
                    tenant_id=tenant_id,
                    name="configured",
                    key_hash=digest,
                    key_prefix=secret[:_PREFIX_LEN],
                )
            )
            session.flush()
    except IntegrityError:
        return


def find_active_key(session: Session, raw: str) -> ApiKeyRow | None:
    """Resolve a key that has not been revoked.

    The session must already be bound to the tenant embedded in the key. A
    missing, malformed, or revoked key all return None.
    """
    tenant_id = parse_api_key(raw)
    if tenant_id is None:
        return None
    bound = session.info.get("tenant_id")
    if bound is not None and bound != tenant_id:
        return None
    row = session.scalar(select(ApiKeyRow).where(ApiKeyRow.key_hash == hash_api_key(raw)))
    if row is None or row.revoked_at is not None or row.tenant_id != tenant_id:
        return None
    return row


def revoke_api_key(session: Session, tenant_id: str, key_id: int) -> ApiKeyRow:
    tenant_id = validate_tenant_id(tenant_id)
    row = session.scalar(
        select(ApiKeyRow).where(ApiKeyRow.tenant_id == tenant_id, ApiKeyRow.id == key_id)
    )
    if row is None:
        raise NotFound(f"api key {key_id}")
    if row.revoked_at is None:
        row.revoked_at = datetime.now(UTC)
        session.flush()
    return row


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Create and revoke tenant API keys.")
    sub = parser.add_subparsers(dest="command", required=True)

    create = sub.add_parser("create", help="Create a key and print it once")
    create.add_argument("--tenant", required=True)
    create.add_argument("--name", required=True, help="Label stored with the key")

    revoke = sub.add_parser("revoke", help="Revoke a key by id")
    revoke.add_argument("--tenant", required=True)
    revoke.add_argument("--key-id", required=True, type=int)

    args = parser.parse_args(argv)
    try:
        if args.command == "create":
            return _create(args.tenant, args.name)
        return _revoke(args.tenant, args.key_id)
    except ValueError as exc:
        print(str(exc), file=sys.stderr)
        return 1
    except OperationalError:
        print("database is not migrated; run alembic upgrade head", file=sys.stderr)
        return 1


def _create(tenant_id: str, name: str) -> int:
    tenant_id = validate_tenant_id(tenant_id)
    label = name.strip()
    if not label:
        print("name is required", file=sys.stderr)
        return 1
    issued: tuple[int, str, str] | None = None
    with open_tenant_session(get_session_factory(), tenant_id) as session:
        if session.get(Tenant, tenant_id) is not None:
            row, raw = issue_api_key(session, tenant_id, label)
            issued = (row.id, row.key_prefix, raw)
    if issued is None:
        print(f"no tenant {tenant_id}", file=sys.stderr)
        return 1
    key_id, prefix, raw = issued
    # Printed only after the insert commits. Stdout is the key alone.
    print(raw)
    print(f"id={key_id} prefix={prefix}", file=sys.stderr)
    print("Store this key now; it will not be shown again.", file=sys.stderr)
    return 0


def _revoke(tenant_id: str, key_id: int) -> int:
    tenant_id = validate_tenant_id(tenant_id)
    found = False
    with open_tenant_session(get_session_factory(), tenant_id) as session:
        if session.get(Tenant, tenant_id) is None:
            print(f"no tenant {tenant_id}", file=sys.stderr)
            return 1
        try:
            revoke_api_key(session, tenant_id, key_id)
            found = True
        except NotFound:
            found = False
    if not found:
        print(f"no api key {key_id}", file=sys.stderr)
        return 1
    print(f"revoked api key {key_id}", file=sys.stderr)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
