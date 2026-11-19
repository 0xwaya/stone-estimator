"""Stage 4: render. Produce the quote PDF.

Branding is never stored in code. The caller passes the tenant's BrandProfile, loaded
from that tenant's branding config at render time. The rest of the pipeline is brand-free:
this is the only module that reads a BrandProfile.
"""

import re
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
from reportlab.pdfbase import pdfmetrics
from reportlab.pdfbase.ttfonts import TTFont
from reportlab.platypus import Image, Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

from stone_estimator.pipeline.models import BrandProfile, Quote
from stone_estimator.pipeline.pricebook import tenant_dir


class RenderError(RuntimeError):
    """The quote can't be rendered (for example, it isn't approved)."""


def _normalize_font_name(name: str) -> str:
    return re.sub(r"[^a-z0-9]", "", name.casefold())


def _font_folders(brand_dir: Path | None) -> list[Path]:
    if brand_dir is None:
        return []
    return [folder for folder in (brand_dir / "brand", brand_dir) if folder.is_dir()]


def _explicit_font_file(brand_dir: Path | None, relative: str | None) -> Path | None:
    """Resolve a file named in the profile, relative to the brand folder."""
    if brand_dir is None or not relative:
        return None
    raw = Path(relative)
    if raw.is_absolute():
        return raw if raw.is_file() else None
    for folder in _font_folders(brand_dir):
        candidate = folder / raw
        if candidate.is_file():
            return candidate
    return None


def _font_file(brand_dir: Path | None, font_name: str | None) -> Path | None:
    """Match a static TTF/OTF by face name. Variable-font files are skipped."""
    if brand_dir is None or not font_name:
        return None
    needle = _normalize_font_name(font_name)
    if not needle:
        return None
    for folder in _font_folders(brand_dir):
        matches = [*folder.glob("*.ttf"), *folder.glob("*.otf"), *folder.glob("*.TTF")]
        for path in sorted(matches):
            if "variablefont" in _normalize_font_name(path.name):
                continue
            if needle in _normalize_font_name(path.stem):
                return path
    return None


def _register_font_file(path: Path | None) -> str | None:
    if path is None:
        return None
    key = "brand-" + (_normalize_font_name(path.name)[:48] or "face")
    try:
        if key not in pdfmetrics.getRegisteredFontNames():
            pdfmetrics.registerFont(TTFont(key, str(path)))
        pdfmetrics.getFont(key)
        return key
    except Exception:
        return None


def _brand_faces(brand: BrandProfile, brand_dir: Path | None) -> tuple[str, str, str]:
    """Heading, body, and bold face names. Bold is never an oblique face.

    Exact ``*_font_file`` paths win. Name matching is the fallback and ignores
    ``*VariableFont*`` files. ``<b>`` in paragraphs maps to the bold file.
    """
    heading_path = _explicit_font_file(brand_dir, brand.heading_font_file) or _font_file(
        brand_dir, brand.heading_font
    )
    body_path = _explicit_font_file(brand_dir, brand.body_font_file) or _font_file(
        brand_dir, brand.body_font
    )
    bold_path = _explicit_font_file(brand_dir, brand.body_bold_font_file) or heading_path
    heading = _register_font_file(heading_path) or "Helvetica"
    body = _register_font_file(body_path) or "Helvetica"
    bold = _register_font_file(bold_path) or "Helvetica-Bold"
    if body == "Helvetica":
        bold = "Helvetica-Bold"
    else:
        pdfmetrics.registerFontFamily(body, normal=body, bold=bold, italic=body, boldItalic=bold)
    return heading, body, bold


def display_website(website: str | None) -> str | None:
    """Show a site without its scheme or a trailing slash."""
    if not website:
        return None
    text = re.sub(r"^[a-z][a-z0-9+.-]*://", "", str(website).strip(), flags=re.I)
    text = text.rstrip("/")
    return text or None


def _resolve_logo(logo_path: str | None, brand_dir: Path | None) -> Path | None:
    if not logo_path:
        return None
    raw = Path(logo_path)
    candidates = [raw] if raw.is_absolute() else []
    if brand_dir is not None and not raw.is_absolute():
        candidates.extend([brand_dir / raw, brand_dir / "brand" / raw.name])
    elif raw.is_absolute():
        candidates = [raw]
    for path in candidates:
        if path.is_file():
            return path
    return None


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


