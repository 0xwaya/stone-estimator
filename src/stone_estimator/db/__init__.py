"""Persistence: SQLAlchemy 2 models and a tenant-scoped repository layer.

Every tenant-scoped table carries ``tenant_id``. Application code reads and writes
through ``TenantRepository``, which applies the tenant filter to every query.
"""

from stone_estimator.db.models import Base, CustomerRow, QuoteRow, Tenant
from stone_estimator.db.repository import TenantRepository, create_tenant
from stone_estimator.db.session import make_engine, make_session_factory

__all__ = [
    "Base",
    "CustomerRow",
    "QuoteRow",
    "Tenant",
    "TenantRepository",
    "create_tenant",
    "make_engine",
    "make_session_factory",
]
