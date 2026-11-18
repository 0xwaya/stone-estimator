"""Build good / better / best budget options through the existing cost-plus mode."""

from __future__ import annotations

from datetime import date, timedelta
from decimal import Decimal

from pydantic import BaseModel, Field

from stone_estimator.pipeline.models import PricingMode, Quote, QuoteRequest, ReviewFlag
from stone_estimator.pipeline.pricebook import PriceBook, PricingConfigError
from stone_estimator.pipeline.pricing import job_sq_ft, price_quote, round_cents
from stone_estimator.pipeline.tax import TaxTable
from stone_estimator.stone.catalog import (
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    normalize_color_name,
)
from stone_estimator.stone.merge import (
    BALLPARK_DISCLAIMER,
    SourceListDate,
    merge_for_request,
)
from stone_estimator.stone.needs_size import (
    cited_stone_needs_size,
    needs_size_review_flag,
)
from stone_estimator.stone.tiers import (
    Tier,
    TierAssignment,
    TierMethod,
    assign_tiers,
    tier_cents,
)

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


class AlsoAvailable(BaseModel):
    """Another supplier's listing of the same stone (shared match_key).

    ``comparable_cents`` is internal only and must not appear on
    customer-facing check responses.
    """

    supplier: str
    effective_date: date
    page_number: int | None = None
    source_file: str | None = None
    list_name: str | None = None
    printed_name: str
    comparable_cents: int | None = None


class PriceSpread(BaseModel):
    """Internal spread of comparable per-sq-ft cents across suppliers."""

    min_cents: int
    max_cents: int
    supplier_count: int


class BudgetOption(BaseModel):
    tier: Tier
    supplier: str
    effective_date: date
    representative_price_cents: int
    unit: str
    example_color: str | None = None
    page_number: int | None = None
    source_file: str | None = None
    list_name: str | None = None
    color_no: str | None = None
    also_available_from: list[AlsoAvailable] = Field(default_factory=list)
    price_spread: PriceSpread | None = None
    method: TierMethod
    stale: bool
    quote: Quote
    flags: list[ReviewFlag] = Field(default_factory=list)


class BudgetOptions(BaseModel):
    supplier: str
    effective_date: date | None = None
    source_file: str
    method: TierMethod
    stale: bool
    is_ballpark: bool = True
    disclaimer: str = BALLPARK_DISCLAIMER
    source_list_dates: list[SourceListDate] = Field(default_factory=list)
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
    item = assignment.items[0] if assignment.items else None
    # Merged items stamp a per-sq-ft equivalent; use that unit so a
    # per-slab list is not re-interpreted as a whole-slab job cost.
    if assignment.unit == PriceUnit.PER_SQ_FT.value or (
        item is not None and item.equivalent_cents_per_sq_ft is not None
    ):
        unit = PriceUnit.PER_SQ_FT
    elif item is not None:
        unit = item.unit
    else:
        unit = PriceUnit.UNSPECIFIED
    assumed = bool(item is not None and item.source_unit_assumed)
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
    if assumed and unit is not PriceUnit.UNSPECIFIED:
        flags.append(
            ReviewFlag(
                code="sourcing_unit_assumed",
                severity="medium",
                message="The supplier list did not print a price unit; "
                f"{unit.value} was assumed for this budget option.",
            )
        )
    return slab_count, unit_cost, flags


def _example_item(assignment: TierAssignment) -> SupplierCatalogItem | None:
    if not assignment.items:
        return None
    exact = [
        i
        for i in assignment.items
        if i.color_name == assignment.example_color
        and tier_cents(i) == assignment.representative_price_cents
    ]
    if exact:
        return exact[0]
    for item in assignment.items:
        if item.color_name == assignment.example_color:
            return item
    return assignment.items[0]


