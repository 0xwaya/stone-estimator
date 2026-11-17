"""Stage 2: pricing. Deterministic, pure, integer cents. No I/O and no AI."""

from typing import Any

from stone_estimator.pipeline.models import Quote, QuoteRequest


def price_quote(request: QuoteRequest, rates: dict[str, Any]) -> Quote:
    """Price a confirmed QuoteRequest using a tenant's rates snapshot.

    TODO:
    - Round each piece up to a whole sq ft (or use sq_ft_override).
    - Range mode and cost-plus mode, driven entirely by `rates`.
    - Add-ons, promos, payment schedule and optional tax from tenant config.
    - Same inputs must always produce the same quote, to the cent.
    """
    raise NotImplementedError("pricing is not implemented yet")
