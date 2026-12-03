from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader

from stone_estimator.pipeline.models import BrandProfile
from stone_estimator.pipeline.pricebook import PriceBook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.render import (
    RenderError,
    _contrast,
    _explicit_font_file,
    _font_file,
    _label_hex,
    _register_font_file,
    _tagline_size,
    display_website,
    load_brand_profile,
    render_quote_pdf,
)
from stone_estimator.pipeline.tax import TaxTable
from tests.conftest import make_request


def _text(pdf: bytes) -> str:
    return "\n".join(page.extract_text() for page in PdfReader(BytesIO(pdf)).pages)


@pytest.fixture
def approved_quote(example_book: PriceBook, tax_table: TaxTable):
    q = price_quote(make_request(addons={"kitchen_sink_cutout": 1}), example_book, tax_table)
    return q.model_copy(update={"approved": True, "quote_number": "1001"})


def test_renders_one_page_pdf_with_config_branding(approved_quote, data_dir: Path) -> None:
    brand = load_brand_profile(data_dir, "example")
    pdf = render_quote_pdf(approved_quote, brand)
    assert pdf.startswith(b"%PDF")
    reader = PdfReader(BytesIO(pdf))
    assert len(reader.pages) == 1
    text = _text(pdf)
    assert "EXAMPLE COUNTERTOPS" in text
    assert "SAMPLE STUDIO" in text
    assert "Countertop Quote" in text
    assert "PREPARED FOR" in text
    assert "PREPARED BY" in text
    assert "Project Scope" in text
    assert "Pricing" in text
    assert "PAYMENT OPTIONS" in text
    assert "Standard total" in text
    assert "Credit card Total $2,300.00 + 2.5% card processing fee $57.50" in text
    assert "Cash or Zelle" in text
    assert "Deposit & payment." in text
    assert "50% deposit ($1,150.00) due on acceptance" in text
    assert "Test project" in text
    assert "1 Example St" in text
    assert "Terms" in text
    assert "Example Countertops Co" in text
    assert "EX-1001" in text
    assert "$2,300.00" in text  # 40 x 55.00 + 100.00 cutout
    assert "$57.50" in text  # 2.5% card fee
    assert "$2,357.50" in text
    assert "example.com" in text
    assert "https://" not in text
    assert "Thank you for the opportunity." in text
    assert "Example Countertops LLC" not in text


def test_branding_comes_only_from_the_profile(approved_quote) -> None:
    a = _text(render_quote_pdf(approved_quote, BrandProfile(company_name="Zephyr Slab Works")))
    b = _text(render_quote_pdf(approved_quote, BrandProfile(company_name="Quill Stone Studio")))
    assert "Zephyr Slab Works" in a and "Zephyr Slab Works" not in b
    assert "Quill Stone Studio" in b and "Quill Stone Studio" not in a
    assert "Example Countertops" not in a


def test_markup_in_user_text_is_escaped(example_book: PriceBook, tax_table: TaxTable) -> None:
    quote = price_quote(
        make_request(
            customer={"name": "Smith & Sons", "company": "A < B"},
            project_name="Kitchen <nook>",
            project_address="1 A & B St",
            custom_items=[
                {"description": "Edge <bevel> & polish", "qty": 1, "unit_price_cents": 100}
            ],
        ),
        example_book,
        tax_table,
    ).model_copy(update={"approved": True, "quote_number": "1001"})
    pdf = render_quote_pdf(quote, BrandProfile(company_name="Zephyr & Co"))
    text = _text(pdf)
    assert "Smith & Sons" in text
    assert "A < B" in text
    assert "Kitchen <nook>" in text
    assert "1 A & B St" in text
    assert "Edge <bevel> & polish" in text
    assert "Zephyr & Co" in text


def test_refuses_unapproved_quote(approved_quote) -> None:
    draft = approved_quote.model_copy(update={"approved": False})
    with pytest.raises(RenderError):
        render_quote_pdf(draft, BrandProfile(company_name="Zephyr Slab Works"))
    assert render_quote_pdf(draft, BrandProfile(company_name="Z"), allow_draft=True)


def test_internal_breakdown_never_rendered(example_book: PriceBook, tax_table: TaxTable) -> None:
    q = price_quote(
        make_request(
            rate_cents_per_sq_ft=None,
            pricing_mode="cost_plus",
            slab_count=1,
            slab_unit_cost_cents=100_000,
        ),
        example_book,
        tax_table,
    ).model_copy(update={"approved": True})
    text = _text(render_quote_pdf(q, BrandProfile(company_name="Zephyr Slab Works")))
    assert "Handling" not in text and "Fabricator and installer" not in text