def _option_source_flags(
    item: SupplierCatalogItem | None,
    *,
    as_of: date,
    stale_after_days: int,
) -> tuple[bool, list[ReviewFlag]]:
    """Per-option stale / caveat / adjustment flags from the example color."""
    flags: list[ReviewFlag] = []
    if item is None:
        return False, flags
    supplier = item.source_supplier or "supplier"
    stale = bool(item.source_stale)
    if stale and item.source_effective_date is not None:
        flags.append(
            ReviewFlag(
                code="sourcing_price_stale",
                severity="medium",
                message=(
                    f"{supplier} prices effective "
                    f"{item.source_effective_date.isoformat()} are older than "
                    f"{stale_after_days} days as of {as_of.isoformat()}."
                ),
            )
        )
    if item.source_price_caveat == "possibly_understated":
        flags.append(
            ReviewFlag(
                code="sourcing_possibly_understated",
                severity="medium",
                message=(
                    f"{supplier} prices may be slightly under current cost; "
                    "no automatic adjustment was applied."
                    if not item.source_price_adjustment_bps
                    else (
                        f"{supplier} prices may be slightly under current cost; "
                        f"a {item.source_price_adjustment_bps} bps adjustment "
                        "was applied."
                    )
                ),
            )
        )
    if item.source_price_adjustment_bps:
        flags.append(
            ReviewFlag(
                code="sourcing_price_adjusted",
                severity="low",
                message=(
                    f"{supplier} representative costs were adjusted by "
                    f"{item.source_price_adjustment_bps} basis points at budget time."
                ),
            )
        )
    return stale, flags


def _same_entry(left: SupplierCatalogItem, right: SupplierCatalogItem) -> bool:
    return (
        (left.source_supplier or "") == (right.source_supplier or "")
        and left.color_name == right.color_name
        and (left.source_file or "") == (right.source_file or "")
        and left.price_cents == right.price_cents
        and left.page_number == right.page_number
        and left.highlight == right.highlight
    )


