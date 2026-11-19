"""Payment terms: deposit templates and installment math (integer cents).

Templates are per-tenant configuration. The defaults below are the product's
built-in templates; the small/large job thresholds are tenant settings with no
built-in values.
"""

from pydantic import BaseModel, Field, model_validator

from stone_estimator.pipeline.models import (
    CustomerRelationship,
    PaymentInstallment,
    ReviewFlag,
    TermsKind,
)

__all__ = [
    "FIFTY_FIFTY",
    "LUMP_SUM",
    "SIXTY_FORTY",
    "TEMPLATES",
    "TermsKind",
    "TermsTemplate",
    "payment_schedule",
    "select_terms",
    "select_terms_for_job",
    "terms_flags_for_job",
]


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


TEMPLATES: dict[TermsKind, TermsTemplate] = {
    TermsKind.FIFTY_FIFTY: FIFTY_FIFTY,
    TermsKind.LUMP_SUM: LUMP_SUM,
    TermsKind.SIXTY_FORTY: SIXTY_FORTY,
}


def _is_lump_sum(sq_ft: float, small_job_max_sq_ft: float | None) -> bool:
    return small_job_max_sq_ft is not None and sq_ft <= small_job_max_sq_ft


def _is_large_job(
    sq_ft: float,
    total_cents: int,
    large_job_min_sq_ft: float | None,
    large_job_min_cents: int | None,
) -> bool:
    """A job is large when size is strictly over the configured cutoff.

    ``large_job_min_sq_ft`` is exclusive: 70 means 71 and above are large and
    exactly 70 is not. ``large_job_min_cents`` stays inclusive (``>=``).
    """
    if large_job_min_sq_ft is not None and sq_ft > large_job_min_sq_ft:
        return True
    if large_job_min_cents is not None and total_cents >= large_job_min_cents:
        return True
    return False


def _is_new_contractor(
    customer_relationship: CustomerRelationship | None, is_contractor: bool
) -> bool:
    return customer_relationship is CustomerRelationship.NEW and is_contractor


def select_terms_for_job(
    sq_ft: float,
    total_cents: int,
    small_job_max_sq_ft: float | None = None,
    large_job_min_sq_ft: float | None = None,
    large_job_min_cents: int | None = None,
    *,
    customer_relationship: CustomerRelationship | None = None,
    is_contractor: bool = False,
) -> TermsTemplate:
    """Pick a template from job size and customer type.

    Confirmed rules (Edward, Nov 18, 2026), applied to every quote:

    Precedence, first match wins:

    1. sq_ft <= small_job_max_sq_ft -> lump sum (jobs of 10 sq ft or less).
       This beats a new contractor and a larger job.
    2. new contractor -> 60/40, whatever the size (once it is over the lump-sum cap).
    3. larger job -> 60/40. Square feet are strictly greater than
       ``large_job_min_sq_ft`` (exactly that number is not large). Dollars are
       ``total_cents >= large_job_min_cents``. A repeat customer on a larger
       job gets 60/40 here, not 50/50.
    4. otherwise 50/50. That is the repeat-customer split, and also the
       default when new vs repeat was not set.

    When both large-job fields are None, the larger-job rule is off.
    ``terms_flags_for_job`` then flags a quote where that cutoff could change
    50/50 vs 60/40.
    """
    if _is_lump_sum(sq_ft, small_job_max_sq_ft):
        return LUMP_SUM
    if _is_new_contractor(customer_relationship, is_contractor):
        return SIXTY_FORTY
    if _is_large_job(sq_ft, total_cents, large_job_min_sq_ft, large_job_min_cents):
        return SIXTY_FORTY
    return FIFTY_FIFTY


def terms_flags_for_job(
    sq_ft: float,
    total_cents: int,
    small_job_max_sq_ft: float | None = None,
    large_job_min_sq_ft: float | None = None,
    large_job_min_cents: int | None = None,
    *,
    customer_relationship: CustomerRelationship | None = None,
    is_contractor: bool = False,
) -> list[ReviewFlag]:
    """Review flags for deposit selection.

    Raises ``large_job_cutoff_unset`` when the large-job cutoff is still
    null and that cutoff could change 50/50 vs 60/40. New contractors are
    already 60/40, so the unset cutoff does not matter for them. Lump-sum
    jobs are also skipped.
    """
    if _is_lump_sum(sq_ft, small_job_max_sq_ft):
        return []
    flags: list[ReviewFlag] = []
    cutoff_unset = large_job_min_sq_ft is None and large_job_min_cents is None
    already_sixty = _is_new_contractor(customer_relationship, is_contractor)
    if cutoff_unset and not already_sixty:
        flags.append(
            ReviewFlag(
                code="large_job_cutoff_unset",
                severity="medium",
                message="needs_review: large-job cutoff unset",
            )
        )
    if customer_relationship is None:
        flags.append(
            ReviewFlag(
                code="customer_relationship_unset",
                severity="low",
                message="New vs repeat is not set; deposit terms defaulted without it.",
            )
        )
    return flags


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
