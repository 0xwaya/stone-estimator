"""Merge active supplier catalogs into one pool for budget tiers.

Edward, Nov 18, 2026: pool every active list for the job's material and
thickness. Do not collapse the same stone across suppliers to one price;
keep every supplier's entry with its own price and link them only by
``match_key``. ``color_name`` stays exactly as printed.
"""

from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from stone_estimator.pipeline.pricebook import PricingConfigError
from stone_estimator.pipeline.pricing import round_cents
from stone_estimator.stone.catalog import (
    CatalogKind,
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    finalize_item,
    normalize_color_name,
)
from stone_estimator.stone.tiers import items_for_slice

BALLPARK_DISCLAIMER = (
    "Ballpark from supplier price lists; prices subject to change; "
    "confirm with supplier before final quote"
)


def apply_price_adjustment(cents: int, bps: int) -> int:
    """Apply a basis-point adjustment to a stored supplier cost.

    Item prices stay as printed. A positive bps raises the cost used
    for budget options (100 bps = 1 percent).
    """
    if not bps:
        return cents
    factor = (Decimal(10000) + Decimal(bps)) / Decimal(10000)
    return round_cents(Decimal(cents) * factor)


def _is_stale(catalog: SupplierCatalog, as_of: date, stale_after_days: int) -> bool:
    latest = catalog.updated_date or catalog.effective_date
    return (as_of - latest) > timedelta(days=stale_after_days)


class SourceListDate(BaseModel):
    """Date of a supplier list that contributed to the merged pool."""

    supplier: str
    effective_date: date
    updated_date: date | None = None
    source_file: str
    list_name: str | None = None
    stale: bool = False
    item_count: int = 0


class MergedPool(BaseModel):
    """Per-sq-ft items from every active supplier, not collapsed."""

    items: list[SupplierCatalogItem] = Field(default_factory=list)
    source_list_dates: list[SourceListDate] = Field(default_factory=list)
    skipped_no_comparable: int = 0


def _category_names(category: str, aliases: dict[str, set[str]] | None) -> set[str]:
    names = {category.lower()}
    if aliases and category.lower() in aliases:
        names |= {n.lower() for n in aliases[category.lower()]}
    return names


def _slice_items(
    catalog: SupplierCatalog,
    category: str,
    thickness: str,
    aliases: dict[str, set[str]] | None,
) -> list[SupplierCatalogItem]:
    items: list[SupplierCatalogItem] = []
    seen: set[tuple[str, str | None, bool, int | None, str | None]] = set()
    for name in _category_names(category, aliases):
        for item in items_for_slice(catalog, name, thickness, include_highlights=True):
            key = (
                item.color_name,
                item.thickness,
                item.highlight,
                item.price_cents,
                item.color_no,
            )
            if key in seen:
                continue
            seen.add(key)
            items.append(item)
    return items


def _base_cents_per_sq_ft(item: SupplierCatalogItem) -> int | None:
    """Unadjusted per-sq-ft figure from the printed price or derived equivalent.

    A missing slab size is not a reason to drop a per-sq-ft (or unlabeled)
    item. Only a per-slab price with no printed size or derived equivalent
    is not comparable.
    """
    if item.equivalent_cents_per_sq_ft is not None:
        return item.equivalent_cents_per_sq_ft
    if item.unit is PriceUnit.PER_SLAB:
        return None
    if item.unit is PriceUnit.PER_PIECE:
        return None
    if item.price_cents is None:
        return None
    return item.price_cents


def _stamp(
    item: SupplierCatalogItem,
    catalog: SupplierCatalog,
    comparable: int,
    stale: bool,
) -> SupplierCatalogItem:
    copy = finalize_item(item).model_copy(deep=True)
    copy.source_supplier = catalog.supplier
    copy.source_effective_date = catalog.effective_date
    copy.source_updated_date = catalog.updated_date
    copy.source_file = catalog.source_file
    copy.source_list_name = catalog.list_name
    copy.source_stale = stale
    copy.source_price_caveat = catalog.price_caveat
    copy.source_price_adjustment_bps = catalog.price_adjustment_bps
    copy.source_unit_assumed = item.unit == PriceUnit.UNSPECIFIED
    # Keep price_cents and equivalent_cents_per_sq_ft as printed/derived.
    copy.comparable_cents_per_sq_ft = comparable
    if not copy.match_key:
        copy.match_key = normalize_color_name(copy.color_name)
    return copy


