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
    apply_price_adjustment,
    price_budget_options,
    select_catalog,
)
from stone_estimator.stone.catalog import PriceUnit
from stone_estimator.stone.suppliers import parse_source
from stone_estimator.stone.suppliers.ce_granite import diff_catalogs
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
    panel = next(i for i in catalog.items if i.product_type == "Porcelain Panels")
    assert panel.unit is PriceUnit.PER_SQ_FT
    assert panel.unit_as_printed == "Panel Price per Sq.ft."
    assert panel.price_cents == 1200
    assert panel.crate_price_cents == 750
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


def test_ce_granite_parses_two_columns_and_tags() -> None:
    catalog = _parse("ce_granite", "example-ce-granite.txt")
    assert catalog.supplier == "C&E Granite"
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


def test_ce_granite_diff_and_inactive_copy(example_book: PriceBook, tax_table: TaxTable) -> None:
    current = _parse("ce_granite", "example-ce-granite.txt")
    other = _parse("ce_granite", "example-ce-granite-copy.txt")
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


def test_ce_granite_caveat_and_zero_adjustment(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    catalog = _parse("ce_granite", "example-ce-granite.txt")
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
    catalog = _parse("ce_granite", "example-ce-granite.txt")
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
