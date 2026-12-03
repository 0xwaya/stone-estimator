"""Load a tenant price book, branding, and brand files from Postgres when rows exist.

The files stay in ``STONE_ESTIMATOR_DATA_DIR`` (never required in the git repo).
This module prints nothing. Callers that import must print counts only.
A cost-plus block inside a price book payload is internal and must not be
copied into a customer-facing response.
"""

from __future__ import annotations

import logging
import time
from dataclasses import dataclass
from pathlib import Path

import yaml
from pydantic import ValidationError
from sqlalchemy import select
from sqlalchemy.engine.url import make_url
from sqlalchemy.orm import Session

from stone_estimator.config import get_settings
from stone_estimator.db.models import (
    Tenant,
    TenantBrandAssetRow,
    TenantBrandingRow,
    TenantPricebookRow,
)
from stone_estimator.db.repository import create_tenant
from stone_estimator.db.session import (
    get_session_factory,
    open_tenant_session,
    validate_tenant_id,
)
from stone_estimator.pipeline.models import BrandProfile
from stone_estimator.pipeline.pricebook import PriceBook, tenant_dir

logger = logging.getLogger(__name__)

_CACHE_TTL_SECONDS = 180.0
# database url + tenant + kind -> (monotonic time, value or None when no rows)
_CACHE: dict[str, tuple[float, object]] = {}


@dataclass(frozen=True)
class ConfigImportResult:
    """Counts only. Prices, margins, and file paths are intentionally absent."""

    pricebook: bool
    branding: bool
    asset_count: int
    removed: int = 0
    failed: int = 0


class _Miss:
    """Cache miss. Distinct from a cached empty database."""


class _DbError:
    """The database could not be read. Do not cache this."""


_MISS = _Miss()
_DB_ERROR = _DbError()


def import_tenant_config(data_dir: Path, tenant_id: str, session: Session) -> ConfigImportResult:
    """Sync pricebook.yaml, branding.yaml, and brand/ into the bound session.

    The session must already be bound to ``tenant_id``. A missing tenant row
    is created with the id as the name so no shop name is invented here.
    A file that is no longer in the directory is deleted. Unreadable files
    are counted as failed and their previous row is kept. The in-process
    cache for this tenant is cleared.
    """
    tenant_id = validate_tenant_id(tenant_id)
    bound = session.info.get("tenant_id")
    if bound is not None and bound != tenant_id:
        raise PermissionError("session is bound to a different tenant")
    if session.get(Tenant, tenant_id) is None:
        create_tenant(session, tenant_id, tenant_id)

    root = tenant_dir(data_dir, tenant_id)
    failed = 0
    removed = 0
    pricebook = False
    book_path = root / "pricebook.yaml"
    if book_path.is_file():
        try:
            payload = _pricebook_payload(book_path, tenant_id)
        except (OSError, ValueError, yaml.YAMLError, ValidationError):
            failed += 1
        else:
            _upsert_pricebook(session, tenant_id, payload)
            pricebook = True
    else:
        removed += _delete_pricebook(session, tenant_id)

    branding = False
    brand_path = root / "branding.yaml"
    if brand_path.is_file():
        try:
            payload = _branding_payload(brand_path)
        except (OSError, ValueError, yaml.YAMLError, ValidationError):
            failed += 1
        else:
            _upsert_branding(session, tenant_id, payload)
            branding = True
    else:
        removed += _delete_branding(session, tenant_id)

    asset_count, asset_failed, files, keep = _read_assets(root / "brand")
    failed += asset_failed
    for name, content in files.items():
        _upsert_asset(session, tenant_id, name, content)
    removed += _delete_missing_assets(session, tenant_id, keep)
    session.flush()
    invalidate_config_cache(tenant_id)
    return ConfigImportResult(
        pricebook=pricebook,
        branding=branding,
        asset_count=asset_count,
        removed=removed,
        failed=failed,
    )


def invalidate_config_cache(tenant_id: str | None = None) -> None:
    """Drop cached config. Import calls this for the tenant it wrote."""
    if tenant_id is None:
        _CACHE.clear()
        return
    marker = f"\n{tenant_id}\n"
    for key in [key for key in _CACHE if marker in key]:
        _CACHE.pop(key, None)


