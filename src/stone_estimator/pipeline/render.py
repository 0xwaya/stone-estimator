"""Stage 4: render. Produce the quote PDF.

Branding is never stored in code. The caller passes the tenant's BrandProfile, loaded
from that tenant's branding config at render time. The rest of the pipeline is brand-free:
this is the only module that reads a BrandProfile.
"""

from datetime import date
from io import BytesIO
from pathlib import Path
from xml.sax.saxutils import escape

import yaml
from reportlab.lib import colors
from reportlab.lib.enums import TA_RIGHT
from reportlab.lib.pagesizes import LETTER
from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
from reportlab.lib.units import inch
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from stone_estimator.pipeline.models import BrandProfile, Quote
from stone_estimator.pipeline.pricebook import tenant_dir


class RenderError(RuntimeError):
    """The quote can't be rendered (for example, it isn't approved)."""


def load_brand_profile(data_dir: Path, tenant_id: str) -> BrandProfile:
    path = tenant_dir(data_dir, tenant_id) / "branding.yaml"
    if not path.is_file():
        raise RenderError(f"no branding config for tenant {tenant_id!r}")
    return BrandProfile.model_validate(yaml.safe_load(path.read_text(encoding="utf-8")))


def _xml(value: str) -> str:
    """Escape text that ReportLab's Paragraph parser treats as markup."""
    return escape(value)


def money(cents: int) -> str:
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    return f"{sign}${cents // 100:,}.{cents % 100:02d}"


def _qty(value: float) -> str:
    return f"{int(value)}" if float(value).is_integer() else f"{value:g}"


