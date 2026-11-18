"""POST /v1/estimate/check: validate and price an estimate request without saving it.

This route does not open a database session and does not require an API key.
The tenant comes from the request body and must have a price book on disk.
Saving the result is ``POST /v1/quotes``, which requires ``X-API-Key``.
"""

from typing import Annotated

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

from stone_estimator.config import Settings, get_settings
from stone_estimator.pipeline.models import (
    LineItem,
    PaymentInstallment,
    QuoteRequest,
    ReviewFlag,
    TaxTreatment,
    TermsKind,
)
from stone_estimator.pipeline.pricebook import PricingConfigError, load_pricebook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.review import blocks_approval, review_quote
from stone_estimator.pipeline.tax import CPA_NOTE, TaxConfigError, load_tax_table

router = APIRouter(prefix="/v1/estimate", tags=["estimate"])


class TaxResult(BaseModel):
    treatment: TaxTreatment | None
    tax_cents: int
    note: str | None
    cpa_note: str = CPA_NOTE


class CardOption(BaseModel):
    fee_cents: int
    total_cents: int


class CheckResponse(BaseModel):
    valid: bool
    errors: list[str] = Field(default_factory=list)
    tenant_id: str
    price_list_id: str | None = None
    sq_ft: float | None = None
    material: str | None = None
    line_items: list[LineItem] = Field(default_factory=list)
    subtotal_cents: int | None = None
    total_cents: int | None = None
    tax: TaxResult | None = None
    terms: TermsKind | None = None
    deposit_schedule: list[PaymentInstallment] = Field(default_factory=list)
    cash_or_zelle_total_cents: int | None = None
    card_option: CardOption | None = None
    internal_breakdown: list[LineItem] = Field(default_factory=list)
    warnings: list[ReviewFlag] = Field(default_factory=list)
    blocks_approval: bool = False


@router.post("/check", response_model=CheckResponse)
def check_estimate(
    request: QuoteRequest, settings: Annotated[Settings, Depends(get_settings)]
) -> CheckResponse:
    try:
        book = load_pricebook(settings.data_dir, request.tenant_id)
    except PricingConfigError as exc:
        raise HTTPException(status_code=404, detail=str(exc)) from exc
    try:
        quote = price_quote(request, book, load_tax_table(settings.data_dir))
    except (PricingConfigError, TaxConfigError) as exc:
        return CheckResponse(valid=False, errors=[str(exc)], tenant_id=request.tenant_id)

    flags = review_quote(quote, book)
    card = (
        CardOption(fee_cents=quote.card_fee_cents, total_cents=quote.card_total_cents)
        if quote.card_fee_cents is not None and quote.card_total_cents is not None
        else None
    )
    return CheckResponse(
        valid=True,
        tenant_id=quote.tenant_id,
        price_list_id=quote.price_list_id,
        sq_ft=quote.sq_ft,
        material=quote.material_name,
        line_items=quote.line_items,
        subtotal_cents=quote.subtotal_cents,
        total_cents=quote.total_cents,
        tax=TaxResult(
            treatment=quote.tax_treatment, tax_cents=quote.tax_cents, note=quote.tax_note
        ),
        terms=quote.terms_kind,
        deposit_schedule=quote.payment_schedule,
        cash_or_zelle_total_cents=quote.total_cents,
        card_option=card,
        internal_breakdown=quote.internal_breakdown,
        warnings=flags,
        blocks_approval=blocks_approval(flags),
    )