def pricebook_from_store(tenant_id: str) -> PriceBook | None | _DbError:
    """The stored price book, None when the table has no row, or an error."""
    cached = _cached(tenant_id, "pricebook")
    if cached is not _MISS:
        if isinstance(cached, PriceBook):
            return cached.model_copy(deep=True)
        return cached  # type: ignore[return-value]
    stored = _pricebook_from_database(tenant_id)
    if stored is _DB_ERROR:
        return _DB_ERROR
    _CACHE[_cache_key(tenant_id, "pricebook")] = (time.monotonic(), stored)
    if isinstance(stored, PriceBook):
        return stored.model_copy(deep=True)
    return stored


def branding_from_store(tenant_id: str) -> BrandProfile | None | _DbError:
    """The stored branding profile, None when the table has no row, or an error."""
    cached = _cached(tenant_id, "branding")
    if cached is not _MISS:
        if isinstance(cached, BrandProfile):
            return cached.model_copy(deep=True)
        return cached  # type: ignore[return-value]
    stored = _branding_from_database(tenant_id)
    if stored is _DB_ERROR:
        return _DB_ERROR
    _CACHE[_cache_key(tenant_id, "branding")] = (time.monotonic(), stored)
    if isinstance(stored, BrandProfile):
        return stored.model_copy(deep=True)
    return stored


def brand_files_from_store(tenant_id: str) -> dict[str, bytes] | None:
    """Brand files from the database, or None when there are no rows or it is unreadable.

    None tells the renderer to use the local ``brand/`` directory.
    """
    cached = _cached(tenant_id, "assets")
    if cached is not _MISS:
        if isinstance(cached, dict):
            return dict(cached)
        return None
    stored = _assets_from_database(tenant_id)
    if stored is _DB_ERROR:
        return None
    _CACHE[_cache_key(tenant_id, "assets")] = (time.monotonic(), stored)
    if isinstance(stored, dict):
        return dict(stored)
    return None


def _pricebook_payload(path: Path, tenant_id: str) -> dict:
    book = PriceBook.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    if book.tenant_id != tenant_id:
        raise ValueError("price book tenant_id does not match its directory")
    return book.model_dump(mode="json")


def _branding_payload(path: Path) -> dict:
    profile = BrandProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return profile.model_dump(mode="json")


def _read_assets(folder: Path) -> tuple[int, int, dict[str, bytes], set[str]]:
    """Return (count, failed, name -> bytes, names to keep).

    A file that exists but cannot be read stays in the keep set so a transient
    error does not delete the copy already stored for that name.
    """
    if not folder.is_dir():
        return 0, 0, {}, set()
    present: dict[str, bytes] = {}
    keep: set[str] = set()
    failed = 0
    root = folder.resolve()
    for path in sorted(folder.rglob("*")):
        if not path.is_file():
            continue
        try:
            rel = path.resolve().relative_to(root).as_posix()
        except ValueError:
            failed += 1
            continue
        if not rel or ".." in Path(rel).parts or len(rel) > 200:
            failed += 1
            continue
        keep.add(rel)
        try:
            present[rel] = path.read_bytes()
        except OSError:
            failed += 1
    return len(present), failed, present, keep


def _upsert_pricebook(session: Session, tenant_id: str, payload: dict) -> None:
    row = session.scalar(
        select(TenantPricebookRow).where(TenantPricebookRow.tenant_id == tenant_id)
    )
    if row is None:
        session.add(TenantPricebookRow(tenant_id=tenant_id, payload=payload))
        return
    row.payload = payload
    row.imported_at = _now()


def _upsert_branding(session: Session, tenant_id: str, payload: dict) -> None:
    row = session.scalar(select(TenantBrandingRow).where(TenantBrandingRow.tenant_id == tenant_id))
    if row is None:
        session.add(TenantBrandingRow(tenant_id=tenant_id, payload=payload))
        return
    row.payload = payload
    row.imported_at = _now()


def _upsert_asset(session: Session, tenant_id: str, name: str, content: bytes) -> None:
    row = session.scalar(
        select(TenantBrandAssetRow).where(
            TenantBrandAssetRow.tenant_id == tenant_id,
            TenantBrandAssetRow.asset_name == name,
        )
    )
    if row is None:
        session.add(TenantBrandAssetRow(tenant_id=tenant_id, asset_name=name, content=content))
        return
    row.content = content
    row.imported_at = _now()


