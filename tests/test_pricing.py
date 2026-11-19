"""Pricing engine against the fake example price book (all numbers are test values)."""

from datetime import date

import pytest

from stone_estimator.pipeline.models import TaxTreatment, TermsKind
from stone_estimator.pipeline.pricebook import PriceBook, PricingConfigError
from stone_estimator.pipeline.pricing import piece_sq_ft, price_quote, round_cents
from stone_estimator.pipeline.tax import TaxConfigError, TaxTable
from tests.conftest import make_request


def test_piece_rounds_half_up_to_whole_sq_ft() -> None:
    from decimal import Decimal

    from stone_estimator.pipeline.pricing import round_sq_ft

    assert piece_sq_ft(53, 19) == 7  # 6.99 -> 7
    assert piece_sq_ft(144, 12) == 12  # exact
    assert piece_sq_ft(63, 24) == 11  # 10.5 -> 11
    assert round_sq_ft(Decimal("10.49")) == 10
    assert round_sq_ft(Decimal("10.50")) == 11


def test_round_half_up() -> None:
    from decimal import Decimal

    assert round_cents(Decimal("100.5")) == 101
    assert round_cents(Decimal("100.49")) == 100


def test_rate_mode_basic(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(make_request(), example_book, tax_table)
    assert q.subtotal_cents == 40 * 5500
    assert q.tax_cents == 0
    assert q.tax_treatment is TaxTreatment.CONSTRUCTION_CONTRACT
    assert q.terms_kind is TermsKind.FIFTY_FIFTY
    assert sum(i.amount_cents for i in q.payment_schedule) == q.total_cents


def test_pieces_drive_sq_ft(example_book: PriceBook, tax_table: TaxTable) -> None:
    pieces = [
        {"area": "Kitchen", "label": "Run", "length_in": 120, "depth_in": 25.5},  # 21.25
        {"area": "Kitchen", "label": "Island", "length_in": 96, "depth_in": 36},  # 24
    ]
    q = price_quote(make_request(sq_ft_override=None, pieces=pieces), example_book, tax_table)
    # 21.25 + 24 = 45.25, rounded half up once to 45.
    assert q.sq_ft == 45
    assert q.subtotal_cents == 45 * 5500


def test_no_sq_ft_is_an_error(example_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError):
        price_quote(make_request(sq_ft_override=None), example_book, tax_table)


def test_rate_outside_band_flagged(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(make_request(rate_cents_per_sq_ft=9900), example_book, tax_table)
    assert "rate_outside_band" in {f.code for f in q.flags}


def test_rate_mode_requires_rate(example_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError):
        price_quote(make_request(rate_cents_per_sq_ft=None), example_book, tax_table)


def test_chevron_without_price_book_entry_fails_closed(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    with pytest.raises(PricingConfigError, match="chevron"):
        price_quote(make_request(material_category="chevron"), example_book, tax_table)


def test_unknown_addon_fails_closed(example_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError, match="unknown add-on"):
        price_quote(make_request(addons={"gold_plating": 1}), example_book, tax_table)


def test_addons_priced_from_book(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(make_request(addons={"kitchen_sink_cutout": 2}), example_book, tax_table)
    assert q.subtotal_cents == 40 * 5500 + 2 * 10000


def test_cost_plus_floor_applies_on_small_job(example_book: PriceBook, tax_table: TaxTable) -> None:
    # test values: slab 500.00, markup 10% = 50.00, labor 15+15 per sq ft x 10 = 300.00
    # profit 350.00 < small-job floor 400.00 -> adjustment 50.00
    q = price_quote(
        make_request(
            sq_ft_override=10,
            rate_cents_per_sq_ft=None,
            pricing_mode="cost_plus",
            slab_count=1,
            slab_unit_cost_cents=50_000,
        ),
        example_book,
        tax_table,
    )
    adj = [b for b in q.internal_breakdown if b.description == "Minimum job adjustment"]
    assert adj and adj[0].amount_cents == 5_000
    assert q.subtotal_cents == 50_000 + 5_000 + 30_000 + 5_000
    assert [li.shown_on_quote for li in q.line_items] == [True]


def test_cost_plus_supplier_tax_before_markup(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(
        make_request(
            sq_ft_override=50,
            rate_cents_per_sq_ft=None,
            pricing_mode="cost_plus",
            slab_count=2,
            slab_unit_cost_cents=100_000,
            supplier_tax_bps=500,  # test value
        ),
        example_book,
        tax_table,
    )
    slab = q.internal_breakdown[0].amount_cents
    assert slab == 210_000
    assert q.internal_breakdown[1].amount_cents == 21_000


def test_cost_plus_requires_slab_inputs(example_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError):
        price_quote(make_request(pricing_mode="cost_plus"), example_book, tax_table)


def test_small_job_is_lump_sum(example_book: PriceBook, tax_table: TaxTable) -> None:
    assert price_quote(make_request(sq_ft_override=10), example_book, tax_table).terms_kind is (
        TermsKind.LUMP_SUM
    )
    assert price_quote(make_request(sq_ft_override=11), example_book, tax_table).terms_kind is (
        TermsKind.FIFTY_FIFTY
    )


def test_large_job_threshold_from_config(example_book: PriceBook, tax_table: TaxTable) -> None:
    # example cutoff is 100, and the comparison is strictly greater than that.
    exact = price_quote(make_request(sq_ft_override=100), example_book, tax_table)
    over = price_quote(make_request(sq_ft_override=101), example_book, tax_table)
    assert exact.terms_kind is TermsKind.FIFTY_FIFTY
    assert over.terms_kind is TermsKind.SIXTY_FORTY


def test_card_fee_from_config(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(make_request(), example_book, tax_table)  # test rate 2.5%
    assert q.card_fee_cents == 5_500
    assert q.card_total_cents == q.total_cents + 5_500


def test_no_card_fee_when_rate_unset(t001_book: PriceBook, tax_table: TaxTable) -> None:
    book = t001_book.model_copy(
        update={"payment": t001_book.payment.model_copy(update={"card_fee_bps": None})}
    )
    q = price_quote(make_request(tenant_id="t001", rate_cents_per_sq_ft=6500), book, tax_table)
    assert q.card_fee_cents is None and q.card_total_cents is None


def test_t001_card_fee_is_three_percent(t001_book: PriceBook, tax_table: TaxTable) -> None:
    assert t001_book.payment.card_fee_bps == 300
    q = price_quote(make_request(tenant_id="t001", rate_cents_per_sq_ft=6500), t001_book, tax_table)
    assert q.card_fee_cents is not None
    assert q.card_total_cents == q.total_cents + q.card_fee_cents
    assert "card_fee_above_visa_cap" not in {f.code for f in q.flags}


def test_card_fee_above_visa_cap_flagged(example_book: PriceBook, tax_table: TaxTable) -> None:
    book = example_book.model_copy(
        update={"payment": example_book.payment.model_copy(update={"card_fee_bps": 400})}
    )
    q = price_quote(make_request(), book, tax_table)
    assert "card_fee_above_visa_cap" in {f.code for f in q.flags}


def test_free_item_override_applies_only_when_conditions_met(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    kitchen = [{"area": "Kitchen", "label": "Run", "length_in": 144, "depth_in": 48}]  # 48 sq ft
    vanity = [{"area": "Bath", "label": "Vanity", "length_in": 144, "depth_in": 48}]
    hit = price_quote(
        make_request(sq_ft_override=None, pieces=kitchen, addons={"sink_basic": 1}),
        example_book,
        tax_table,
    )
    miss = price_quote(
        make_request(sq_ft_override=None, pieces=vanity, addons={"sink_basic": 1}),
        example_book,
        tax_table,
    )
    assert [li.amount_cents for li in hit.line_items if li.kind == "promo"] == [-9000]
    assert not [li for li in miss.line_items if li.kind == "promo"]


def test_price_list_selected_by_quote_date(t001_book: PriceBook, tax_table: TaxTable) -> None:
    common = dict(tenant_id="t001", rate_cents_per_sq_ft=6500, addons={"kitchen_sink_cutout": 1})
    oct_q = price_quote(make_request(quote_date=date(2026, 10, 28), **common), t001_book, tax_table)
    nov_q = price_quote(make_request(quote_date=date(2026, 11, 12), **common), t001_book, tax_table)
    assert oct_q.price_list_id == "2026-10" and nov_q.price_list_id == "2026-11"
    assert nov_q.subtotal_cents - oct_q.subtotal_cents == 5_000


def test_before_first_price_list_fails(t001_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError):
        price_quote(
            make_request(tenant_id="t001", quote_date=date(2026, 1, 1)), t001_book, tax_table
        )


def test_tenant_mismatch_rejected(t001_book: PriceBook, tax_table: TaxTable) -> None:
    with pytest.raises(PricingConfigError):
        price_quote(make_request(tenant_id="example"), t001_book, tax_table)


def test_taxable_sale_without_county_fails_closed(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    with pytest.raises(TaxConfigError):
        price_quote(make_request(sale_type="material_only"), example_book, tax_table)


def test_new_contractor_gets_sixty_forty(t001_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(
        make_request(
            tenant_id="t001",
            sq_ft_override=40,
            customer_type="contractor",
            customer_relationship="new",
            rate_cents_per_sq_ft=6500,
        ),
        t001_book,
        tax_table,
    )
    assert q.terms_kind is TermsKind.SIXTY_FORTY
    assert "large_job_cutoff_unset" not in {f.code for f in q.flags}


def test_t001_larger_job_is_strictly_over_70(t001_book: PriceBook, tax_table: TaxTable) -> None:
    """70 is not large. 71 is. A repeat customer at 71 is 60/40.

    Precedence: lump sum (<= 10) wins, then a new contractor is 60/40
    regardless of size, then a larger job is 60/40 even for a repeat
    customer, otherwise 50/50.
    """
    assert t001_book.terms.large_job_min_sq_ft == 70

    def quote(sq_ft: int, *, relationship: str, customer_type: str = "homeowner"):
        return price_quote(
            make_request(
                tenant_id="t001",
                sq_ft_override=sq_ft,
                customer_type=customer_type,
                customer_relationship=relationship,
                rate_cents_per_sq_ft=6500,
            ),
            t001_book,
            tax_table,
        )

    at_cutoff = quote(70, relationship="repeat")
    over = quote(71, relationship="repeat")
    assert at_cutoff.terms_kind is TermsKind.FIFTY_FIFTY
    assert over.terms_kind is TermsKind.SIXTY_FORTY
    assert "large_job_cutoff_unset" not in {f.code for f in at_cutoff.flags}
    assert "large_job_cutoff_unset" not in {f.code for f in over.flags}
    new_at_70 = quote(70, relationship="new", customer_type="contractor")
    new_at_40 = quote(40, relationship="new", customer_type="contractor")
    assert new_at_70.terms_kind is TermsKind.SIXTY_FORTY
    assert new_at_40.terms_kind is TermsKind.SIXTY_FORTY
    just_under = quote(70.4, relationship="repeat")
    just_over = quote(70.5, relationship="repeat")
    assert just_under.sq_ft == 70
    assert just_under.terms_kind is TermsKind.FIFTY_FIFTY
    assert just_over.sq_ft == 71
    assert just_over.terms_kind is TermsKind.SIXTY_FORTY