def _also_available(
    pool_items: list[SupplierCatalogItem], example: SupplierCatalogItem
) -> tuple[list[AlsoAvailable], PriceSpread | None]:
    key = example.match_key or normalize_color_name(example.color_name)
    peers = [
        item
        for item in pool_items
        if (item.match_key or normalize_color_name(item.color_name)) == key
        and not _same_entry(item, example)
    ]
    listings = [example, *peers]
    cents = [c for item in listings if (c := tier_cents(item)) is not None]
    supplier_names = {item.source_supplier for item in listings if item.source_supplier}
    spread = None
    if cents:
        spread = PriceSpread(
            min_cents=min(cents),
            max_cents=max(cents),
            supplier_count=len(supplier_names) or 1,
        )
    also: list[AlsoAvailable] = []
    for item in peers:
        when = item.source_effective_date or example.source_effective_date
        if when is None:
            continue
        also.append(
            AlsoAvailable(
                supplier=item.source_supplier or "unknown",
                effective_date=when,
                page_number=item.page_number,
                source_file=item.source_file,
                list_name=item.source_list_name,
                printed_name=item.color_name,
                comparable_cents=tier_cents(item),
            )
        )
    return also, spread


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
    """Price ballpark good / better / best options from merged supplier lists.

    Every active catalog that covers the job's material and thickness is
    pooled. Tiers are always cost terciles on the merged set so supplier
    group letters are not mixed. Each option is a full ``Quote`` produced
    by ``price_quote`` in cost-plus mode. The main rate-mode quote total
    is not changed by this function. ``include_highlights`` is accepted
    for compatibility; a highlight row already replaces the same
    supplier's full-list row during merge.
    """
    del include_highlights  # merge applies highlight override itself
    if isinstance(catalogs, SupplierCatalog):
        catalogs = [catalogs]
    if not catalogs:
        raise PricingConfigError("no supplier catalogs given")
    day = _as_of(request, as_of)
    if catalog_category:
        merge_category = catalog_category
        aliases = None
    else:
        merge_category = request.material_category.value
        aliases = _CATEGORY_ALIASES
    pool = merge_for_request(
        catalogs,
        merge_category,
        request.thickness,
        as_of=day,
        stale_after_days=stale_after_days,
        aliases=aliases,
    )
    # Force cost terciles on a merged pool so group codes from different
    # suppliers (Mont letters, Daltile Grp, etc.) are not mixed.
    method = tier_method or TierMethod.COST_TERCILES
    assignments = assign_tiers(
        pool.items,
        category=merge_category,
        thickness=request.thickness,
        method=method,
    )
    if not assignments:
        raise PricingConfigError("tier assignment produced no options")

    options: list[BudgetOption] = []
    shared_flags: list[ReviewFlag] = [
        ReviewFlag(
            code="sourcing_ballpark",
            severity="low",
            message=BALLPARK_DISCLAIMER + ".",
        )
    ]
    any_stale = False
    for assignment in assignments:
        example = _example_item(assignment)
        stale, source_flags = _option_source_flags(
            example, as_of=day, stale_after_days=stale_after_days
        )
        any_stale = any_stale or stale
        slab_count, unit_cost, unit_flags = _material_cost_to_slab(
            request, assignment, assume_unlabeled_unit=assume_unlabeled_unit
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
        printed_name = example.color_name if example is not None else assignment.example_color
        option_request = option_request.model_copy(
            update={"material_name": printed_name or request.material_name}
        )
        quote = price_quote(option_request, book, tax_table)
        flags = source_flags + unit_flags + list(quote.flags)
        quote = quote.model_copy(update={"flags": flags})
        supplier = example.source_supplier if example and example.source_supplier else "merged"
        effective = (
            example.source_effective_date
            if example is not None and example.source_effective_date is not None
            else (pool.source_list_dates[0].effective_date if pool.source_list_dates else day)
        )
        also: list[AlsoAvailable] = []
        spread: PriceSpread | None = None
        if example is not None:
            also, spread = _also_available(pool.items, example)
        options.append(
            BudgetOption(
                tier=assignment.tier,
                supplier=supplier,
                effective_date=effective,
                representative_price_cents=assignment.representative_price_cents,
                unit=assignment.unit,
                example_color=printed_name,
                page_number=example.page_number if example is not None else None,
                source_file=example.source_file if example is not None else None,
                list_name=example.source_list_name if example is not None else None,
                color_no=example.color_no if example is not None else None,
                also_available_from=also,
                price_spread=spread,
                method=assignment.method,
                stale=stale,
                quote=quote,
                flags=flags,
            )
        )
    newest = pool.source_list_dates[0].effective_date if pool.source_list_dates else day
    if any_stale or any(src.stale for src in pool.source_list_dates):
        any_stale = True
        shared_flags.append(
            ReviewFlag(
                code="sourcing_price_stale",
                severity="medium",
                message=(
                    "One or more supplier lists in the merged pool are older than "
                    f"{stale_after_days} days as of {day.isoformat()}."
                ),
            )
        )
    for option in options:
        for flag in option.flags:
            if flag.code in {
                "sourcing_possibly_understated",
                "sourcing_price_adjusted",
            } and flag.code not in {f.code for f in shared_flags}:
                shared_flags.append(flag)
    option_names: list[str] = []
    for option in options:
        if option.example_color:
            option_names.append(option.example_color)
        option_names.extend(alt.printed_name for alt in option.also_available_from)
    if cited_stone_needs_size(request, catalogs, option_names=option_names):
        flag = needs_size_review_flag()
        shared_flags.append(flag)
        for option in options:
            if flag.code not in {f.code for f in option.flags}:
                option.flags.append(flag)
                option.quote = option.quote.model_copy(
                    update={"flags": list(option.quote.flags) + [flag]}
                )

    return BudgetOptions(
        supplier="merged",
        effective_date=newest,
        source_file="merged",
        method=assignments[0].method,
        stale=any_stale,
        is_ballpark=True,
        disclaimer=BALLPARK_DISCLAIMER,
        source_list_dates=pool.source_list_dates,
        options=options,
        flags=shared_flags,
    )
