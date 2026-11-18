"""Assign good / better / best tiers to supplier catalog items."""

from __future__ import annotations

from collections import defaultdict
from enum import StrEnum
from statistics import median

from pydantic import BaseModel, Field

from stone_estimator.stone.catalog import SupplierCatalog, SupplierCatalogItem


def tier_cents(item: SupplierCatalogItem) -> int | None:
    """Price used for good/better/best cuts.

    Per-slab items contribute their per-sq-ft equivalent (from the printed
    slab size) so they can be compared with per-sq-ft lists.
    """
    if item.comparable_cents_per_sq_ft is not None:
        return item.comparable_cents_per_sq_ft
    if item.equivalent_cents_per_sq_ft is not None:
        return item.equivalent_cents_per_sq_ft
    return item.price_cents


class Tier(StrEnum):
    GOOD = "good"
    BETTER = "better"
    BEST = "best"


class TierMethod(StrEnum):
    COST_TERCILES = "cost_terciles"
    SUPPLIER_GROUPS = "supplier_groups"


class TierAssignment(BaseModel):
    tier: Tier
    method: TierMethod
    category: str
    thickness: str | None
    representative_price_cents: int
    unit: str
    item_count: int
    group_codes: list[str] = Field(default_factory=list)
    example_color: str | None = None
    items: list[SupplierCatalogItem] = Field(default_factory=list)


def _priced(items: list[SupplierCatalogItem]) -> list[SupplierCatalogItem]:
    return [i for i in items if tier_cents(i) is not None]


def _median_cents(items: list[SupplierCatalogItem]) -> int:
    return int(median(tier_cents(i) for i in items if tier_cents(i) is not None))


def _example_color(items: list[SupplierCatalogItem], representative: int) -> str | None:
    for item in items:
        if tier_cents(item) == representative:
            return item.color_name
    return items[0].color_name if items else None


def _tercile_cuts(sorted_prices: list[int]) -> tuple[int, int]:
    """Return inclusive upper bounds for the good and better groups.

    Identical prices stay in the same tier. With fewer than three distinct
    prices, later tiers may be empty.
    """
    n = len(sorted_prices)
    if n == 0:
        return 0, 0
    i1 = max(0, (n // 3) - 1) if n >= 3 else 0
    i2 = max(i1, (2 * n // 3) - 1) if n >= 3 else n - 1
    # Snap cuts to the last index that shares that price so a price isn't split.
    cut1 = sorted_prices[i1]
    cut2 = sorted_prices[i2]
    return cut1, cut2


def _assign_by_prices(
    items: list[SupplierCatalogItem],
) -> dict[Tier, list[SupplierCatalogItem]]:
    priced = sorted(_priced(items), key=lambda i: (tier_cents(i) or 0, i.color_name))
    buckets: dict[Tier, list[SupplierCatalogItem]] = {
        Tier.GOOD: [],
        Tier.BETTER: [],
        Tier.BEST: [],
    }
    if not priced:
        return buckets
    prices = [tier_cents(i) or 0 for i in priced]
    if len(set(prices)) == 1:
        buckets[Tier.GOOD] = priced
        return buckets
    cut1, cut2 = _tercile_cuts(prices)
    for item in priced:
        price = tier_cents(item) or 0
        if price <= cut1:
            buckets[Tier.GOOD].append(item)
        elif price <= cut2:
            buckets[Tier.BETTER].append(item)
        else:
            buckets[Tier.BEST].append(item)
    # If a cut left a later tier empty because of ties, leave it empty.
    return buckets


def _assign_by_groups(
    items: list[SupplierCatalogItem],
) -> dict[Tier, list[SupplierCatalogItem]]:
    grouped: dict[str, list[SupplierCatalogItem]] = defaultdict(list)
    ungrouped: list[SupplierCatalogItem] = []
    for item in _priced(items):
        if item.supplier_group:
            grouped[item.supplier_group].append(item)
        else:
            ungrouped.append(item)
    if not grouped:
        return _assign_by_prices(items)
    # Representative price of each supplier group, then tercile the groups.
    reps = []
    for code, group_items in grouped.items():
        reps.append((code, _median_cents(group_items), group_items))
    reps.sort(key=lambda r: (r[1], r[0]))
    prices = [r[1] for r in reps]
    cut1, cut2 = _tercile_cuts(prices)
    buckets: dict[Tier, list[SupplierCatalogItem]] = {
        Tier.GOOD: [],
        Tier.BETTER: [],
        Tier.BEST: [],
    }
    if len(set(prices)) == 1:
        for _, _, group_items in reps:
            buckets[Tier.GOOD].extend(group_items)
    else:
        for _code, price, group_items in reps:
            if price <= cut1:
                buckets[Tier.GOOD].extend(group_items)
            elif price <= cut2:
                buckets[Tier.BETTER].extend(group_items)
            else:
                buckets[Tier.BEST].extend(group_items)
    # Items without a group are slotted by their own price into the same cuts.
    for item in ungrouped:
        price = tier_cents(item) or 0
        if price <= cut1:
            buckets[Tier.GOOD].append(item)
        elif price <= cut2:
            buckets[Tier.BETTER].append(item)
        else:
            buckets[Tier.BEST].append(item)
    return buckets


def preferred_method(items: list[SupplierCatalogItem], requested: TierMethod | None) -> TierMethod:
    if requested is not None:
        return requested
    if any(i.supplier_group for i in items):
        return TierMethod.SUPPLIER_GROUPS
    return TierMethod.COST_TERCILES


def items_for_slice(
    catalog: SupplierCatalog,
    category: str,
    thickness: str | None,
    *,
    include_highlights: bool = False,
) -> list[SupplierCatalogItem]:
    """Items in a material category, optionally limited to a thickness.

    Highlight (promo) rows are excluded by default so they don't mix with the
    full-list distribution. Inferred thicknesses (flagged on the item) still
    match the requested thickness.
    """
    wanted = category.lower()
    wanted_th = thickness.lower() if thickness else None
    out = []
    for item in catalog.items:
        if item.category.lower() != wanted:
            continue
        if item.highlight and not include_highlights:
            continue
        if wanted_th is not None:
            if item.thickness is not None and item.thickness.lower() != wanted_th:
                continue
            # Unstated thickness is included so lists like Quartz America
            # (thickness not printed) can still form budget options.
        out.append(item)
    return out


def assign_tiers(
    items: list[SupplierCatalogItem],
    *,
    category: str,
    thickness: str | None = None,
    method: TierMethod | None = None,
) -> list[TierAssignment]:
    chosen = preferred_method(items, method)
    if chosen is TierMethod.SUPPLIER_GROUPS:
        buckets = _assign_by_groups(items)
    else:
        buckets = _assign_by_prices(items)
    assignments: list[TierAssignment] = []
    for tier in (Tier.GOOD, Tier.BETTER, Tier.BEST):
        group = buckets[tier]
        if not group:
            continue
        representative = _median_cents(group)
        # Representatives are in per-sq-ft terms when a per-slab equivalent was used.
        if any(i.equivalent_cents_per_sq_ft is not None for i in group):
            unit = "per_sq_ft"
        else:
            unit = group[0].unit.value
        groups = sorted({i.supplier_group for i in group if i.supplier_group})
        assignments.append(
            TierAssignment(
                tier=tier,
                method=chosen,
                category=category,
                thickness=thickness,
                representative_price_cents=representative,
                unit=unit,
                item_count=len(group),
                group_codes=groups,
                example_color=_example_color(group, representative),
                items=group,
            )
        )
    return assignments