def _delete_pricebook(session: Session, tenant_id: str) -> int:
    row = session.scalar(
        select(TenantPricebookRow).where(TenantPricebookRow.tenant_id == tenant_id)
    )
    if row is None:
        return 0
    session.delete(row)
    return 1


def _delete_branding(session: Session, tenant_id: str) -> int:
    row = session.scalar(select(TenantBrandingRow).where(TenantBrandingRow.tenant_id == tenant_id))
    if row is None:
        return 0
    session.delete(row)
    return 1


def _delete_missing_assets(session: Session, tenant_id: str, present: set[str]) -> int:
    rows = list(
        session.scalars(
            select(TenantBrandAssetRow).where(TenantBrandAssetRow.tenant_id == tenant_id)
        )
    )
    removed = 0
    for row in rows:
        if row.asset_name in present:
            continue
        session.delete(row)
        removed += 1
    return removed


def _now():
    from datetime import UTC, datetime

    return datetime.now(UTC)


def _database_is_queryable() -> bool:
    """Skip a SQLite file that does not exist yet, so a read does not create one."""
    try:
        url = make_url(get_settings().database_url)
    except Exception:
        return False
    if url.get_backend_name() != "sqlite":
        return True
    database = url.database
    if not database or database == ":memory:":
        return True
    return Path(database).is_file()


def _cache_key(tenant_id: str, kind: str) -> str:
    return f"{get_settings().database_url}\n{tenant_id}\n{kind}"


def _cached(tenant_id: str, kind: str) -> object:
    try:
        validate_tenant_id(tenant_id)
    except ValueError:
        return None
    if not _database_is_queryable():
        return None
    hit = _CACHE.get(_cache_key(tenant_id, kind))
    if hit is None:
        return _MISS
    stored_at, value = hit
    if time.monotonic() - stored_at > _CACHE_TTL_SECONDS:
        _CACHE.pop(_cache_key(tenant_id, kind), None)
        return _MISS
    return value


def _pricebook_from_database(tenant_id: str) -> PriceBook | None | _DbError:
    if not _database_is_queryable():
        return None
    try:
        validate_tenant_id(tenant_id)
        factory = get_session_factory()
        with open_tenant_session(factory, tenant_id) as session:
            row = session.scalar(
                select(TenantPricebookRow).where(TenantPricebookRow.tenant_id == tenant_id)
            )
            payload = None if row is None else dict(row.payload)
    except Exception:
        logger.info("price book database is not readable; using the file")
        return _DB_ERROR
    if payload is None:
        return None
    try:
        book = PriceBook.model_validate(payload)
    except ValidationError:
        logger.info("stored price book could not be read; using the file")
        return _DB_ERROR
    if book.tenant_id != tenant_id:
        logger.info("stored price book tenant does not match; using the file")
        return _DB_ERROR
    return book


def _branding_from_database(tenant_id: str) -> BrandProfile | None | _DbError:
    if not _database_is_queryable():
        return None
    try:
        validate_tenant_id(tenant_id)
        factory = get_session_factory()
        with open_tenant_session(factory, tenant_id) as session:
            row = session.scalar(
                select(TenantBrandingRow).where(TenantBrandingRow.tenant_id == tenant_id)
            )
            payload = None if row is None else dict(row.payload)
    except Exception:
        logger.info("branding database is not readable; using the file")
        return _DB_ERROR
    if payload is None:
        return None
    try:
        return BrandProfile.model_validate(payload)
    except ValidationError:
        logger.info("stored branding could not be read; using the file")
        return _DB_ERROR


def _assets_from_database(tenant_id: str) -> dict[str, bytes] | None | _DbError:
    if not _database_is_queryable():
        return None
    try:
        validate_tenant_id(tenant_id)
        factory = get_session_factory()
        with open_tenant_session(factory, tenant_id) as session:
            rows = list(
                session.scalars(
                    select(TenantBrandAssetRow).where(TenantBrandAssetRow.tenant_id == tenant_id)
                )
            )
            loaded = {row.asset_name: bytes(row.content) for row in rows}
    except Exception:
        logger.info("brand asset database is not readable; using files")
        return _DB_ERROR
    if not loaded:
        return None
    return loaded
