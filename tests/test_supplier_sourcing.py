"""Supplier catalog parsers, tiering, staleness, and three-option budgets.

All fixture prices are made-up example data, clearly labeled as such.
Real supplier costs are not in this repository.
"""

from datetime import date
from pathlib import Path

from stone_estimator.pipeline.models import PricingMode
from stone_estimator.pipeline.pricebook import PriceBook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.tax import TaxTable
from stone_estimator.stone.budget import (
    price_budget_options,
    select_catalog,
)
from stone_estimator.stone.catalog import (
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    UnitConfidence,
    finalize_item,
    normalize_color_name,
)
from stone_estimator.stone.merge import apply_price_adjustment, merge_catalog_items
from stone_estimator.stone.suppliers import parse_source
from stone_estimator.stone.suppliers.citiquartz import diff_catalogs
from stone_estimator.stone.suppliers.quartz_america import equivalent_cents_per_sq_ft
from stone_estimator.stone.suppliers.stone_mart import overlap_report
from stone_estimator.stone.textio import normalize_pdf_text
from stone_estimator.stone.tiers import Tier, TierMethod, assign_tiers
from tests.conftest import make_request

FIXTURES = Path(__file__).resolve().parent / "fixtures" / "suppliers"


def _parse(adapter: str, name: str, list_kind: str | None = None):
    return parse_source(adapter, FIXTURES / name, list_kind=list_kind)


def test_mont_parser_reads_groups_and_printed_panel_unit() -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    assert catalog.supplier == "Mont Surfaces"
    assert catalog.effective_date == date(2025, 11, 1)
    granite_3 = [i for i in catalog.items if i.category == "granite" and i.thickness == "3cm"]
    assert {i.color_name for i in granite_3} >= {"EXAMPLE BLACK", "EXAMPLE MID", "EXAMPLE GOLD"}
    assert {i.supplier_group for i in granite_3} == {"A", "M", "Z"}
    black_2 = next(
        i for i in catalog.items if i.color_name == "EXAMPLE BLACK" and i.thickness == "2cm"
    )
    assert black_2.price_cents == 1100
    assert black_2.unit is PriceUnit.UNSPECIFIED
    black_3 = next(
        i for i in catalog.items if i.color_name == "EXAMPLE BLACK" and i.thickness == "3cm"
    )
    assert black_3.last_column_cents == 1250
    quartz = next(i for i in catalog.items if i.category == "quartz")
    assert quartz.slab_size == "126X63"
    assert quartz.series == "Basic Series"
    assert quartz.price_cents == 1600


def test_daltile_parser_groups_please_call_and_dedupe() -> None:
    catalog = _parse("daltile", "example-daltile-pricelist.txt")
    assert catalog.supplier == "Daltile"
    assert catalog.effective_date == date(2026, 3, 16)
    assert catalog.price_class == "CTF"
    dark = [i for i in catalog.items if i.color_name == "Example Dark"]
    assert {i.thickness: i.price_cents for i in dark} == {"2cm": 1000, "3cm": 1400}
    soap = [i for i in catalog.items if i.color_name == "Example Soap"]
    assert [i.thickness for i in soap] == ["3cm"]
    beige = next(
        i for i in catalog.items if i.color_name == "Example Beige" and i.thickness == "2cm"
    )
    assert beige.supplier_group == "0"
    assert beige.slab_size == '136" x 79"'
    greys = [i for i in catalog.items if i.color_name == "Example Grey"]
    # The repeated row is dropped; one item remains per thickness.
    assert sorted(i.thickness for i in greys) == ["2cm", "3cm"]
    assert any("repeated rows" in w for w in catalog.parse_warnings)
    assert all(i.unit is PriceUnit.UNSPECIFIED for i in catalog.items)
    gold_2 = next(
        i for i in catalog.items if i.color_name == "Example Gold" and i.thickness == "2cm"
    )
    gold_3 = next(
        i for i in catalog.items if i.color_name == "Example Gold" and i.thickness == "3cm"
    )
    assert gold_2.price_cents == 2200
    assert gold_3.price_cents == 3000
    assert any("kept the highest" in w for w in catalog.parse_warnings)
    assert "duplicate_kept_highest_price" in gold_3.parse_flags
    assert any("2400 cents" in n for n in gold_3.notes)


