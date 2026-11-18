"""Request-scoped database sessions, each bound to one tenant."""

import hmac
from collections.abc import Iterator
from dataclasses import dataclass
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

from stone_estimator.config import get_settings
from stone_estimator.db.session import (
    get_session_factory,
    open_tenant_session,
    validate_tenant_id,
)


def tenant_id_from_request(request: Request) -> str:
    raw = request.headers.get("X-Tenant-Id")
    if raw is None or raw.strip() == "":
        raise HTTPException(status_code=400, detail="X-Tenant-Id header is required")
    try:
        return validate_tenant_id(raw.strip())
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc


def get_db(
    tenant_id: Annotated[str, Depends(tenant_id_from_request)],
) -> Iterator[Session]:
    """Yield a transaction bound to the request's tenant.

    ``GET /health`` and ``POST /v1/estimate/check`` do not use this. Quote routes
    use ``require_api_key``, which binds the tenant taken from the API key.
    """
    with open_tenant_session(get_session_factory(), tenant_id) as session:
        yield session


@dataclass
class TenantContext:
    tenant_id: str
    api_key_id: int
    session: Session


def require_api_key(request: Request) -> Iterator[TenantContext]:
    """Resolve ``X-API-Key`` to a tenant and bind that tenant for the transaction.

    A missing, malformed, unknown, or revoked key is the same 401. The plaintext
    key is not logged.
    """
    # Imported here so `python -m stone_estimator.keys` can load. keys imports
    # the db package, and this module is imported while that package loads.
    from stone_estimator.keys import find_active_key, parse_api_key, remember_configured_key

    raw = request.headers.get("X-API-Key")
    if raw is None or not raw.strip():
        raise HTTPException(status_code=401, detail="invalid API key")
    token = raw.strip()
    tenant_id = parse_api_key(token)
    if tenant_id is None:
        raise HTTPException(status_code=401, detail="invalid API key")
    configured = get_settings().api_key
    with open_tenant_session(get_session_factory(), tenant_id) as session:
        if configured is not None and hmac.compare_digest(token.encode(), configured.encode()):
            remember_configured_key(session, token)
        key = find_active_key(session, token)
        if key is None:
            raise HTTPException(status_code=401, detail="invalid API key")
        yield TenantContext(tenant_id=tenant_id, api_key_id=key.id, session=session)
