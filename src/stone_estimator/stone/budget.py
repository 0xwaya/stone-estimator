"""Build good / better / best budget options through the existing cost-plus mode."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from stone_estimator.pipeline.models import PricingMode, Quote, QuoteRequest, ReviewFlag
from stone_estimator.pipeline.pricebook import PriceBook, PricingConfigError
from stone_estimator.pipeline.pricing import job_sq_ft, price_quote, round_cents
from stone_estimator.pipeline.tax import TaxTable
from stone_estimator.stone.catalog import PriceUnit, SupplierCatalog
from stone_estimator.stone.tiers import (
    Tier,
    TierAssignment,
    TierMethod,
    assign_tiers,
    items_for_slice,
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


# Default age after which a supplier list is flagged as stale.
DEFAULT_STALE_AFTER_DAYS = 365

# Category names in a supplier catalog that satisfy a QuoteRequest category.
_CATEGORY_ALIASES: dict[str, set[str]] = {
    "granite": {"granite"},
    "quartz": {"quartz", "engineered_quartz", "one_quartz", "natural_quartz"},
    "quartzite": {"quartzite"},
    "marble": {"marble"},
    "chevron": {"chevron"},
    "other": {"other", "dolomite", "soapstone", "schist", "travertine", "onyx", "precious_stone"},
}


class BudgetOption(BaseModel):
    tier: Tier
    supplier: str
    effective_date: date
    representative_price_cents: int
    unit: str
    example_color: str | None = None
    method: TierMethod
    stale: bool
    quote: Quote
    flags: list[ReviewFlag] = Field(default_factory=list)


class BudgetOptions(BaseModel):
    supplier: str
    effective_date: date
    source_file: str
    method: TierMethod
    stale: bool
    options: list[BudgetOption] = Field(default_factory=list)
    flags: list[ReviewFlag] = Field(default_factory=list)


def _as_of(request: QuoteRequest, as_of: date | None) -> date:
    if as_of is not None:
        return as_of
    return request.quote_date or date.today()


def _is_stale(catalog: SupplierCatalog, as_of: date, stale_after_days: int) -> bool:
    # Prefer the cover date; an update date only refreshes freshness if present.
    start = catalog.updated_date or catalog.effective_date
    return (as_of - start) > timedelta(days=stale_after_days)


def _catalog_categories(request: QuoteRequest, catalog_category: str | None) -> set[str]:
    if catalog_category:
        return {catalog_category.lower()}
    return _CATEGORY_ALIASES.get(request.material_category.value, {request.material_category.value})


def select_catalog(
    catalogs: list[SupplierCatalog],
    request: QuoteRequest,
    *,
    catalog_category: str | None = None,
) -> SupplierCatalog:
    """Pick the newest catalog that has priced items for this job's material.

    When two lists cover the same material, the later effective date wins
    (Daltile March 2026 over Mont November 2025 over Stone Mart September 2025).
    """
    wanted = _catalog_categories(request, catalog_category)
    thickness = request.thickness.lower()
    scored: list[tuple[date, str, SupplierCatalog]] = []
    for catalog in catalogs:
        if not catalog.active:
            continue
        items = [
            i
            for i in catalog.items
            if i.category.lower() in wanted
            and i.price_cents is not None
            and (i.thickness is None or i.thickness.lower() == thickness)
            and not i.highlight
        ]
        # Also accept exact thickness matches only; skip catalogs with no slice.
        exact = [i for i in items if i.thickness is not None and i.thickness.lower() == thickness]
        if not exact and not items:
            continue
        scored.append((catalog.effective_date, catalog.supplier, catalog))
    if not scored:
        raise PricingConfigError(
            f"no supplier catalog covers {request.material_category.value} {request.thickness}"
        )
    scored.sort(key=lambda row: (row[0], row[1]), reverse=True)
    return scored[0][2]


def _material_cost_to_slab(
    request: QuoteRequest,
    assignment: TierAssignment,
    *,
    assume_unlabeled_unit: PriceUnit | None,
) -> tuple[int, int, list[ReviewFlag]]:
    """Turn a representative supplier cost into cost-plus slab inputs."""
    flags: list[ReviewFlag] = []
    unit = assignment.items[0].unit if assignment.items else PriceUnit.UNSPECIFIED
    assumed = False
    if unit is PriceUnit.UNSPECIFIED:
        if assume_unlabeled_unit is None:
            raise PricingConfigError(
                "supplier prices have no printed unit; set assume_unlabeled_unit or "
                "confirm the list"
            )
        unit = assume_unlabeled_unit
        assumed = True
        flags.append(
            ReviewFlag(
                code="sourcing_unit_assumed",
                severity="medium",
                message="The supplier list did not print a price unit; "
                f"{assume_unlabeled_unit.value} was assumed for this budget option.",
            )
        )
    sq_ft = job_sq_ft(request)
    slab_count = request.slab_count or 1
    if unit is PriceUnit.PER_SQ_FT:
        total = round_cents(sq_ft * assignment.representative_price_cents)
        unit_cost = round_cents(Decimal(total) / Decimal(slab_count)) if slab_count else total
        flags.append(
            ReviewFlag(
                code="sourcing_no_waste_factor",
                severity="low",
                message="Budget option uses job square footage times the tier's "
                "representative cost; slab yield and waste are not included yet.",
            )
        )
    elif unit is PriceUnit.PER_SLAB:
        unit_cost = assignment.representative_price_cents
    elif unit is PriceUnit.PER_PIECE:
        raise PricingConfigError("per-piece fixture prices are not used for slab budget options")
    else:
        raise PricingConfigError(f"cannot price budget option with unit {unit}")
    if assumed:
        pass
    return slab_count, unit_cost, flags


def price_budget_options(
    request: QuoteRequest,
    book: PriceBook,
    tax_table: TaxTable,
    catalogs: list[SupplierCatalog] | SupplierCatalog,
    *,
    as_of: date | None = None,
    tier_method: TierMethod | None = None,
    stale_after_days: int = DEFAULT_STALE_AFTER_DAYS,
    catalog_category: str | None = None,
    assume_unlabeled_unit: PriceUnit | None = PriceUnit.PER_SQ_FT,
    include_highlights: bool = False,
) -> BudgetOptions:
    """Price good / better / best options for a job's material.

    Each option is a full ``Quote`` produced by ``price_quote`` in cost-plus
    mode. Existing past-quote tests are unchanged because they do not call this
    function. There is no HTTP route yet; leave ``/v1/estimate/check`` as is.
    """
    if isinstance(catalogs, SupplierCatalog):
        catalogs = [catalogs]
    if not catalogs:
        raise PricingConfigError("no supplier catalogs given")
    day = _as_of(request, as_of)
    catalog = select_catalog(catalogs, request, catalog_category=catalog_category)
    wanted = next(iter(_catalog_categories(request, catalog_category)))
    # Use the catalog's own category name when only one matching category is present.
    matching = {
        i.category
        for i in catalog.items
        if i.category.lower() in _catalog_categories(request, catalog_category)
    }
    slice_category = catalog_category or (next(iter(matching)) if len(matching) == 1 else wanted)
    items = []
    for name in _catalog_categories(request, catalog_category):
        items.extend(
            items_for_slice(catalog, name, request.thickness, include_highlights=include_highlights)
        )
    if not items:
        raise PricingConfigError(
            f"no priced items for {request.material_category.value} {request.thickness} "
            f"in {catalog.supplier}"
        )
    assignments = assign_tiers(
        items, category=slice_category, thickness=request.thickness, method=tier_method
    )
    if not assignments:
        raise PricingConfigError("tier assignment produced no options")
    stale = _is_stale(catalog, day, stale_after_days)
    shared_flags: list[ReviewFlag] = []
    if stale:
        shared_flags.append(
            ReviewFlag(
                code="sourcing_price_stale",
                severity="medium",
                message=(
                    f"{catalog.supplier} prices effective {catalog.effective_date.isoformat()} "
                    f"are older than {stale_after_days} days as of {day.isoformat()}."
                ),
            )
        )
    if catalog.price_caveat == "possibly_understated":
        shared_flags.append(
            ReviewFlag(
                code="sourcing_possibly_understated",
                severity="medium",
                message=(
                    f"{catalog.supplier} prices may be slightly under current cost; "
                    "no automatic adjustment was applied."
                ),
            )
        )
    adjustment_bps = catalog.price_adjustment_bps or 0
    if adjustment_bps:
        shared_flags.append(
            ReviewFlag(
                code="sourcing_price_adjusted",
                severity="low",
                message=(
                    f"{catalog.supplier} representative costs were adjusted by "
                    f"{adjustment_bps} basis points at budget time."
                ),
            )
        )
    options: list[BudgetOption] = []
    for assignment in assignments:
        used = assignment.model_copy()
        if adjustment_bps:
            used.representative_price_cents = apply_price_adjustment(
                assignment.representative_price_cents, adjustment_bps
            )
        slab_count, unit_cost, unit_flags = _material_cost_to_slab(
            request, used, assume_unlabeled_unit=assume_unlabeled_unit
        )
        option_request = request.model_copy(
            update={
                "pricing_mode": PricingMode.COST_PLUS,
                "rate_cents_per_sq_ft": None,
                "slab_count": slab_count,
                "slab_unit_cost_cents": unit_cost,
                "material_name": assignment.example_color or request.material_name,
            }
        )
        quote = price_quote(option_request, book, tax_table)
        flags = list(shared_flags) + unit_flags + list(quote.flags)
        quote = quote.model_copy(update={"flags": flags})
        options.append(
            BudgetOption(
                tier=assignment.tier,
                supplier=catalog.supplier,
                effective_date=catalog.effective_date,
                representative_price_cents=used.representative_price_cents,
                unit=assignment.unit,
                example_color=assignment.example_color,
                method=assignment.method,
                stale=stale,
                quote=quote,
                flags=flags,
            )
        )
    return BudgetOptions(
        supplier=catalog.supplier,
        effective_date=catalog.effective_date,
        source_file=catalog.source_file,
        method=assignments[0].method,
        stale=stale,
        options=options,
        flags=shared_flags,
    )