def test_stone_mart_natural_units_unknown_category_and_footers() -> None:
    text = (FIXTURES / "example-stone-mart-natural.txt").read_text(encoding="utf-8")
    assert "\u200b" in text
    catalog = _parse("stone_mart", "example-stone-mart-natural.txt", list_kind="natural")
    assert catalog.supplier == "Stone Mart"
    assert catalog.effective_date == date(2025, 9, 23)
    assert catalog.updated_date == date(2025, 10, 16)
    assert all(i.unit is PriceUnit.PER_SQ_FT for i in catalog.items if i.price_cents is not None)
    assert all(i.unit_as_printed == "Slab Price / sqft" for i in catalog.items)
    names = {i.color_name: i for i in catalog.items}
    assert "Westbrooke" not in " ".join(names)
    assert names["Alexandria - Quartzite"].category == "quartzite"
    assert names["Alba Venus - Dolomite"].category == "dolomite"
    assert names["Alba Venus - Dolomite"].bundle_price_cents is None
    assert names["No Type Mystery Stone"].category == "unknown"
    # Zero-width spaces are stripped before parsing.
    assert "Example Zero Width Quartzite" in names
    assert names["Example Zero Width Quartzite"].price_cents == 2600
    carrara = names["White Carrara marble DUAL (polished/honed)"]
    assert carrara.price_cents is None
    assert carrara.bundle_price_cents == 2600
    assert "slab_price_unavailable" in carrara.parse_flags
    assert any("$50 delivery" in n for n in catalog.supplier_notes)


def test_stone_mart_quartz_infers_unlabeled_thickness() -> None:
    catalog = _parse("stone_mart", "example-stone-mart-quartz.txt", list_kind="quartz")
    two = next(i for i in catalog.items if "2CM" in i.color_name)
    assert two.thickness == "2cm"
    assert two.thickness_inferred is False
    assert two.brand == "Optra"
    assert two.price_cents == 1200
    unlabeled = next(i for i in catalog.items if i.color_name.startswith("Example Carrara quartz"))
    assert unlabeled.thickness == "3cm"
    assert unlabeled.thickness_inferred is True
    assert "thickness_inferred" in unlabeled.parse_flags
    jewel = next(i for i in catalog.items if "Jewel" in i.color_name)
    assert "jewel_line" in jewel.parse_flags


def test_stone_mart_highlights_keep_both_prices() -> None:
    full = _parse("stone_mart", "example-stone-mart-natural.txt", list_kind="natural")
    highlights = _parse(
        "stone_mart", "example-stone-mart-highlights.txt", list_kind="natural_highlights"
    )
    assert all(i.highlight for i in highlights.items)
    assert not any(i.highlight for i in full.items)
    report = overlap_report(full, highlights)
    assert report["overlap"] == 1
    assert report["overlap_price_differs"] == 1  # 3000 vs 2800 on Alexandria
    assert report["highlight_only"] == 1


def test_quartz_america_per_slab_and_per_sft() -> None:
    catalog = _parse("quartz_america", "example-quartz-america.txt")
    assert catalog.supplier == "Quartz America"
    assert catalog.effective_date == date(2026, 9, 18)
    gold = next(i for i in catalog.items if i.color_name == "EXAMPLE GOLD")
    assert gold.category == "quartz"
    assert gold.unit is PriceUnit.PER_SLAB
    assert gold.unit_as_printed == "Price per slab"
    assert gold.price_cents == 144_000
    # 138 x 79 in = 75.875 sq ft; $1,440 / 75.875 = $18.98 -> 1898 cents
    assert gold.equivalent_cents_per_sq_ft == equivalent_cents_per_sq_ft(144_000, "138 x 79 in")
    forest = next(i for i in catalog.items if i.color_name == "EXAMPLE FOREST")
    assert forest.category == "granite"
    assert forest.unit is PriceUnit.PER_SQ_FT
    assert forest.price_cents == 1400
    assert forest.equivalent_cents_per_sq_ft is None
    tan = next(i for i in catalog.items if "TAN BROWN" in i.color_name)
    assert tan.thickness == "2cm"


