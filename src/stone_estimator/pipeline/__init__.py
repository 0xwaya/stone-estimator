"""Quote pipeline: intake -> pricing -> review -> render.

Each stage is a plain, typed function. Pricing and review are deterministic code.
An AI model may be used only inside intake, to turn free text into a draft
QuoteRequest that the user confirms before it is priced.
"""

from stone_estimator.pipeline.intake import parse_intake
from stone_estimator.pipeline.materials import ResolvedMaterial, resolve_material
from stone_estimator.pipeline.models import (
    BrandProfile,
    LineItem,
    Piece,
    Quote,
    QuoteRequest,
    ReviewFlag,
)
from stone_estimator.pipeline.pricebook import PriceBook, PricingConfigError, load_pricebook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.render import RenderError, load_brand_profile, render_quote_pdf
from stone_estimator.pipeline.review import review_quote
from stone_estimator.pipeline.tax import CPA_NOTE, TaxConfigError, load_tax_table
from stone_estimator.pipeline.terms import TermsTemplate, payment_schedule, select_terms

__all__ = [
    "CPA_NOTE",
    "BrandProfile",
    "LineItem",
    "Piece",
    "PriceBook",
    "PricingConfigError",
    "Quote",
    "QuoteRequest",
    "RenderError",
    "ResolvedMaterial",
    "ReviewFlag",
    "TaxConfigError",
    "TermsTemplate",
    "load_brand_profile",
    "load_pricebook",
    "load_tax_table",
    "parse_intake",
    "price_quote",
    "review_quote",
    "render_quote_pdf",
    "resolve_material",
    "payment_schedule",
    "select_terms",
]
