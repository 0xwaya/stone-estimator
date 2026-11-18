"""Stage 3: review. Deterministic sanity checks before a human approves a quote."""

from stone_estimator.pipeline.models import MaterialCategory, Quote, ReviewFlag
from stone_estimator.pipeline.pricebook import PriceBook


def review_quote(quote: Quote, book: PriceBook) -> list[ReviewFlag]:
    """Return all review flags for a priced quote (pricing flags plus review checks).

    High-severity flags block approval until a person acknowledges them.
    """
    flags = list(quote.flags)
    if quote.total_cents <= 0:
        flags.append(ReviewFlag(code="zero_total", severity="high", message="Total is zero."))
    if quote.request.material_category is MaterialCategory.CHEVRON:
        flags.append(
            ReviewFlag(
                code="chevron_category_unknown",
                severity="medium",
                message="Chevron category and price are not defined yet.",
            )
        )
    if any(line.tentative for line in quote.line_items) or any(
        p.tentative for p in quote.request.pieces
    ):
        flags.append(
            ReviewFlag(code="tentative_items", severity="low", message="Quote has tentative items.")
        )
    if not book.confirmed_by_owner:
        flags.append(
            ReviewFlag(
                code="pricebook_unconfirmed",
                severity="medium",
                message="Price book not yet confirmed by the tenant owner.",
            )
        )
    return flags


def blocks_approval(flags: list[ReviewFlag]) -> bool:
    return any(f.severity == "high" for f in flags)
