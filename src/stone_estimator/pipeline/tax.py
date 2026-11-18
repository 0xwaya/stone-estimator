"""Sales-tax treatment for a quote.

!!! CPA MUST CONFIRM BEFORE THIS TAX LOGIC SHIPS. NOT TAX OR LEGAL ADVICE. !!!

The rules below encode research notes from Nov 17, 2026 on Ohio law. They have not
been reviewed by a CPA or attorney. Until a CPA signs off, every quote carries
``CPA_NOTE`` and the check endpoint returns it.

Ohio rules as researched (cite, then confirm with a CPA):
- Design + raw materials + fabrication + installation sold as one installed service is a
  construction contract (ORC 5739.01(B)(5); OAC 5703-9-14). The contractor pays tax on the
  materials it buys; the customer sees no sales-tax line. Bundling design does not change it.
- Material-only or fabrication-only sales to a homeowner are retail sales: taxable.
- Counters installed as business fixtures (e.g. commercial bars and counters) are taxable.
- A fabricator that both sells at retail and performs construction contracts must elect how
  slab purchases are taxed (OAC 5703-9-14(F)).
Only Ohio was researched. Other states return NEEDS_REVIEW.
Rates come from data (``data/tax/rates.yaml``), never from code.
"""

from datetime import date
from pathlib import Path

import yaml
from pydantic import BaseModel, Field

from stone_estimator.pipeline.models import (
    CustomerType,
    PropertyUse,
    QuoteRequest,
    ReviewFlag,
    SaleType,
    TaxTreatment,
)

CPA_NOTE = (
    "CPA must confirm before tax logic ships. Tax treatment is computed from research notes "
    "(ORC 5739.01(B)(5), OAC 5703-9-14) and is not tax or legal advice."
)
CPA_CONFIRMED = False  # flip only after a CPA signs off, with the review date in HANDOFF.md


class TaxConfigError(ValueError):
    """A taxable sale has no configured rate. Fail closed; never quote zero tax by accident."""


class StateRates(BaseModel):
    state_bps: int = Field(ge=0)
    counties: dict[str, int] = Field(default_factory=dict)


class TaxTable(BaseModel):
    effective_from: date
    states: dict[str, StateRates]

    def rate_bps(self, state: str, county: str | None) -> int:
        rates = self.states.get(state)
        if rates is None:
            raise TaxConfigError(f"no tax rates configured for {state}")
        if county:
            key = county.strip().lower().removesuffix(" county").strip()
            if key in rates.counties:
                return rates.counties[key]
            raise TaxConfigError(f"no rate configured for {county} county, {state}")
        if rates.counties:
            raise TaxConfigError(f"county required for a taxable sale in {state}")
        return rates.state_bps


def load_tax_table(data_dir: Path) -> TaxTable:
    path = data_dir / "tax" / "rates.yaml"
    return TaxTable.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


class TaxDecision(BaseModel):
    treatment: TaxTreatment
    taxable: bool
    note: str
    flags: list[ReviewFlag] = Field(default_factory=list)


def decide_treatment(request: QuoteRequest, state: str | None) -> TaxDecision:
    flags: list[ReviewFlag] = []
    if request.tax_treatment_override is not None:
        treatment = request.tax_treatment_override
        flags.append(
            ReviewFlag(
                code="tax_treatment_override",
                severity="high",
                message=f"Tax treatment set by hand to {treatment.value}; confirm with a CPA.",
            )
        )
        return TaxDecision(
            treatment=treatment,
            taxable=treatment in (TaxTreatment.RETAIL_SALE, TaxTreatment.BUSINESS_FIXTURE),
            note="Per-job tax override.",
            flags=flags,
        )

    if state != "OH":
        flags.append(
            ReviewFlag(
                code="tax_state_not_researched",
                severity="medium",
                message=f"Tax rules researched for Ohio only; {state or 'unknown state'} "
                "needs review. No tax line added.",
            )
        )
        return TaxDecision(
            treatment=TaxTreatment.NEEDS_REVIEW,
            taxable=False,
            note="Out-of-state job: tax treatment needs review.",
            flags=flags,
        )

    if request.sale_type is SaleType.INSTALLED:
        if request.business_fixture:
            return TaxDecision(
                treatment=TaxTreatment.BUSINESS_FIXTURE,
                taxable=True,
                note="Installed business fixture: taxable sale.",
                flags=flags,
            )
        if request.property_use is PropertyUse.COMMERCIAL:
            flags.append(
                ReviewFlag(
                    code="possible_business_fixture",
                    severity="medium",
                    message="Commercial job: counters used in a business may be taxable "
                    "business fixtures. Set business_fixture if so; confirm with a CPA.",
                )
            )
        return TaxDecision(
            treatment=TaxTreatment.CONSTRUCTION_CONTRACT,
            taxable=False,
            note="Installed as one service (construction contract): contractor pays tax on "
            "materials; no sales-tax line on the quote.",
            flags=flags,
        )

    # Material-only or fabrication-only.
    if request.customer_type is CustomerType.HOMEOWNER:
        return TaxDecision(
            treatment=TaxTreatment.RETAIL_SALE,
            taxable=True,
            note=f"{request.sale_type.value.replace('_', ' ').capitalize()} sale to a homeowner: "
            "taxable retail sale.",
            flags=flags,
        )
    flags.append(
        ReviewFlag(
            code="tax_needs_review",
            severity="high",
            message="Material- or fabrication-only sale to a contractor or business: "
            "taxability depends on exemption certificates and the dual-role election "
            "(OAC 5703-9-14(F)). No tax line added.",
        )
    )
    return TaxDecision(
        treatment=TaxTreatment.NEEDS_REVIEW,
        taxable=False,
        note="Needs review before quoting tax.",
        flags=flags,
    )
