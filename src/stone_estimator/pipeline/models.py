"""Typed models shared by the pipeline stages.

Money is stored as integer cents. No tenant-specific values live in code:
prices, terms and branding come from each tenant's configuration.
"""

from datetime import date
from enum import StrEnum

from pydantic import BaseModel, Field, HttpUrl


class MaterialCategory(StrEnum):
    QUARTZ = "quartz"
    GRANITE = "granite"
    QUARTZITE = "quartzite"
    MARBLE = "marble"
    CHEVRON = "chevron"  # TODO: category and price band to be defined (see HANDOFF.md open items)
    OTHER = "other"


class Customer(BaseModel):
    name: str
    company: str | None = None
    email: str | None = None
    phone: str | None = None
    billing_address: str | None = None


class Piece(BaseModel):
    area: str = Field(description="Room or area, e.g. 'Kitchen'")
    label: str = Field(description="Piece name, e.g. 'Island'")
    length_in: float = Field(gt=0)
    depth_in: float = Field(gt=0)
    tentative: bool = False


class QuoteRequest(BaseModel):
    """Confirmed job inputs. Pricing runs only on a confirmed QuoteRequest."""

    tenant_id: str
    customer: Customer
    project_name: str
    project_address: str
    project_state: str | None = Field(
        default=None,
        pattern=r"^[A-Z]{2}$",
        description="Two-letter state for tax lookup; None means the tenant's default state",
    )
    material_category: MaterialCategory
    material_name: str
    specified_material: str | None = Field(
        default=None, description="Material as written in the spec or drawings, e.g. 'Corian'"
    )
    material_override: bool = Field(
        default=False,
        description="Per-job override: quote the specified material as written, skip substitution",
    )
    thickness: str = Field(pattern=r"^(2cm|3cm)$")
    pieces: list[Piece] = Field(default_factory=list)
    sq_ft_override: float | None = Field(default=None, gt=0)
    slab_count: int | None = Field(default=None, ge=1)
    addons: dict[str, int] = Field(
        default_factory=dict,
        description="Add-on code -> quantity (cutouts, edges, splash, removal)",
    )
    promo_codes: list[str] = Field(default_factory=list)
    notes: str | None = None


class LineItem(BaseModel):
    kind: str = Field(description="material | labor | addon | promo | adjustment | tax | fee")
    description: str
    qty: float
    unit: str
    rate_cents: int
    amount_cents: int
    tentative: bool = False
    shown_on_quote: bool = True


class ReviewFlag(BaseModel):
    code: str
    severity: str = Field(pattern=r"^(low|medium|high)$")
    message: str


class PaymentInstallment(BaseModel):
    label: str
    amount_cents: int


class Quote(BaseModel):
    tenant_id: str
    quote_number: str | None = None
    request: QuoteRequest
    line_items: list[LineItem]
    subtotal_cents: int
    tax_cents: int = 0
    total_cents: int
    payment_schedule: list[PaymentInstallment] = Field(default_factory=list)
    flags: list[ReviewFlag] = Field(default_factory=list)
    valid_through: date | None = None
    approved: bool = False


class BrandProfile(BaseModel):
    """Per-tenant branding, applied only when a quote is rendered."""

    company_name: str
    logo_url: HttpUrl | None = None
    primary_color: str = Field(default="#111827", pattern=r"^#[0-9A-Fa-f]{6}$")
    accent_color: str = Field(default="#6B7280", pattern=r"^#[0-9A-Fa-f]{6}$")
    heading_font: str | None = None
    body_font: str | None = None
    contact_email: str | None = None
    contact_phone: str | None = None
    website: HttpUrl | None = None
    address: str | None = None
    quote_number_prefix: str = "Q"
    closing_text: str | None = None