def render_quote_pdf(quote: Quote, brand: BrandProfile, allow_draft: bool = False) -> bytes:
    """Render a quote to PDF bytes using the tenant's BrandProfile.

    Refuses an unapproved quote unless ``allow_draft`` is set, in which case the page is
    marked DRAFT. Internal cost build-up is never rendered.
    """
    if not quote.approved and not allow_draft:
        raise RenderError("quote is not approved")

    primary = colors.HexColor(brand.primary_color)
    accent = colors.HexColor(brand.accent_color)
    styles = getSampleStyleSheet()
    body = ParagraphStyle("body", parent=styles["BodyText"], fontSize=9, leading=12)
    small = ParagraphStyle("small", parent=body, fontSize=8, leading=10, textColor=accent)
    heading = ParagraphStyle(
        "heading", parent=styles["Heading1"], fontSize=18, textColor=colors.white, spaceAfter=0
    )
    tagline = ParagraphStyle("tagline", parent=body, textColor=colors.white)
    section = ParagraphStyle(
        "section", parent=styles["Heading3"], fontSize=10, textColor=primary, spaceBefore=8
    )
    right = ParagraphStyle("right", parent=body, alignment=TA_RIGHT)

    buf = BytesIO()
    doc = SimpleDocTemplate(
        buf,
        pagesize=LETTER,
        leftMargin=0.6 * inch,
        rightMargin=0.6 * inch,
        topMargin=0.5 * inch,
        bottomMargin=0.6 * inch,
        title=f"Quote {quote.quote_number or ''}".strip(),
        author=brand.company_name,
    )
    width = doc.width
    story = []

    # Header band: everything here comes from the BrandProfile.
    header_left = [Paragraph(_xml(brand.company_name), heading)]
    if brand.tagline:
        header_left.append(Paragraph(_xml(brand.tagline), tagline))
    contact = " · ".join(_xml(x) for x in (brand.contact_phone, brand.contact_email) if x)
    if brand.website:
        contact = " · ".join(x for x in (contact, _xml(str(brand.website))) if x)
    header_right = [Paragraph(contact, ParagraphStyle("hc", parent=tagline, alignment=TA_RIGHT))]
    logo_cell = ""
    if brand.logo_path and Path(brand.logo_path).is_file():
        logo_cell = Image(brand.logo_path, width=0.8 * inch, height=0.8 * inch, kind="proportional")
    header = Table(
        [[logo_cell, header_left, header_right]],
        colWidths=[0.95 * inch, width * 0.5, width - 0.95 * inch - width * 0.5],
    )
    header.setStyle(
        TableStyle(
            [
                ("BACKGROUND", (0, 0), (-1, -1), primary),
                ("VALIGN", (0, 0), (-1, -1), "MIDDLE"),
                ("TOPPADDING", (0, 0), (-1, -1), 8),
                ("BOTTOMPADDING", (0, 0), (-1, -1), 8),
            ]
        )
    )
    story.append(header)
    story.append(Spacer(1, 10))

    number = quote.quote_number or "(unassigned)"
    if quote.quote_number and not quote.quote_number.startswith(brand.quote_number_prefix):
        number = f"{brand.quote_number_prefix}-{quote.quote_number}"
    quote_day = quote.request.quote_date or date.today()
    title = "Countertop Quote" + (" — DRAFT" if not quote.approved else "")
    meta = [
        [
            Paragraph(f"<b>{title}</b>", body),
            Paragraph(f"Quote No. {_xml(number)}<br/>Date {quote_day:%b %d, %Y}", right),
        ]
    ]
    t = Table(meta, colWidths=[width * 0.6, width * 0.4])
    story.append(t)

    req = quote.request
    material = quote.material_name or req.material_name
    parties = [
        [
            Paragraph("<b>PREPARED FOR</b>", small),
            Paragraph("<b>PROJECT</b>", small),
            Paragraph("<b>MATERIAL</b>", small),
        ],
        [
            Paragraph(
                "<br/>".join(
                    _xml(x)
                    for x in (req.customer.name, req.customer.company, req.customer.email)
                    if x
                ),
                body,
            ),
            Paragraph(f"{_xml(req.project_name)}<br/>{_xml(req.project_address)}", body),
            Paragraph(
                f"{_xml(material)}, {_xml(req.thickness)}"
                + (f"<br/><i>{_xml(quote.material_note)}</i>" if quote.material_note else ""),
                body,
            ),
        ],
    ]
    pt = Table(parties, colWidths=[width / 3] * 3)
    pt.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP")]))
    story.append(Spacer(1, 6))
    story.append(pt)

    story.append(Paragraph("Price", section))
    rows = [["DESCRIPTION", "QTY", "RATE", "AMOUNT"]]
    for line in quote.line_items:
        if not line.shown_on_quote:
            continue
        unit = "" if line.unit == "each" else f" {line.unit}"
        rows.append(
            [
                Paragraph(_xml(line.description), body),
                f"{_qty(line.qty)}{unit}",
                money(line.rate_cents),
                money(line.amount_cents),
            ]
        )
    if quote.tax_cents:
        rows.append(["Subtotal", "", "", money(quote.subtotal_cents)])
        rows.append(["Sales tax", "", "", money(quote.tax_cents)])
    rows.append(["Total", "", "", money(quote.total_cents)])
    lt = Table(rows, colWidths=[width * 0.58, width * 0.12, width * 0.14, width * 0.16])
    lt.setStyle(
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, 0), "Helvetica-Bold"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, 0), primary),
                ("LINEBELOW", (0, 0), (-1, 0), 0.75, accent),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), "Helvetica-Bold"),
                ("LINEABOVE", (0, -1), (-1, -1), 0.75, accent),
                ("VALIGN", (0, 0), (-1, -1), "TOP"),
            ]
        )
    )
    story.append(lt)

    story.append(Paragraph("Payment", section))
    pay_rows = [[inst.label, money(inst.amount_cents)] for inst in quote.payment_schedule]
    pay_rows.append(["Cash or Zelle", money(quote.total_cents)])
    if quote.card_total_cents is not None and quote.card_fee_cents is not None:
        pay_rows.append(
            [
                f"Card via payment link (fee {money(quote.card_fee_cents)})",
                money(quote.card_total_cents),
            ]
        )
    ptab = Table(pay_rows, colWidths=[width * 0.8, width * 0.2])
    ptab.setStyle(
        TableStyle([("ALIGN", (1, 0), (1, -1), "RIGHT"), ("FONTSIZE", (0, 0), (-1, -1), 9)])
    )
    story.append(ptab)

    if quote.valid_through:
        story.append(Spacer(1, 6))
        story.append(Paragraph(f"Valid through {quote.valid_through:%b %d, %Y}.", body))
    if brand.closing_text:
        story.append(Spacer(1, 10))
        story.append(Paragraph(_xml(brand.closing_text), body))

    footer_parts = (brand.legal_name or brand.company_name, brand.address)
    footer_text = " · ".join(x for x in footer_parts if x)

    def _footer(canvas, _doc) -> None:
        canvas.saveState()
        canvas.setFont("Helvetica", 7)
        canvas.setFillColor(accent)
        canvas.drawString(doc.leftMargin, 0.4 * inch, footer_text)
        if not quote.approved:
            canvas.setFont("Helvetica-Bold", 60)
            canvas.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
            canvas.translate(LETTER[0] / 2, LETTER[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "DRAFT")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
