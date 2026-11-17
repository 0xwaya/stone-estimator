"""Stage 1: intake. Turn form data or pasted text into a draft QuoteRequest."""

from typing import Any

from stone_estimator.pipeline.models import QuoteRequest


def parse_intake(tenant_id: str, raw: str | dict[str, Any]) -> QuoteRequest:
    """Build a draft QuoteRequest from structured form data or free text.

    TODO:
    - Structured dict input: validate directly into QuoteRequest.
    - Free text: scrub personal data, call the model for strict JSON, validate it,
      and fail closed (raise) on invalid output. Never substitute defaults.
    - The result is a draft; the user must confirm it before pricing.
    """
    raise NotImplementedError("intake is not implemented yet")