def _png(path: Path) -> None:
    import struct
    import zlib

    def chunk(tag: bytes, data: bytes) -> bytes:
        return (
            struct.pack(">I", len(data))
            + tag
            + data
            + struct.pack(">I", zlib.crc32(tag + data) & 0xFFFFFFFF)
        )

    raw = b"\x00\xff\x80\x40"
    path.write_bytes(
        b"\x89PNG\r\n\x1a\n"
        + chunk(b"IHDR", struct.pack(">IIBBBBB", 1, 1, 8, 2, 0, 0, 0))
        + chunk(b"IDAT", zlib.compress(raw))
        + chunk(b"IEND", b"")
    )


def test_example_brand_falls_back_without_fonts_and_draws_a_logo(
    approved_quote, data_dir: Path, tmp_path: Path
) -> None:
    tenant = tmp_path / "tenants" / "example"
    tenant.mkdir(parents=True)
    (tenant / "brand").mkdir()
    branding = (data_dir / "tenants" / "example" / "branding.yaml").read_text(encoding="utf-8")
    (tenant / "branding.yaml").write_text(branding, encoding="utf-8")
    (tenant / "brand" / "CormorantGaramond-VariableFont_wght.ttf").write_bytes(b"not-a-font")
    brand = load_brand_profile(tmp_path, "example")
    missing = render_quote_pdf(approved_quote, brand, brand_dir=tenant)
    assert missing.startswith(b"%PDF")
    assert b"Helvetica" in missing
    assert b"Helvetica-BoldOblique" not in missing
    assert b"Helvetica-Oblique" not in missing
    assert "Example Countertops Co" in _text(missing)

    logo = tenant / "brand" / "mark.png"
    _png(logo)
    branded = brand.model_copy(update={"logo_path": "brand/mark.png"})
    pdf = render_quote_pdf(approved_quote, branded, brand_dir=tenant)
    images = list(PdfReader(BytesIO(pdf)).pages[0].images)
    assert images
    text = _text(pdf)
    assert "Example Countertops Co" in text
    assert "Thank you for the opportunity." in text
    assert "example.com" in text
    assert "https://" not in text
    assert "Example Countertops LLC" not in text
    assert "PAYMENT OPTIONS" in text
    assert b"Helvetica-BoldOblique" not in pdf


def test_font_registration_follows_the_file_bytes(tmp_path: Path) -> None:
    regular = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    if not regular.is_file() or not bold.is_file():
        pytest.skip("DejaVu fonts are not installed")
    first = tmp_path / "a" / "Body-Regular.ttf"
    second = tmp_path / "b" / "Body-Regular.ttf"
    first.parent.mkdir()
    second.parent.mkdir()
    first.write_bytes(regular.read_bytes())
    second.write_bytes(bold.read_bytes())
    first_key = _register_font_file(first)
    second_key = _register_font_file(second)
    assert first_key and second_key
    assert first_key != second_key
    assert _register_font_file(first) == first_key


def test_name_match_skips_variable_fonts_and_prefers_exact_files(tmp_path: Path) -> None:
    brand = tmp_path / "brand"
    brand.mkdir()
    (brand / "Manrope-VariableFont_wght.ttf").write_bytes(b"variable")
    regular = brand / "Manrope-Regular.ttf"
    regular.write_bytes(b"regular")
    assert _font_file(tmp_path, "Manrope") == regular
    bold = brand / "Manrope-Bold.ttf"
    bold.write_bytes(b"bold")
    assert _explicit_font_file(tmp_path, "Manrope-Bold.ttf") == bold
    chosen = _explicit_font_file(tmp_path, "Manrope-Bold.ttf") or _font_file(tmp_path, "Manrope")
    assert chosen == bold
    assert display_website("https://example.com/") == "example.com"
    assert display_website("http://example.com/path/") == "example.com/path"


def test_custom_body_font_family_renders_bold_and_italic(approved_quote, tmp_path: Path) -> None:
    regular = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    if not regular.is_file() or not bold.is_file():
        pytest.skip("DejaVu fonts are not installed")
    brand_dir = tmp_path / "tenant"
    (brand_dir / "brand").mkdir(parents=True)
    (brand_dir / "brand" / "Body-Regular.ttf").write_bytes(regular.read_bytes())
    (brand_dir / "brand" / "Body-Bold.ttf").write_bytes(bold.read_bytes())
    quote = approved_quote.model_copy(
        update={"material_note": "Offered as an equal to the specified material."}
    )
    brand = BrandProfile(
        company_name="Example Countertops Co",
        body_font_file="Body-Regular.ttf",
        body_bold_font_file="Body-Bold.ttf",
        closing_text="Thank you.",
    )
    pdf = render_quote_pdf(quote, brand, brand_dir=brand_dir)
    assert pdf.startswith(b"%PDF")
    assert b"Helvetica-BoldOblique" not in pdf
    assert b"Helvetica-Oblique" not in pdf
    text = _text(pdf)
    assert "PREPARED FOR" in text
    assert "Offered as an equal" in text


