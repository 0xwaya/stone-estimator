"""Supplier catalog schema and private-data load/save.

Parsed supplier costs are tenant data. They live under
``STONE_ESTIMATOR_DATA_DIR/tenants/<id>/suppliers/``, never in the repo.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import Decimal
from enum import StrEnum
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from stone_estimator.pipeline.pricebook import PricingConfigError, tenant_dir


class PriceUnit(StrEnum):
    PER_SQ_FT = "per_sq_ft"
    PER_SLAB = "per_slab"
    PER_BUNDLE = "per_bundle"
    PER_PIECE = "per_piece"
    UNSPECIFIED = "unspecified"


class UnitConfidence(StrEnum):
    """Whether a unit (or size) was printed on the list or inferred later."""

    PRINTED = "printed"
    INFERRED = "inferred"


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
    # Normalized name used only to link the same stone across suppliers.
    # color_name stays exactly as the supplier printed it.
    match_key: str | None = None
    page_number: int | None = None
    unit_confidence: UnitConfidence | None = None
    slab_area_sq_ft: float | None = Field(
        default=None,
        description="Slab area in sq ft when the list prints dimensions or an area",
    )
    equivalent_derivation: str | None = Field(
        default=None,
        description="How equivalent_cents_per_sq_ft was derived; None if not derived",
    )
    comparable_cents_per_sq_ft: int | None = Field(
        default=None,
        description=(
            "Per-sq-ft figure used for tiering after any catalog adjustment; "
            "not a printed price and never a replacement for price_cents"
        ),
    )
    # Stamped by merge_catalog_items; not present on raw imported catalogs.
    source_supplier: str | None = None
    source_effective_date: date | None = None
    source_updated_date: date | None = None
    source_file: str | None = None
    source_list_name: str | None = None
    source_stale: bool = False
    source_price_caveat: str | None = None
    source_price_adjustment_bps: int = 0
    source_unit_assumed: bool = False
    alternate_sources: list[str] = Field(default_factory=list)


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
    # Rows recognized but intentionally left out of the catalog (e.g. Mont porcelain).
    excluded_count: int = 0
    excluded_notes: list[str] = Field(default_factory=list)
    # Basis-point adjustment applied at budget time, not stored into item prices.
    price_adjustment_bps: int = 0
    # e.g. "possibly_understated" when the printed list may lag current pricing.
    price_caveat: str | None = None
    # Inactive catalogs are kept for comparison and skipped by loaders and merge.
    active: bool = True


def suppliers_dir(data_dir: Path, tenant_id: str) -> Path:
    return tenant_dir(data_dir, tenant_id) / "suppliers"


_FORBIDDEN_SUPPLIER = re.compile(r"C\s*&\s*E(?:\s+Granite)?", re.IGNORECASE)


def scrub_supplier_text(value: str) -> str:
    """Map a printed shop name that must not appear to the list's own name."""
    return _FORBIDDEN_SUPPLIER.sub("CitiQuartz", value)


def scrub_catalog(catalog: SupplierCatalog) -> SupplierCatalog:
    """Return a copy whose text fields do not contain the forbidden shop name."""
    return SupplierCatalog.model_validate(_scrub_value(catalog.model_dump(mode="json")))


def _scrub_value(value: object) -> object:
    if isinstance(value, str):
        return scrub_supplier_text(value)
    if isinstance(value, list):
        return [_scrub_value(item) for item in value]
    if isinstance(value, dict):
        return {key: _scrub_value(item) for key, item in value.items()}
    return value


def load_supplier_catalog(data_dir: Path, tenant_id: str, catalog_id: str) -> SupplierCatalog:
    path = suppliers_dir(data_dir, tenant_id) / f"{catalog_id}.yaml"
    if not path.is_file():
        raise PricingConfigError(f"no supplier catalog {catalog_id!r} for tenant {tenant_id!r}")
    catalog = SupplierCatalog.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))
    return scrub_catalog(catalog)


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


# Strip only tags that do not distinguish a color; keep finish/size notes.
_DROP_TAG = re.compile(r"\(\s*new\s*\)", re.IGNORECASE)
_SLAB_DIM = re.compile(
    r"(\d+(?:\.\d+)?)\s*(?:[xX*×]|by)\s*(\d+(?:\.\d+)?)",
)


def normalize_color_name(name: str) -> str:
    """Build a match key from a printed color name.

    Drops only a "(new)" tag. Finish and size notes (honed, leathered,
    super jumbo) stay, so they do not share a key. The stored ``color_name``
    is never changed by this function.
    """
    cleaned = _DROP_TAG.sub(" ", name)
    cleaned = re.sub(r"\s+", " ", cleaned).strip()
    return cleaned.casefold()


def slab_area_from_size(slab_size: str | None) -> float | None:
    """Parse a printed slab size like ``127x64 in`` or ``127*64*3CM`` to sq ft."""
    if not slab_size:
        return None
    match = _SLAB_DIM.search(slab_size.replace('"', " ").replace("''", " "))
    if not match:
        return None
    width = Decimal(match.group(1))
    height = Decimal(match.group(2))
    # Dimensions on these lists are in inches when a unit is printed, and
    # also when a 3cm thickness is tacked on after two inch measurements.
    area = (width * height) / Decimal(144)
    if area <= 0:
        return None
    return float(area)


NEEDS_SIZE_FLAG = "needs_size_from_rep"


def item_needs_size_from_rep(item: SupplierCatalogItem) -> bool:
    """True when a per-slab price has no printed size and cannot be converted.

    A missing size on a per-sq-ft (or unlabeled, assumed per-sq-ft) item is
    normal and is not flagged. The size is left null; it is never guessed.
    """
    if item.unit is not PriceUnit.PER_SLAB:
        return False
    if item.slab_size or item.slab_area_sq_ft or item.equivalent_cents_per_sq_ft:
        return False
    return True


def finalize_item(item: SupplierCatalogItem) -> SupplierCatalogItem:
    """Fill match_key, unit_confidence, and derived area without renaming."""
    updates: dict[str, object] = {}
    if not item.match_key:
        updates["match_key"] = normalize_color_name(item.color_name)
    if item.unit_confidence is None:
        if item.unit is PriceUnit.UNSPECIFIED:
            updates["unit_confidence"] = UnitConfidence.INFERRED
        else:
            updates["unit_confidence"] = UnitConfidence.PRINTED
    if item.slab_size and item.slab_area_sq_ft is None:
        area = slab_area_from_size(item.slab_size)
        if area is not None:
            updates["slab_area_sq_ft"] = area
    if item.equivalent_cents_per_sq_ft is not None and not item.equivalent_derivation:
        updates["equivalent_derivation"] = (
            "per_slab_divided_by_printed_slab_area (inch sides / 144)"
        )
    # Per-slab prices cannot be compared without a printed size. Do not guess
    # a size; flag the item so it can be confirmed with a sales rep.
    candidate = item.model_copy(update=updates) if updates else item
    flags = list(candidate.parse_flags)
    if item_needs_size_from_rep(candidate) and NEEDS_SIZE_FLAG not in flags:
        flags.append(NEEDS_SIZE_FLAG)
        updates["parse_flags"] = flags
    if not updates:
        return item
    return item.model_copy(update=updates)


def finalize_catalog(catalog: SupplierCatalog) -> SupplierCatalog:
    return catalog.model_copy(update={"items": [finalize_item(i) for i in catalog.items]})