def test_cost_terciles_split_by_price() -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    granite = [i for i in catalog.items if i.category == "granite" and i.thickness == "3cm"]
    assigned = assign_tiers(
        granite, category="granite", thickness="3cm", method=TierMethod.COST_TERCILES
    )
    by_tier = {a.tier: a for a in assigned}
    assert by_tier[Tier.GOOD].example_color == "EXAMPLE BLACK"
    assert by_tier[Tier.BETTER].example_color == "EXAMPLE MID"
    assert by_tier[Tier.BEST].example_color == "EXAMPLE GOLD"
    assert by_tier[Tier.GOOD].representative_price_cents == 1300


def test_supplier_groups_keep_a_letter_together() -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    granite = [i for i in catalog.items if i.category == "granite" and i.thickness == "3cm"]
    assigned = assign_tiers(
        granite, category="granite", thickness="3cm", method=TierMethod.SUPPLIER_GROUPS
    )
    # Three letter groups A, M, Z map onto good, better, best by group price.
    assert [a.group_codes for a in assigned] == [["A"], ["M"], ["Z"]]


def test_stale_prices_are_flagged(example_book: PriceBook, tax_table: TaxTable) -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    result = price_budget_options(
        make_request(
            material_category="granite",
            material_name="Example",
            thickness="3cm",
            pricing_mode=PricingMode.RATE,
            rate_cents_per_sq_ft=5500,
            sq_ft_override=40,
        ),
        example_book,
        tax_table,
        catalog,
        as_of=date(2026, 11, 18),
        stale_after_days=365,
        assume_unlabeled_unit=PriceUnit.PER_SQ_FT,
    )
    assert result.stale is True
    assert "sourcing_price_stale" in {f.code for f in result.flags}


def test_fresh_prices_are_not_flagged(example_book: PriceBook, tax_table: TaxTable) -> None:
    catalog = _parse("quartz_america", "example-quartz-america.txt")
    result = price_budget_options(
        make_request(
            material_category="quartz",
            material_name="Example",
            thickness="3cm",
            pricing_mode=PricingMode.RATE,
            rate_cents_per_sq_ft=5500,
            sq_ft_override=40,
        ),
        example_book,
        tax_table,
        catalog,
        as_of=date(2026, 11, 18),
        stale_after_days=365,
    )
    assert result.stale is False
    assert "sourcing_price_stale" not in {f.code for f in result.flags}


def test_three_budget_options_use_cost_plus(example_book: PriceBook, tax_table: TaxTable) -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    request = make_request(
        material_category="granite",
        material_name="Example",
        thickness="3cm",
        pricing_mode=PricingMode.RATE,
        rate_cents_per_sq_ft=5500,
        sq_ft_override=40,
        slab_count=1,
    )
    result = price_budget_options(
        request,
        example_book,
        tax_table,
        catalog,
        as_of=date(2026, 11, 18),
        assume_unlabeled_unit=PriceUnit.PER_SQ_FT,
    )
    assert [o.tier for o in result.options] == [Tier.GOOD, Tier.BETTER, Tier.BEST]
    totals = [o.quote.total_cents for o in result.options]
    assert totals[0] < totals[1] < totals[2]
    for option in result.options:
        assert option.supplier == "Mont Surfaces"
        assert option.effective_date == date(2025, 11, 1)
        assert option.quote.request.pricing_mode is PricingMode.COST_PLUS
        assert option.quote.internal_breakdown  # cost-plus build-up is present
        assert "sourcing_unit_assumed" in {f.code for f in option.flags}
    # The original request is unchanged; rate-mode pricing still works.
    original = price_quote(request, example_book, tax_table)
    assert original.request.pricing_mode is PricingMode.RATE
    assert original.total_cents == 40 * 5500