def test_scope_uses_areas_and_notes(example_book: PriceBook, tax_table: TaxTable) -> None:
    quote = price_quote(
        make_request(
            sq_ft_override=None,
            notes="Remove the old tops.",
            pieces=[
                {"area": "Kitchen", "label": "Perimeter", "length_in": 120, "depth_in": 26},
                {"area": "Bath", "label": "Vanity", "length_in": 48, "depth_in": 22},
            ],
        ),
        example_book,
        tax_table,
    ).model_copy(update={"approved": True, "quote_number": "1001"})
    text = _text(render_quote_pdf(quote, BrandProfile(company_name="Zephyr Slab Works")))
    assert "KITCHEN COUNTERTOPS" in text
    assert "BATH COUNTERTOPS" in text
    assert "Perimeter" in text
    assert "Vanity" in text
    assert "Remove the old tops." in text


def test_terms_placeholders_and_schedule_bullet(approved_quote) -> None:
    brand = BrandProfile(
        company_name="Zephyr Slab Works",
        terms=[{"title": "Cards", "body": "Fee {card_fee_pct} is {card_fee}; total {card_total}."}],
    )
    text = _text(render_quote_pdf(approved_quote, brand))
    assert "Fee 2.5% is $57.50; total $2,357.50." in text
    assert "Deposit & payment." in text
    assert "50% deposit ($1,150.00) due on acceptance" in text
    assert "the remaining 50% ($1,150.00) is due on installation day" in text


def test_deposit_wording_matches_the_split(example_book: PriceBook, tax_table: TaxTable) -> None:
    brand = BrandProfile(company_name="Zephyr Slab Works")

    def text_for(kind: str) -> str:
        quote = price_quote(
            make_request(terms_override=kind, addons={"kitchen_sink_cutout": 1}),
            example_book,
            tax_table,
        ).model_copy(update={"approved": True, "quote_number": "1001"})
        return _text(render_quote_pdf(quote, brand))

    sixty = text_for("sixty_forty")
    assert "60% deposit ($1,380.00) due on acceptance" in sixty
    assert "the remaining 40% ($920.00) is due on installation day" in sixty
    lump = text_for("lump_sum")
    assert "100% ($2,300.00) is due on installation day, once installation is complete." in lump


def test_long_tagline_shrinks_to_one_line_before_wrapping() -> None:
    from reportlab.pdfbase import pdfmetrics

    text = "Stone work, measured and installed"
    font = "Helvetica"
    wide = pdfmetrics.stringWidth(text, font, 11)
    fitted = _tagline_size(text, font, wide - 8, max_size=11, min_size=9)
    assert fitted < 11
    assert fitted >= 9
    assert pdfmetrics.stringWidth(text, font, fitted) <= wide - 8
    huge = "A very long tagline " * 8
    assert _tagline_size(huge, font, 180, max_size=11, min_size=9) == 9


def test_footer_uses_legal_dba_when_closing_is_empty(approved_quote) -> None:
    brand = BrandProfile(
        company_name="Zephyr Slab Works",
        legal_name="Zephyr Holdings LLC",
        contact_phone="(555) 010-0000",
        contact_email="quotes@example.com",
        website="https://example.com/",
    )
    text = _text(render_quote_pdf(approved_quote, brand))
    assert "Zephyr Holdings LLC" in text
    assert "dba" in text
    assert "example.com" in text
    assert "https://" not in text


def test_light_accent_is_darkened_for_labels() -> None:
    darkened = _label_hex("#F6E27A", "#1F2937")
    assert darkened != "#F6E27A"
    assert _contrast(darkened, "#FFFFFF") >= 4.5
    assert _label_hex("#B45309", "#1F2937").upper() == "#B45309"


def test_later_page_repeats_the_footer(example_book: PriceBook, tax_table: TaxTable) -> None:
    items = [
        {"description": f"Extra line {index:02d}", "qty": 1, "unit_price_cents": 100}
        for index in range(28)
    ]
    quote = price_quote(
        make_request(custom_items=items),
        example_book,
        tax_table,
    ).model_copy(update={"approved": True, "quote_number": "1001"})
    brand = BrandProfile(company_name="Zephyr Slab Works", closing_text="Thank you.")
    pdf = render_quote_pdf(quote, brand)
    reader = PdfReader(BytesIO(pdf))
    assert len(reader.pages) >= 2
    assert "Thank you." in (reader.pages[0].extract_text() or "")
    assert "Thank you." in (reader.pages[-1].extract_text() or "")


def test_tax_row_appears_only_when_taxed(example_book: PriceBook, tax_table: TaxTable) -> None:
    taxed = price_quote(
        make_request(business_fixture=True, project_county="Hamilton"),
        example_book,
        tax_table,
    ).model_copy(update={"approved": True, "quote_number": "1001"})
    text = _text(render_quote_pdf(taxed, BrandProfile(company_name="Zephyr Slab Works")))
    assert "Sales tax" in text
    assert "Subtotal" in text
    assert taxed.tax_cents > 0


def test_missing_branding_config_errors(data_dir: Path) -> None:
    with pytest.raises(RenderError):
        load_brand_profile(data_dir, "t001")  # real tenant branding is not in the repo