def render_quote_pdf(
    quote: Quote,
    brand: BrandProfile,
    allow_draft: bool = False,
    brand_dir: Path | None = None,
) -> bytes:
    """Render a quote to PDF bytes using the tenant's BrandProfile.

    Refuses an unapproved quote unless ``allow_draft`` is set, in which case the page is
    marked DRAFT. Internal cost build-up is never rendered.

    ``brand_dir`` is the tenant directory that holds ``branding.yaml``. Fonts and
    the logo are read from ``brand_dir/brand`` when the profile names them. A missing
    or unloadable font falls back to Helvetica. Nothing about a real shop is hardcoded.
    """
    if not quote.approved and not allow_draft:
        raise RenderError("quote is not approved")

    primary = colors.HexColor(brand.primary_color)
    accent = colors.HexColor(brand.accent_color)
    heading_face, body_face, bold_face = _brand_faces(brand, brand_dir)
    styles = getSampleStyleSheet()
    body = ParagraphStyle(
        "body", parent=styles["BodyText"], fontName=body_face, fontSize=9, leading=12
    )
    small = ParagraphStyle(
        "small", parent=body, fontName=body_face, fontSize=8, leading=10, textColor=primary
    )
    heading = ParagraphStyle(
        "heading",
        parent=styles["Heading1"],
        fontName=heading_face,
        fontSize=18,
        textColor=accent,
        spaceAfter=0,
    )
    tagline = ParagraphStyle("tagline", parent=body, fontName=heading_face, textColor=accent)
    section = ParagraphStyle(
        "section",
        parent=styles["Heading3"],
        fontName=bold_face,
        fontSize=10,
        leading=13,
        textColor=primary,
        spaceBefore=8,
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
    contact_bits = [
        brand.contact_phone,
        brand.contact_email,
        display_website(str(brand.website) if brand.website else None),
    ]
    contact_html = "<br/>".join(_xml(bit) for bit in contact_bits if bit)
    contact_style = ParagraphStyle(
        "hc", parent=tagline, fontName=body_face, fontSize=8, leading=11, alignment=TA_RIGHT
    )
    header_right = [Paragraph(contact_html, contact_style)] if contact_html else ""
    logo_cell = ""
    logo = _resolve_logo(brand.logo_path, brand_dir)
    if logo is not None:
        logo_cell = Image(str(logo), width=0.8 * inch, height=0.8 * inch, kind="proportional")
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
                ("FONTNAME", (0, 0), (-1, -1), body_face),
                ("FONTNAME", (0, 0), (-1, 0), bold_face),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
                ("TEXTCOLOR", (0, 0), (-1, 0), primary),
                ("LINEBELOW", (0, 0), (-1, 0), 0.75, accent),
                ("ALIGN", (1, 0), (-1, -1), "RIGHT"),
                ("FONTNAME", (0, -1), (-1, -1), bold_face),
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
        TableStyle(
            [
                ("FONTNAME", (0, 0), (-1, -1), body_face),
                ("ALIGN", (1, 0), (1, -1), "RIGHT"),
                ("FONTSIZE", (0, 0), (-1, -1), 9),
            ]
        )
    )
    story.append(ptab)

    if quote.valid_through:
        story.append(Spacer(1, 6))
        story.append(Paragraph(f"Valid through {quote.valid_through:%b %d, %Y}.", body))

    footer_face = body_face
    footer_line = brand.closing_text or ""
    if brand.closing_text:
        address_line = brand.address or ""
    else:
        address_bits = (brand.legal_name or brand.company_name, brand.address)
        address_line = " · ".join(bit for bit in address_bits if bit)

    def _footer(canvas, _doc) -> None:
        canvas.saveState()
        canvas.setFillColor(primary)
        canvas.setFont(footer_face, 8)
        if footer_line:
            canvas.drawString(doc.leftMargin, 0.48 * inch, footer_line)
        canvas.setFont(footer_face, 7)
        canvas.drawString(doc.leftMargin, 0.32 * inch, address_line)
        if not quote.approved:
            canvas.setFont("Helvetica-Bold", 60)
            canvas.setFillColor(colors.Color(0.8, 0.1, 0.1, alpha=0.12))
            canvas.translate(LETTER[0] / 2, LETTER[1] / 2)
            canvas.rotate(35)
            canvas.drawCentredString(0, 0, "DRAFT")
        canvas.restoreState()

    doc.build(story, onFirstPage=_footer, onLaterPages=_footer)
    return buf.getvalue()