def test_newer_catalog_is_preferred(example_book: PriceBook, tax_table: TaxTable) -> None:
    mont = _parse("mont", "example-mont-pricelist.txt")
    daltile = _parse("daltile", "example-daltile-pricelist.txt")
    request = make_request(
        material_category="granite",
        material_name="Example",
        thickness="3cm",
        pricing_mode=PricingMode.RATE,
        rate_cents_per_sq_ft=5500,
        sq_ft_override=40,
    )
    chosen = select_catalog([mont, daltile], request)
    assert chosen.supplier == "Daltile"
    assert chosen.effective_date == date(2026, 3, 16)


def test_zero_width_spaces_are_stripped() -> None:
    assert normalize_pdf_text("A\u200bB") == "AB"


def test_citiquartz_parses_two_columns_and_tags() -> None:
    catalog = _parse("citiquartz", "example-citiquartz.txt")
    assert catalog.supplier == "CitiQuartz"
    assert catalog.effective_date == date(2025, 11, 1)
    assert catalog.price_caveat == "possibly_understated"
    assert catalog.price_adjustment_bps == 0
    assert catalog.active is True
    by_code = {(i.color_no, i.slab_size): i for i in catalog.items}
    assert len(catalog.items) == 5
    providence = by_code[("CT9305", "127*64*3CM")]
    assert providence.color_name == "Example Providence"
    assert providence.category == "quartz"
    assert providence.thickness == "3cm"
    assert providence.unit is PriceUnit.PER_SQ_FT
    assert providence.unit_as_printed == "SQ.FT"
    assert providence.price_cents == 1800
    assert providence.slab_price_cents == 100_000
    assert providence.brand == "CitiQuartz"
    assert providence.product_type == "Jumbo"
    assert "new" in providence.parse_flags
    # 18 * 56 = 1,008, printed slab is 1,000.
    assert "slab_times_area_mismatch" in providence.parse_flags
    miami = by_code[("PT21", "127*64*3CM")]
    assert miami.color_name == "Example Miami"
    assert "star_tag" in miami.parse_flags
    assert "slab_times_area_mismatch" not in miami.parse_flags
    orlando = by_code[("CT3305", "139*80*3CM")]
    assert orlando.product_type == "Super Jumbo"
    assert orlando.price_cents == 971
    assert orlando.slab_price_cents == 75_000
    assert "slab_times_area_mismatch" not in orlando.parse_flags
    concord = by_code[("PT10", "126*63*3CM")]
    assert concord.product_type is None
    assert concord.price_cents == 2359


def test_citiquartz_diff_and_inactive_copy(example_book: PriceBook, tax_table: TaxTable) -> None:
    current = _parse("citiquartz", "example-citiquartz.txt")
    other = _parse("citiquartz", "example-citiquartz-copy.txt")
    assert other.list_name.startswith("Copy of")
    report = diff_catalogs(current, other)
    assert report["changed_count"] == 2  # Providence and Smithtown
    assert report["added_count"] == 1  # Concord only in current
    assert report["removed_count"] == 1  # Edison only in copy
    assert report["unchanged"] == 2  # Miami and Orlando
    inactive = other.model_copy(update={"active": False})
    request = make_request(
        material_category="quartz",
        material_name="Example",
        thickness="3cm",
        pricing_mode=PricingMode.RATE,
        rate_cents_per_sq_ft=5500,
        sq_ft_override=40,
    )
    chosen = select_catalog([inactive, current], request)
    assert chosen.source_file == current.source_file
    assert chosen.active is True


