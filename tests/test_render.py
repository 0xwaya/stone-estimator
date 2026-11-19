from io import BytesIO
from pathlib import Path

import pytest
from pypdf import PdfReader

from stone_estimator.pipeline.models import BrandProfile
from stone_estimator.pipeline.pricebook import PriceBook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.render import (
    RenderError,
    _explicit_font_file,
    _font_file,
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
    assert "Example Countertops Co" in text
    assert "EX-1001" in text
    assert "$2,300.00" in text  # 40 x 55.00 + 100.00 cutout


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
    assert "100 Example Ave" in text
    assert b"Helvetica-BoldOblique" not in pdf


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


def test_missing_branding_config_errors(data_dir: Path) -> None:
    with pytest.raises(RenderError):
        load_brand_profile(data_dir, "t001")  # real tenant branding is not in the repo
