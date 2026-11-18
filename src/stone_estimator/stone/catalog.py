"""Supplier catalog schema and private-data load/save.

Parsed supplier costs are tenant data. They live under
``STONE_ESTIMATOR_DATA_DIR/tenants/<id>/suppliers/``, never in the repo.
"""

from __future__ import annotations

from datetime import date
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from stone_estimator.pipeline.pricebook import PricingConfigError, tenant_dir


class PriceUnit(StrEnum):
    PER_SQ_FT = "per_sq_ft"
    PER_SLAB = "per_slab"
    PER_PIECE = "per_piece"
    UNSPECIFIED = "unspecified"


class CatalogKind(StrEnum):
    MATERIAL = "material"
    FIXTURE = "fixture"


class SupplierCatalogItem(BaseModel):
    """One priced item from a supplier list."""

    category: str
    color_name: str
    thickness: str | None = None
    price_cents: int | None = Field(default=None, description="Default cost used for pricing")
    unit: PriceUnit = PriceUnit.UNSPECIFIED
    unit_as_printed: str | None = None
    supplier_group: str | None = None
    last_column_cents: int | None = None
    bundle_price_cents: int | None = None
    slab_size: str | None = None
    super_jumbo_size: str | None = None
    finish: str | None = None
    color_no: str | None = None
    product_type: str | None = None
    series: str | None = None
    brand: str | None = None
    pattern_available: str | None = None
    crate_price_cents: int | None = None
    slab_price_cents: int | None = Field(
        default=None,
        description="Per-slab price when the list also prints a per-sq-ft price",
    )
    equivalent_cents_per_sq_ft: int | None = Field(
        default=None,
        description="Per-sq-ft equivalent of a per-slab price, from the printed slab size",
    )
    highlight: bool = False
    thickness_inferred: bool = False
    kind: CatalogKind = CatalogKind.MATERIAL
    notes: list[str] = Field(default_factory=list)
    parse_flags: list[str] = Field(default_factory=list)


class SupplierCatalog(BaseModel):
    supplier: str
    effective_date: date
    source_file: str
    price_class: str | None = None
    updated_date: date | None = None
    list_name: str | None = None
    unit_notes: str = ""
    supplier_notes: list[str] = Field(default_factory=list)
    items: list[SupplierCatalogItem] = Field(default_factory=list)
    parse_warnings: list[str] = Field(default_factory=list)
    skipped_count: int = 0
    # Basis-point adjustment applied at budget time, not stored into item prices.
    price_adjustment_bps: int = 0
    # e.g. "possibly_understated" when the printed list may lag current pricing.
    price_caveat: str | None = None
    # Inactive catalogs are kept for comparison and skipped by select_catalog.
    active: bool = True


def suppliers_dir(data_dir: Path, tenant_id: str) -> Path:
    return tenant_dir(data_dir, tenant_id) / "suppliers"


def load_supplier_catalog(data_dir: Path, tenant_id: str, catalog_id: str) -> SupplierCatalog:
    path = suppliers_dir(data_dir, tenant_id) / f"{catalog_id}.yaml"
    if not path.is_file():
        raise PricingConfigError(f"no supplier catalog {catalog_id!r} for tenant {tenant_id!r}")
    return SupplierCatalog.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def save_supplier_catalog(
    data_dir: Path, tenant_id: str, catalog_id: str, catalog: SupplierCatalog
) -> Path:
    dest = suppliers_dir(data_dir, tenant_id)
    dest.mkdir(parents=True, exist_ok=True)
    path = dest / f"{catalog_id}.yaml"
    payload = catalog.model_dump(mode="json")
    path.write_text(
        yaml.safe_dump(payload, sort_keys=False, allow_unicode=True),
        encoding="utf-8",
    )
    return path


def list_supplier_catalogs(data_dir: Path, tenant_id: str) -> list[str]:
    folder = suppliers_dir(data_dir, tenant_id)
    if not folder.is_dir():
        return []
    return sorted(p.stem for p in folder.glob("*.yaml"))


def load_active_catalogs(data_dir: Path, tenant_id: str) -> list[SupplierCatalog]:
    """Load active supplier catalogs for a tenant. Skip unreadable files."""
    catalogs: list[SupplierCatalog] = []
    for catalog_id in list_supplier_catalogs(data_dir, tenant_id):
        try:
            catalog = load_supplier_catalog(data_dir, tenant_id, catalog_id)
        except (PricingConfigError, ValueError, OSError):
            continue
        if catalog.active:
            catalogs.append(catalog)
    return catalogs
