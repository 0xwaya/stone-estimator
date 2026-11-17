"""Stage 3: review. Deterministic sanity checks before a human approves a quote."""

from typing import Any

from stone_estimator.pipeline.models import Quote, ReviewFlag


def review_quote(quote: Quote, rates: dict[str, Any]) -> list[ReviewFlag]:
    """Return review flags for a priced quote.

    TODO:
    - Effective $/sq ft outside the tenant's band for the material.
    - Sealing on a material that does not need it.
    - Sink listed without a sink cutout, slab count implausible for the area.
    - High-severity flags block approval until a person acknowledges them.
    """
    raise NotImplementedError("review is not implemented yet")
