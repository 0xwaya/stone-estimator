"""Load supplier catalogs from Postgres when rows exist, else from YAML.

Supplier costs stay in the database payload or in ``STONE_ESTIMATOR_DATA_DIR``.
This module never formats those costs for a customer-facing page.
"""

from __future__ import annotations

import logging
import re
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from stone_estimator.db.models import SupplierCatalogRow, Tenant
from stone_estimator.db.repository import create_tenant
from stone_estimator.db.session import (
    get_session_factory,
    open_tenant_session,
    validate_tenant_id,
)
from stone_estimator.stone.catalog import (
    SupplierCatalog,
    list_supplier_catalogs,
    load_active_catalogs,
    load_supplier_catalog,
)

logger = logging.getLogger(__name__)

_CATALOG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")


@dataclass(frozen=True)
class CatalogImportResult:
    """Counts only. Prices are intentionally absent."""

    catalog_count: int
    item_count: int
    skipped: int


def import_supplier_catalogs(
    data_dir: Path, tenant_id: str, session: Session
) -> CatalogImportResult:
    """Upsert ``tenants/<id>/suppliers/*.yaml`` into the bound session.

    The session must already be bound to ``tenant_id``. Missing tenant rows
    are created with the id as the name so no shop name is invented here.
    Unreadable files are skipped and counted. Their contents are not returned.
    """
    tenant_id = validate_tenant_id(tenant_id)
    bound = session.info.get("tenant_id")
    if bound is not None and bound != tenant_id:
        raise PermissionError("session is bound to a different tenant")
    if session.get(Tenant, tenant_id) is None:
        create_tenant(session, tenant_id, tenant_id)

    catalog_count = 0
    item_count = 0
    skipped = 0
    for catalog_id in list_supplier_catalogs(data_dir, tenant_id):
        if _CATALOG_ID.fullmatch(catalog_id) is None:
            skipped += 1
            continue
        try:
            catalog = load_supplier_catalog(data_dir, tenant_id, catalog_id)
        except (OSError, ValueError, yaml.YAMLError):
            skipped += 1
            continue
        _upsert(session, tenant_id, catalog_id, catalog)
        catalog_count += 1
        item_count += len(catalog.items)
    session.flush()
    return CatalogImportResult(catalog_count=catalog_count, item_count=item_count, skipped=skipped)


def load_estimate_catalogs(data_dir: Path, tenant_id: str) -> list[SupplierCatalog]:
    """Active catalogs for an estimate.

    Uses the database when it has rows for this tenant. Falls back to YAML
    under ``data_dir`` when the database is missing, empty, or unreadable.
    A database error never raises into the estimate page.
    """
    try:
        validate_tenant_id(tenant_id)
    except ValueError:
        return []
    stored = _catalogs_from_database(tenant_id)
    if stored is not None:
        return stored
    return load_active_catalogs(data_dir, tenant_id)


def _upsert(session: Session, tenant_id: str, catalog_id: str, catalog: SupplierCatalog) -> None:
    payload = catalog.model_dump(mode="json")
    row = session.scalar(
        select(SupplierCatalogRow).where(
            SupplierCatalogRow.tenant_id == tenant_id,
            SupplierCatalogRow.catalog_id == catalog_id,
        )
    )
    if row is None:
        session.add(
            SupplierCatalogRow(
                tenant_id=tenant_id,
                catalog_id=catalog_id,
                supplier=catalog.supplier,
                active=catalog.active,
                effective_on=catalog.effective_date,
                payload=payload,
            )
        )
        return
    row.supplier = catalog.supplier
    row.active = catalog.active
    row.effective_on = catalog.effective_date
    row.payload = payload


def _catalogs_from_database(tenant_id: str) -> list[SupplierCatalog] | None:
    """Return active catalogs, or None when the database should not be used.

    None means "fall back to files": no connection, no table, or no rows.
    An empty list means the tenant has rows and none of them are active.
    """
    try:
        factory = get_session_factory()
        with open_tenant_session(factory, tenant_id) as session:
            rows = list(
                session.scalars(
                    select(SupplierCatalogRow).where(SupplierCatalogRow.tenant_id == tenant_id)
                )
            )
    except Exception:
        logger.info("supplier catalog database is not readable; using files")
        return None
    if not rows:
        return None
    loaded: list[SupplierCatalog] = []
    active_rows = 0
    for row in rows:
        if not row.active:
            continue
        active_rows += 1
        try:
            loaded.append(SupplierCatalog.model_validate(row.payload))
        except ValueError:
            continue
    if active_rows and not loaded:
        logger.info("supplier catalog rows could not be read; using files")
        return None
    return loaded
