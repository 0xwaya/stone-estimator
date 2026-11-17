import pytest

from stone_estimator import pipeline
from stone_estimator.pipeline import (
    BrandProfile,
    LineItem,
    Quote,
    QuoteRequest,
    parse_intake,
    price_quote,
    render_quote_pdf,
    review_quote,
)


def test_pipeline_exports() -> None:
    for name in pipeline.__all__:
        assert hasattr(pipeline, name)


def _request() -> QuoteRequest:
    return QuoteRequest(
        tenant_id="tenant-test",
        customer={"name": "Test Customer"},
        project_name="Test project",
        project_address="1 Example St",
        material_category="quartz",
        material_name="Example White",
        thickness="3cm",
    )


def test_models_validate() -> None:
    request = _request()
    item = LineItem(
        kind="material",
        description="Countertop",
        qty=10,
        unit="sq ft",
        rate_cents=1000,
        amount_cents=10000,
    )
    quote = Quote(
        tenant_id="tenant-test",
        request=request,
        line_items=[item],
        subtotal_cents=10000,
        total_cents=10000,
    )
    assert quote.total_cents == 10000
    assert BrandProfile(company_name="Example Co").quote_number_prefix == "Q"


def test_stubs_raise_not_implemented() -> None:
    request = _request()
    quote = Quote(
        tenant_id="tenant-test",
        request=request,
        line_items=[],
        subtotal_cents=0,
        total_cents=0,
    )
    with pytest.raises(NotImplementedError):
        parse_intake("tenant-test", "notes")
    with pytest.raises(NotImplementedError):
        price_quote(request, {})
    with pytest.raises(NotImplementedError):
        review_quote(quote, {})
    with pytest.raises(NotImplementedError):
        render_quote_pdf(quote, BrandProfile(company_name="Example Co"))
