"""Payment terms: deposit templates and installment math (integer cents).

Templates are per-tenant configuration. The defaults below are the product's
built-in templates; the small/large job thresholds are tenant settings with no
built-in values.
"""

from enum import StrEnum

from pydantic import BaseModel, Field, model_validator

from stone_estimator.pipeline.models import PaymentInstallment


class TermsKind(StrEnum):
    FIFTY_FIFTY = "fifty_fifty"
    LUMP_SUM = "lump_sum"
    SIXTY_FORTY = "sixty_forty"


class TermsTemplate(BaseModel):
    kind: TermsKind
    # (label, percent) pairs; percents must add up to 100.
    installments: list[tuple[str, int]] = Field(min_length=1)

    @model_validator(mode="after")
    def _percents_total_100(self) -> "TermsTemplate":
        if sum(pct for _, pct in self.installments) != 100:
            raise ValueError("installment percents must total 100")
        if any(pct <= 0 for _, pct in self.installments):
            raise ValueError("installment percents must be positive")
        return self


FIFTY_FIFTY = TermsTemplate(
    kind=TermsKind.FIFTY_FIFTY,
    installments=[("Deposit", 50), ("Balance due after installation", 50)],
)
LUMP_SUM = TermsTemplate(
    kind=TermsKind.LUMP_SUM,
    installments=[("Due upon completion of installation", 100)],
)
SIXTY_FORTY = TermsTemplate(
    kind=TermsKind.SIXTY_FORTY,
    installments=[("Deposit to schedule fabrication", 60), ("Balance due after installation", 40)],
)


def select_terms(
    total_cents: int,
    small_job_max_cents: int | None = None,
    large_job_min_cents: int | None = None,
) -> TermsTemplate:
    """Pick a template by job size. Default is 50/50.

    Thresholds come from tenant config (TBD); when a threshold is None that rule is off.
    - total <= small_job_max_cents -> lump sum
    - total >= large_job_min_cents -> 60/40
    """
    if small_job_max_cents is not None and total_cents <= small_job_max_cents:
        return LUMP_SUM
    if large_job_min_cents is not None and total_cents >= large_job_min_cents:
        return SIXTY_FORTY
    return FIFTY_FIFTY


def payment_schedule(total_cents: int, template: TermsTemplate) -> list[PaymentInstallment]:
    """Split a total into installments.

    Each installment except the last is total * pct / 100 rounded half-up to the cent.
    The last installment (the balance) absorbs any remainder, so the sum always
    equals the total exactly.
    """
    if total_cents < 0:
        raise ValueError("total_cents must be non-negative")
    schedule: list[PaymentInstallment] = []
    allocated = 0
    for index, (label, pct) in enumerate(template.installments):
        if index == len(template.installments) - 1:
            amount = total_cents - allocated
        else:
            amount = (total_cents * pct + 50) // 100  # round half up
            allocated += amount
        schedule.append(PaymentInstallment(label=label, amount_cents=amount))
    return schedule
