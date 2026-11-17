"""Request-scoped database sessions, each bound to one tenant."""

from collections.abc import Iterator
from typing import Annotated

from fastapi import Depends, HTTPException, Request
from sqlalchemy.orm import Session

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

    Routes that read or write tenant data depend on this. ``GET /health`` and
    ``POST /v1/estimate/check`` do not.
    """
    with open_tenant_session(get_session_factory(), tenant_id) as session:
        yield session