def _apply_highlight_override(
    items: list[tuple[SupplierCatalog, SupplierCatalogItem, int]],
) -> list[tuple[SupplierCatalog, SupplierCatalogItem, int]]:
    """Within one supplier, a highlight row replaces the full-list row.

    Rows that are not a highlight/full-list pair (different slab sizes or
    codes that still share a match key) are all kept.
    """
    by_key: dict[str, list[tuple[SupplierCatalog, SupplierCatalogItem, int]]] = defaultdict(list)
    for row in items:
        key = row[1].match_key or normalize_color_name(row[1].color_name)
        by_key[key].append(row)
    kept: list[tuple[SupplierCatalog, SupplierCatalogItem, int]] = []
    for group in by_key.values():
        highlights = [r for r in group if r[1].highlight]
        if highlights:
            highlight_sigs = {(r[1].color_no, r[1].slab_size, r[1].finish) for r in highlights}
            kept.extend(highlights)
            for row in group:
                if row[1].highlight:
                    continue
                sig = (row[1].color_no, row[1].slab_size, row[1].finish)
                # A full-list row is replaced unless it is clearly a
                # different product (different code, size, or finish).
                if sig == (None, None, None) or sig in highlight_sigs:
                    continue
                kept.append(row)
        else:
            kept.extend(group)
    return kept


def merge_catalog_items(
    catalogs: list[SupplierCatalog],
    category: str,
    thickness: str,
    *,
    as_of: date | None = None,
    stale_after_days: int = 365,
    aliases: dict[str, set[str]] | None = None,
) -> MergedPool:
    """Merge items for one material/thickness slice across active catalogs.

    The same stone from two suppliers stays as two entries that share a
    ``match_key``. Names are never rewritten.
    """
    as_of = as_of or date.today()
    skipped = 0
    source_counts: dict[str, SourceListDate] = {}
    stamped: list[SupplierCatalogItem] = []

    for catalog in catalogs:
        if not catalog.active:
            continue
        stale = _is_stale(catalog, as_of, stale_after_days)
        slice_items = _slice_items(catalog, category, thickness, aliases)
        ready: list[tuple[SupplierCatalog, SupplierCatalogItem, int]] = []
        for item in slice_items:
            if item.kind == CatalogKind.FIXTURE:
                continue
            base = _base_cents_per_sq_ft(item)
            if base is None:
                skipped += 1
                continue
            comparable = apply_price_adjustment(base, catalog.price_adjustment_bps)
            ready.append((catalog, item, comparable))
        kept = _apply_highlight_override(ready)
        contributed = 0
        for cat, item, comparable in kept:
            stamped.append(_stamp(item, cat, comparable, stale))
            contributed += 1
        if contributed:
            source_counts[catalog.source_file] = SourceListDate(
                supplier=catalog.supplier,
                effective_date=catalog.effective_date,
                updated_date=catalog.updated_date,
                source_file=catalog.source_file,
                list_name=catalog.list_name,
                stale=stale,
                item_count=contributed,
            )

    items = sorted(
        stamped,
        key=lambda i: (
            i.match_key or "",
            i.source_supplier or "",
            i.color_name,
            i.comparable_cents_per_sq_ft or 0,
        ),
    )
    dates = sorted(
        source_counts.values(),
        key=lambda d: (d.effective_date, d.supplier, d.source_file),
        reverse=True,
    )
    return MergedPool(items=items, source_list_dates=dates, skipped_no_comparable=skipped)


def merge_for_request(
    catalogs: list[SupplierCatalog],
    category: str,
    thickness: str,
    *,
    as_of: date | None = None,
    stale_after_days: int = 365,
    aliases: dict[str, set[str]] | None = None,
) -> MergedPool:
    """Merge catalogs for a quote request; raises if the pool is empty."""
    pool = merge_catalog_items(
        catalogs,
        category,
        thickness,
        as_of=as_of,
        stale_after_days=stale_after_days,
        aliases=aliases,
    )
    if not pool.items:
        raise PricingConfigError(
            f"no merged supplier items for category {category!r} at {thickness}"
        )
    return pool
