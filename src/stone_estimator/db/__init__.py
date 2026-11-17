"""Persistence: SQLAlchemy 2 models, tenant-scoped repository, and Postgres RLS.

Every tenant-scoped table carries ``tenant_id``. Application code reads and writes
through ``TenantRepository``. On Postgres, ``get_db`` binds ``app.tenant_id`` for the
request so row-level security applies even when that repository is bypassed.
"""

from stone_estimator.db.deps import get_db
from stone_estimator.db.models import Base, CustomerRow, QuoteRow, Tenant
from stone_estimator.db.repository import TenantRepository, create_tenant
from stone_estimator.db.session import (
    bind_tenant,
    dispose_engine,
    get_session_factory,
    make_engine,
    make_session_factory,
    open_tenant_session,
)

__all__ = [
    "Base",
    "CustomerRow",
    "QuoteRow",
    "Tenant",
    "TenantRepository",
    "bind_tenant",
    "create_tenant",
    "dispose_engine",
    "get_db",
    "get_session_factory",
    "make_engine",
    "make_session_factory",
    "open_tenant_session",
]
