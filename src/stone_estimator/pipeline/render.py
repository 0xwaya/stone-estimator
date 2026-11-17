"""Stage 4: render. Produce the branded quote PDF.

Branding is never stored in code. The caller passes the tenant's BrandProfile.
"""

from stone_estimator.pipeline.models import BrandProfile, Quote


def render_quote_pdf(quote: Quote, brand: BrandProfile) -> bytes:
    """Render an approved quote to PDF bytes using the tenant's BrandProfile.

    TODO:
    - Refuse to render unless quote.approved is True.
    - One-page letter layout: header with logo, client and project, scope,
      line items, totals, payment schedule, terms and closing.
    - Choose a PDF library suited to the deployment target.
    """
    raise NotImplementedError("render is not implemented yet")
