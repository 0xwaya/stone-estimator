"""Load supplier catalogs from Postgres when rows exist, else from YAML.

Supplier costs stay in the database payload or in ``STONE_ESTIMATOR_DATA_DIR``.
This module never formats those costs for a customer-facing page.
"""

from __future__ import annotations

import logging
import re
import time
from dataclasses import dataclass
from pathlib import Path

import yaml
from sqlalchemy import select
from sqlalchemy.orm import Session

from stone_estimator.config import get_settings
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
    scrub_catalog,
)

logger = logging.getLogger(__name__)

_CATALOG_ID = re.compile(r"^[A-Za-z0-9][A-Za-z0-9_-]{0,127}$")
_CACHE_TTL_SECONDS = 180.0
# tenant key -> (monotonic time, parsed catalogs or None when the database has no rows)
_CACHE: dict[str, tuple[float, list[SupplierCatalog] | None]] = {}


@dataclass(frozen=True)
class CatalogImportResult:
    """Counts only. Prices are intentionally absent."""

    catalog_count: int
    item_count: int
    skipped: int
    removed: int = 0


def import_supplier_catalogs(
    data_dir: Path, tenant_id: str, session: Session
) -> CatalogImportResult:
    """Sync ``tenants/<id>/suppliers/*.yaml`` into the bound session.

    The session must already be bound to ``tenant_id``. Missing tenant rows
    are created with the id as the name so no shop name is invented here.
    A row whose catalog id is no longer a file in that directory is deleted.
    Unreadable files are skipped and counted, and their previous row is kept.
    File contents are not returned. The in-process catalog cache for this
    tenant is cleared.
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
    present: set[str] = set()
    for catalog_id in list_supplier_catalogs(data_dir, tenant_id):
        if _CATALOG_ID.fullmatch(catalog_id) is None:
            skipped += 1
            continue
        present.add(catalog_id)
        try:
            catalog = load_supplier_catalog(data_dir, tenant_id, catalog_id)
        except (OSError, ValueError, yaml.YAMLError):
            skipped += 1
            continue
        _upsert(session, tenant_id, catalog_id, catalog)
        catalog_count += 1
        item_count += len(catalog.items)
    removed = _delete_missing(session, tenant_id, present)
    session.flush()
    invalidate_catalog_cache(tenant_id)
    return CatalogImportResult(
        catalog_count=catalog_count,
        item_count=item_count,
        skipped=skipped,
        removed=removed,
    )


def invalidate_catalog_cache(tenant_id: str | None = None) -> None:
    """Drop cached catalogs. Import calls this for the tenant it wrote."""
    if tenant_id is None:
        _CACHE.clear()
        return
    prefix = f"\n{tenant_id}"
    for key in [key for key in _CACHE if key.endswith(prefix)]:
        _CACHE.pop(key, None)


def load_estimate_catalogs(data_dir: Path, tenant_id: str) -> list[SupplierCatalog]:
    """Active catalogs for an estimate.

    Uses the database when it has rows for this tenant. Falls back to YAML
    under ``data_dir`` when the database is missing, empty, or unreadable.
    A successful database read is cached for a few minutes so anonymous
    traffic does not query Postgres on every estimate. A database error is
    not cached and never raises into the estimate page.
    """
    try:
        validate_tenant_id(tenant_id)
    except ValueError:
        return []
    cached = _cached(tenant_id)
    if cached is not _MISS:
        if cached is None:
            return load_active_catalogs(data_dir, tenant_id)
        return _copies(cached)
    stored = _catalogs_from_database(tenant_id)
    if stored is _DB_ERROR:
        return load_active_catalogs(data_dir, tenant_id)
    _CACHE[_cache_key(tenant_id)] = (time.monotonic(), stored)
    if stored is None:
        return load_active_catalogs(data_dir, tenant_id)
    return _copies(stored)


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


class _Miss:
    """Cache miss. Distinct from a cached empty database."""


class _DbError:
    """The database could not be read. Do not cache this."""


_MISS = _Miss()
_DB_ERROR = _DbError()


def _cache_key(tenant_id: str) -> str:
    return f"{get_settings().database_url}\n{tenant_id}"


def _cached(tenant_id: str) -> list[SupplierCatalog] | None | _Miss:
    hit = _CACHE.get(_cache_key(tenant_id))
    if hit is None:
        return _MISS
    stored_at, catalogs = hit
    if time.monotonic() - stored_at > _CACHE_TTL_SECONDS:
        _CACHE.pop(_cache_key(tenant_id), None)
        return _MISS
    return catalogs


def _copies(catalogs: list[SupplierCatalog]) -> list[SupplierCatalog]:
    return [catalog.model_copy(deep=True) for catalog in catalogs]


def _delete_missing(session: Session, tenant_id: str, present: set[str]) -> int:
    rows = list(
        session.scalars(select(SupplierCatalogRow).where(SupplierCatalogRow.tenant_id == tenant_id))
    )
    removed = 0
    for row in rows:
        if row.catalog_id in present:
            continue
        session.delete(row)
        removed += 1
    return removed


def _catalogs_from_database(tenant_id: str) -> list[SupplierCatalog] | None | _DbError:
    """Return active catalogs, None when the table has no rows, or an error.

    None means the database is reachable and this tenant has nothing imported,
    so the caller falls back to files. An error is not cached.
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
        return _DB_ERROR
    if not rows:
        return None
    loaded: list[SupplierCatalog] = []
    active_rows = 0
    for row in rows:
        if not row.active:
            continue
        active_rows += 1
        try:
            loaded.append(scrub_catalog(SupplierCatalog.model_validate(row.payload)))
        except ValueError:
            continue
    if active_rows and not loaded:
        logger.info("supplier catalog rows could not be read; using files")
        return _DB_ERROR
    return loaded
