"""Tax treatment rules. CPA must confirm before tax logic ships; not tax or legal advice."""

import pytest

from stone_estimator.pipeline import tax as tax_module
from stone_estimator.pipeline.models import TaxTreatment
from stone_estimator.pipeline.pricebook import PriceBook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.tax import CPA_NOTE, TaxConfigError, TaxTable, decide_treatment
from tests.conftest import make_request


def test_cpa_flag_present_in_module() -> None:
    assert "CPA MUST CONFIRM" in (tax_module.__doc__ or "")
    assert "not tax or legal advice" in CPA_NOTE
    assert tax_module.CPA_CONFIRMED is False


def test_installed_residential_is_construction_contract() -> None:
    d = decide_treatment(make_request(), "OH")
    assert d.treatment is TaxTreatment.CONSTRUCTION_CONTRACT and not d.taxable


def test_installed_to_contractor_is_construction_contract() -> None:
    d = decide_treatment(make_request(customer_type="contractor"), "OH")
    assert d.treatment is TaxTreatment.CONSTRUCTION_CONTRACT


def test_material_only_to_homeowner_is_taxable() -> None:
    d = decide_treatment(make_request(sale_type="material_only"), "OH")
    assert d.treatment is TaxTreatment.RETAIL_SALE and d.taxable


def test_fabrication_only_to_homeowner_is_taxable() -> None:
    d = decide_treatment(make_request(sale_type="fabrication_only"), "OH")
    assert d.treatment is TaxTreatment.RETAIL_SALE and d.taxable


def test_material_only_to_contractor_needs_review() -> None:
    d = decide_treatment(make_request(sale_type="material_only", customer_type="contractor"), "OH")
    assert d.treatment is TaxTreatment.NEEDS_REVIEW and not d.taxable
    assert {f.code for f in d.flags} == {"tax_needs_review"}


def test_business_fixture_is_taxable() -> None:
    d = decide_treatment(make_request(property_use="commercial", business_fixture=True), "OH")
    assert d.treatment is TaxTreatment.BUSINESS_FIXTURE and d.taxable


def test_other_states_need_review() -> None:
    d = decide_treatment(make_request(project_state="KY"), "KY")
    assert d.treatment is TaxTreatment.NEEDS_REVIEW and not d.taxable


def test_county_rate_lookup(tax_table: TaxTable) -> None:
    assert tax_table.rate_bps("OH", "Hamilton") == 780
    assert tax_table.rate_bps("OH", "Butler County") == 650
    with pytest.raises(TaxConfigError):
        tax_table.rate_bps("OH", "Nowhere")
    with pytest.raises(TaxConfigError):
        tax_table.rate_bps("OH", None)


def test_taxable_sale_adds_tax(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(
        make_request(sale_type="material_only", project_county="Warren"), example_book, tax_table
    )
    assert q.tax_cents == round(q.subtotal_cents * 0.0725)
    assert q.total_cents == q.subtotal_cents + q.tax_cents


def test_deposit_cap_flag_on_large_residential(
    example_book: PriceBook, tax_table: TaxTable
) -> None:
    q = price_quote(
        make_request(sq_ft_override=50, rate_cents_per_sq_ft=60_000), example_book, tax_table
    )
    assert q.total_cents > 2_500_000
    assert "deposit_cap_orc_4722" in {f.code for f in q.flags}
    small = price_quote(make_request(), example_book, tax_table)
    assert "deposit_cap_orc_4722" not in {f.code for f in small.flags}


def test_every_quote_carries_cpa_flag(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(make_request(), example_book, tax_table)
    assert "cpa_review_pending" in {f.code for f in q.flags}