def test_citiquartz_caveat_and_zero_adjustment(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    catalog = _parse("citiquartz", "example-citiquartz.txt")
    result = price_budget_options(
        make_request(
            material_category="quartz",
            material_name="Example",
            thickness="3cm",
            pricing_mode=PricingMode.RATE,
            rate_cents_per_sq_ft=5500,
            sq_ft_override=40,
            slab_count=1,
        ),
        example_book,
        tax_table,
        catalog,
        as_of=date(2026, 11, 18),
        stale_after_days=365,
    )
    codes = {f.code for f in result.flags}
    assert "sourcing_possibly_understated" in codes
    assert "sourcing_price_adjusted" not in codes
    assert "sourcing_price_stale" in codes


def test_price_adjustment_bps_applied_at_budget_time(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    catalog = _parse("citiquartz", "example-citiquartz.txt")
    catalog = catalog.model_copy(update={"price_adjustment_bps": 500})
    request = make_request(
        material_category="quartz",
        material_name="Example",
        thickness="3cm",
        pricing_mode=PricingMode.RATE,
        rate_cents_per_sq_ft=5500,
        sq_ft_override=40,
        slab_count=1,
    )
    plain = price_budget_options(
        request, example_book, tax_table, catalog.model_copy(update={"price_adjustment_bps": 0})
    )
    adjusted = price_budget_options(request, example_book, tax_table, catalog)
    assert "sourcing_price_adjusted" in {f.code for f in adjusted.flags}
    for before, after in zip(plain.options, adjusted.options, strict=True):
        assert after.representative_price_cents == apply_price_adjustment(
            before.representative_price_cents, 500
        )
        assert after.quote.total_cents > before.quote.total_cents


def _catalog(
    supplier: str,
    source_file: str,
    items: list[SupplierCatalogItem],
    *,
    effective=date(2026, 3, 16),
    active: bool = True,
    adjustment: int = 0,
    caveat: str | None = None,
) -> SupplierCatalog:
    return SupplierCatalog(
        supplier=supplier,
        effective_date=effective,
        source_file=source_file,
        list_name=f"{supplier} list",
        items=items,
        active=active,
        price_adjustment_bps=adjustment,
        price_caveat=caveat,
    )


def _item(name: str, cents: int, **kwargs: object) -> SupplierCatalogItem:
    payload = {
        "category": "quartz",
        "color_name": name,
        "thickness": "3cm",
        "price_cents": cents,
        "unit": PriceUnit.PER_SQ_FT,
        "unit_as_printed": "SQ.FT",
        "unit_confidence": UnitConfidence.PRINTED,
    }
    payload.update(kwargs)
    return finalize_item(SupplierCatalogItem.model_validate(payload))


def test_stored_name_is_never_normalized() -> None:
    item = _item("Example Providence (NEW) Honed", 1800)
    assert item.color_name == "Example Providence (NEW) Honed"
    assert item.match_key == normalize_color_name("Example Providence Honed")
    assert "(new)" not in item.match_key
    assert "honed" in item.match_key


def test_unit_confidence_inferred_when_unspecified() -> None:
    item = finalize_item(
        SupplierCatalogItem(
            category="granite",
            color_name="Example Black",
            thickness="3cm",
            price_cents=1300,
            unit=PriceUnit.UNSPECIFIED,
        )
    )
    assert item.unit_confidence is UnitConfidence.INFERRED
    printed = finalize_item(
        SupplierCatalogItem(
            category="quartz",
            color_name="Example Miami",
            thickness="3cm",
            price_cents=1800,
            unit=PriceUnit.PER_SQ_FT,
            unit_as_printed="SQ.FT",
        )
    )
    assert printed.unit_confidence is UnitConfidence.PRINTED


def test_merge_keeps_same_color_from_two_suppliers() -> None:
    left = _catalog(
        "Supplier A",
        "a.pdf",
        [_item("Calacatta", 1000, page_number=2)],
        effective=date(2026, 1, 1),
    )
    right = _catalog(
        "Supplier B",
        "b.pdf",
        [_item("Calacatta (new)", 1500, page_number=4)],
        effective=date(2026, 6, 1),
    )
    pool = merge_catalog_items([left, right], "quartz", "3cm")
    assert len(pool.items) == 2
    assert {i.source_supplier for i in pool.items} == {"Supplier A", "Supplier B"}
    names = {i.color_name for i in pool.items}
    assert names == {"Calacatta", "Calacatta (new)"}
    assert len({i.match_key for i in pool.items}) == 1
    # Printed prices are unchanged; each entry keeps its own comparable.
    by_supplier = {i.source_supplier: i for i in pool.items}
    assert by_supplier["Supplier A"].price_cents == 1000
    assert by_supplier["Supplier B"].price_cents == 1500
    assert by_supplier["Supplier A"].comparable_cents_per_sq_ft == 1000
    assert by_supplier["Supplier B"].comparable_cents_per_sq_ft == 1500


def test_merge_skips_inactive_and_highlight_replaces_full_list() -> None:
    inactive = _catalog(
        "Supplier A",
        "old.pdf",
        [_item("Calacatta", 900)],
        active=False,
    )
    full = _item("Calacatta", 1200, page_number=1)
    highlight = _item("Calacatta", 1100, page_number=1, highlight=True)
    other = _item("Calacatta", 1100, page_number=3, slab_size="126x63", color_no="CT1")
    # other has a distinct size/code so it is kept alongside the highlight.
    active = _catalog("Supplier A", "current.pdf", [full, highlight, other])
    pool = merge_catalog_items([inactive, active], "quartz", "3cm")
    assert all(i.source_file != "old.pdf" for i in pool.items)
    names_flags = {(i.color_name, i.highlight, i.slab_size) for i in pool.items}
    assert ("Calacatta", True, None) in names_flags
    assert ("Calacatta", False, None) not in names_flags
    assert ("Calacatta", False, "126x63") in names_flags


def test_budget_also_available_and_main_total_unchanged(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    left = _catalog(
        "Supplier A",
        "a.pdf",
        [
            _item("Calacatta", 1000, page_number=2),
            _item("Mid", 2000, page_number=2),
            _item("High", 3000, page_number=2),
        ],
        effective=date(2026, 1, 1),
    )
    right = _catalog(
        "Supplier B",
        "b.pdf",
        [_item("Calacatta", 1400, page_number=5)],
        effective=date(2026, 6, 1),
    )
    request = make_request(
        material_category="quartz",
        material_name="Example",
        thickness="3cm",
        pricing_mode=PricingMode.RATE,
        rate_cents_per_sq_ft=5500,
        sq_ft_override=40,
        slab_count=1,
    )
    result = price_budget_options(request, example_book, tax_table, [left, right])
    assert result.is_ballpark is True
    assert "subject to change" in result.disclaimer.lower()
    # Six? No: 3 from A + 1 from B = 4 entries; terciles still produce options.
    calacatta_options = [o for o in result.options if o.example_color in {"Calacatta"}]
    assert calacatta_options
    option = calacatta_options[0]
    assert option.page_number in {2, 5}
    assert option.also_available_from
    alt = option.also_available_from[0]
    assert alt.supplier in {"Supplier A", "Supplier B"}
    assert alt.supplier != option.supplier
    assert alt.printed_name == "Calacatta"
    assert alt.page_number in {2, 5}
    assert option.price_spread is not None
    assert option.price_spread.supplier_count == 2
    assert option.price_spread.min_cents == 1000
    assert option.price_spread.max_cents == 1400
    original = price_quote(request, example_book, tax_table)
    assert original.total_cents == 40 * 5500


def test_preliminary_approx_size_and_final_takeoff(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    from stone_estimator.pipeline.models import EstimateStage, resolve_stage
    from stone_estimator.pipeline.pricing import job_sq_ft

    prelim = make_request(
        sq_ft_override=None,
        approx_sq_ft=35,
        rate_cents_per_sq_ft=5500,
    )
    assert resolve_stage(prelim) is EstimateStage.PRELIMINARY
    assert job_sq_ft(prelim) == 35

    linear = make_request(
        sq_ft_override=None,
        approx_linear_ft=20,
        approx_depth_in=24,
        rate_cents_per_sq_ft=5500,
    )
    assert job_sq_ft(linear) == 40  # 20 * 24 / 12

    final = make_request(
        stage="final",
        measured_takeoff=True,
        sq_ft_override=40,
        rate_cents_per_sq_ft=5500,
        customer_relationship="repeat",
    )
    assert resolve_stage(final) is EstimateStage.FINAL
    prelim_priced = price_quote(prelim, example_book, tax_table)
    final_priced = price_quote(final, example_book, tax_table)
    # Deposit and card-fee rules are identical for the same size and relationship.
    same_size = make_request(
        approx_sq_ft=40,
        sq_ft_override=None,
        rate_cents_per_sq_ft=5500,
        customer_relationship="repeat",
    )
    prelim_same = price_quote(same_size, example_book, tax_table)
    assert prelim_same.terms_kind is final_priced.terms_kind
    assert prelim_same.payment_schedule == final_priced.payment_schedule
    assert prelim_same.card_fee_cents == final_priced.card_fee_cents
    assert prelim_priced.sq_ft == 35


def test_mont_porcelain_line_is_excluded() -> None:
    catalog = _parse("mont", "example-mont-pricelist.txt")
    assert all(i.category != "porcelain" for i in catalog.items)
    assert all(
        "porc" not in (i.product_type or "").lower()
        and "panel" not in (i.product_type or "").lower()
        for i in catalog.items
    )
    assert not any(i.color_name == "EXAMPLE PANEL" for i in catalog.items)
    assert catalog.excluded_count >= 1
    assert catalog.excluded_notes
    assert "porcelain" in catalog.excluded_notes[0].lower()
    assert not any(
        "unparsed porcelain" in w.lower() or w.strip() == "Crate" for w in catalog.parse_warnings
    )
    # Natural stone and engineered quartz are still imported.
    assert any(i.category == "granite" for i in catalog.items)
    assert any(i.category == "quartz" for i in catalog.items)


def test_missing_size_stays_in_pool_unless_per_slab() -> None:
    from stone_estimator.stone.catalog import NEEDS_SIZE_FLAG, item_needs_size_from_rep
    from stone_estimator.stone.merge import merge_catalog_items

    per_sq_ft = _item("No Size Quartz", 1800, slab_size=None)
    unlabeled = finalize_item(
        SupplierCatalogItem(
            category="quartz",
            color_name="No Size Natural",
            thickness="3cm",
            price_cents=2000,
            unit=PriceUnit.UNSPECIFIED,
        )
    )
    per_slab = finalize_item(
        SupplierCatalogItem(
            category="quartz",
            color_name="Slab Only",
            thickness="3cm",
            price_cents=100_000,
            unit=PriceUnit.PER_SLAB,
            unit_as_printed="Price per slab",
            unit_confidence=UnitConfidence.PRINTED,
        )
    )
    assert per_sq_ft.slab_size is None
    assert unlabeled.slab_size is None
    assert not item_needs_size_from_rep(per_sq_ft)
    assert not item_needs_size_from_rep(unlabeled)
    assert item_needs_size_from_rep(per_slab)
    assert NEEDS_SIZE_FLAG in per_slab.parse_flags
    catalog = _catalog("Supplier A", "a.pdf", [per_sq_ft, unlabeled, per_slab])
    pool = merge_catalog_items([catalog], "quartz", "3cm")
    names = {i.color_name for i in pool.items}
    assert "No Size Quartz" in names
    assert "No Size Natural" in names
    assert "Slab Only" not in names
    assert pool.skipped_no_comparable == 1


def test_needs_size_csv_and_estimate_flag(
    example_book: PriceBook, tax_table: TaxTable, tmp_path: Path
) -> None:
    from stone_estimator.stone.needs_size import (
        NEEDS_SIZE_MESSAGE,
        cited_stone_needs_size,
        write_needs_size_csv,
    )

    item = finalize_item(
        SupplierCatalogItem(
            category="quartz",
            color_name="Example Slab Only",
            color_no="SLAB1",
            thickness="3cm",
            price_cents=100_000,
            unit=PriceUnit.PER_SLAB,
            unit_as_printed="Price per slab",
            unit_confidence=UnitConfidence.PRINTED,
            page_number=4,
        )
    )
    catalog = _catalog("Supplier A", "a.pdf", [item], effective=date(2026, 3, 16))
    path = write_needs_size_csv(tmp_path, "example", [catalog])
    text = path.read_text(encoding="utf-8")
    assert "Example Slab Only" in text
    assert "Supplier A" in text
    assert "SLAB1" in text
    assert "$" not in text
    assert "100000" not in text
    request = make_request(material_name="Example Slab Only", material_category="quartz")
    assert cited_stone_needs_size(request, [catalog]) is True
    other = make_request(material_name="Example White", material_category="quartz")
    assert cited_stone_needs_size(other, [catalog]) is False
    assert cited_stone_needs_size(request, [catalog]) is True
    assert NEEDS_SIZE_MESSAGE == "needs_review: slab size unknown, confirm with sales rep"
