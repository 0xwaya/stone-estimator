"""Tenant price book, branding, and brand files round-trip through SQLite.

Synthetic fixtures only. No production database is contacted.
"""

import shutil
import struct
import zlib
from io import BytesIO
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient
from pypdf import PdfReader

from stone_estimator.api.estimate import run_estimate_check
from stone_estimator.config import Settings, get_settings
from stone_estimator.db.models import Base
from stone_estimator.db.session import (
    dispose_engine,
    make_engine,
    make_session_factory,
    open_tenant_session,
)
from stone_estimator.main import create_app
from stone_estimator.pipeline.pricebook import load_pricebook
from stone_estimator.pipeline.pricing import price_quote
from stone_estimator.pipeline.render import load_brand_profile, render_quote_pdf
from stone_estimator.pipeline.tax import load_tax_table
from stone_estimator.stone.catalog import save_supplier_catalog
from stone_estimator.stone.config_store import brand_files_from_store, import_tenant_config
from stone_estimator.stone.import_db_config import main
from stone_estimator.stone.suppliers import parse_source
from tests.conftest import DATA_DIR, make_request

TENANT = "fixture"
COST_PLUS_BPS = 1111


def _png(path: Path) -> None:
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


def _book(*, granite: bool, cost_plus: bool) -> dict:
    materials: dict = {
        "quartz": {"thickness": "3cm", "min_cents_per_sq_ft": 1000, "max_cents_per_sq_ft": 9000}
    }
    if granite:
        materials["granite"] = {
            "thickness": "3cm",
            "min_cents_per_sq_ft": 1000,
            "max_cents_per_sq_ft": 9000,
        }
    payload: dict = {
        "tenant_id": TENANT,
        "currency": "USD",
        "default_state": "OH",
        "price_lists": [
            {"id": "synthetic", "effective_from": "2026-01-01", "materials": materials}
        ],
        "terms": {"small_job_max_sq_ft": 10, "large_job_min_sq_ft": 100},
        "payment": {"card_fee_bps": 0},
    }
    if cost_plus:
        payload["cost_plus"] = {
            "slab_markup_bps": COST_PLUS_BPS,
            "fab_install_cents_per_sq_ft": 100,
            "fabricator_installer_cents_per_sq_ft": 100,
            "min_profit_cents": 0,
            "min_profit_small_job_cents": 0,
            "small_job_max_sq_ft": 1,
        }
    return payload


def _write_yaml(path: Path, payload: dict) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(yaml.safe_dump(payload, sort_keys=False), encoding="utf-8")


def _database(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    url = f"sqlite:///{tmp_path / 'config.db'}"
    monkeypatch.setenv("STONE_ESTIMATOR_DATABASE_URL", url)
    get_settings.cache_clear()
    dispose_engine()
    engine = make_engine(url)
    Base.metadata.create_all(engine)
    engine.dispose()


def _stage_private(root: Path) -> Path:
    private = root / "private"
    tenant = private / "tenants" / TENANT
    _write_yaml(tenant / "pricebook.yaml", _book(granite=True, cost_plus=True))
    _write_yaml(
        tenant / "branding.yaml",
        {
            "company_name": "Fixture Stone Co",
            "logo_path": "/var/empty/not-on-this-machine/mark.png",
            "heading_font_file": "/opt/private/Body-Regular.ttf",
            "body_font_file": "Body-Regular.ttf",
            "body_bold_font_file": "Body-Bold.ttf",
            "primary_color": "#1F2937",
            "accent_color": "#B45309",
        },
    )
    brand = tenant / "brand"
    brand.mkdir(parents=True)
    _png(brand / "mark.png")
    regular = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans.ttf")
    bold = Path("/usr/share/fonts/truetype/dejavu/DejaVuSans-Bold.ttf")
    if regular.is_file():
        (brand / "Body-Regular.ttf").write_bytes(regular.read_bytes())
    if bold.is_file():
        (brand / "Body-Bold.ttf").write_bytes(bold.read_bytes())
    return private


def _stage_public(root: Path) -> Path:
    """A checkout-like directory whose price book lacks the stored cost-plus block."""
    public = root / "public"
    shutil.copytree(DATA_DIR / "tax", public / "tax")
    _write_yaml(
        public / "tenants" / TENANT / "pricebook.yaml",
        _book(granite=False, cost_plus=False),
    )
    fixture = (
        Path(__file__).resolve().parent / "fixtures" / "suppliers" / "example-mont-pricelist.txt"
    )
    save_supplier_catalog(public, TENANT, "example-mont", parse_source("mont", fixture))
    return public


def test_database_pricebook_wins_and_brand_files_render(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _database(tmp_path, monkeypatch)
    private = _stage_private(tmp_path)
    assert main(["--tenant", TENANT, "--data-dir", str(private)]) == 0
    printed = capsys.readouterr().out
    assert "pricebook=yes" in printed
    assert "branding=yes" in printed
    assert "assets=" in printed
    assert "cost_plus" not in printed
    assert str(COST_PLUS_BPS) not in printed

    public = _stage_public(tmp_path)
    book = load_pricebook(public, TENANT)
    assert book.cost_plus is not None
    assert book.cost_plus.slab_markup_bps == COST_PLUS_BPS
    assert "granite" in book.price_lists[0].materials

    app = create_app()
    app.dependency_overrides[get_settings] = lambda: Settings(
        data_dir=public, database_url=get_settings().database_url
    )
    client = TestClient(app)
    checked = client.post(
        "/v1/estimate/check",
        json={
            "tenant_id": TENANT,
            "customer": {"name": "Test Customer"},
            "project_name": "Test project",
            "project_address": "1 Example St",
            "project_state": "OH",
            "material_category": "granite",
            "material_name": "Example",
            "thickness": "3cm",
            "sq_ft_override": 40,
            "rate_cents_per_sq_ft": 5500,
            "customer_relationship": "repeat",
        },
    )
    assert checked.status_code == 200
    body = checked.json()
    assert "internal_breakdown" not in body
    assert [option["tier"] for option in body["budget_options"]["options"]] == [
        "good",
        "better",
        "best",
    ]

    refused = client.post(
        "/v1/estimate/check",
        json={
            "tenant_id": TENANT,
            "customer": {"name": "Test Customer"},
            "project_name": "Test project",
            "project_address": "1 Example St",
            "project_state": "OH",
            "material_category": "quartz",
            "material_name": "Example White",
            "thickness": "3cm",
            "sq_ft_override": 40,
            "pricing_mode": "cost_plus",
            "slab_count": 1,
            "slab_unit_cost_cents": 100,
            "rate_cents_per_sq_ft": None,
        },
    )
    assert refused.status_code == 403

    keyed = run_estimate_check(
        make_request(
            tenant_id=TENANT,
            pricing_mode="cost_plus",
            slab_count=1,
            slab_unit_cost_cents=100,
            rate_cents_per_sq_ft=None,
        ),
        Settings(data_dir=public, database_url=get_settings().database_url),
        keyed=True,
    )
    assert keyed.include_internal is True
    assert keyed.internal_breakdown
    assert "internal_breakdown" in keyed.model_dump(mode="json")

    brand = load_brand_profile(public, TENANT)
    assert brand.company_name == "Fixture Stone Co"
    files = brand_files_from_store(TENANT)
    assert files is not None
    assert "mark.png" in files
    quote = price_quote(
        make_request(tenant_id=TENANT),
        book,
        load_tax_table(public),
    ).model_copy(update={"approved": True, "quote_number": "1"})
    pdf = render_quote_pdf(
        quote,
        brand,
        brand_dir=public / "tenants" / TENANT,
        brand_files=files,
    )
    assert pdf.startswith(b"%PDF")
    assert "Fixture Stone Co" in "\n".join(
        page.extract_text() or "" for page in PdfReader(BytesIO(pdf)).pages
    )
    assert list(PdfReader(BytesIO(pdf)).pages[0].images)
    dispose_engine()
    get_settings.cache_clear()


def test_files_are_used_when_the_database_has_no_config_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _database(tmp_path, monkeypatch)
    data = tmp_path / "data"
    shutil.copytree(DATA_DIR / "tax", data / "tax")
    shutil.copytree(DATA_DIR / "tenants" / "example", data / "tenants" / "example")
    book = load_pricebook(data, "example")
    assert book.tenant_id == "example"
    dispose_engine()
    get_settings.cache_clear()


def test_import_of_an_empty_directory_fails(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _database(tmp_path, monkeypatch)
    empty = tmp_path / "empty"
    empty.mkdir()
    assert main(["--tenant", "absent", "--data-dir", str(empty)]) == 1
    assert "nothing was imported" in capsys.readouterr().out
    dispose_engine()
    get_settings.cache_clear()


def test_unreadable_asset_keeps_the_stored_row(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    _database(tmp_path, monkeypatch)
    private = _stage_private(tmp_path)
    engine = make_engine(get_settings().database_url)
    factory = make_session_factory(engine)
    try:
        with open_tenant_session(factory, TENANT) as session:
            imported = import_tenant_config(private, TENANT, session)
        original = brand_files_from_store(TENANT)
        assert original is not None and b"PNG" in original["mark.png"]
        read_bytes = Path.read_bytes

        def unreadable(self: Path) -> bytes:
            if self.name == "mark.png":
                raise OSError("transient read")
            return read_bytes(self)

        monkeypatch.setattr(Path, "read_bytes", unreadable)
        with open_tenant_session(factory, TENANT) as session:
            again = import_tenant_config(private, TENANT, session)
    finally:
        engine.dispose()
    assert imported.asset_count >= 1
    assert again.failed >= 1
    assert again.removed == 0
    kept = brand_files_from_store(TENANT)
    assert kept is not None
    assert kept["mark.png"] == original["mark.png"]
    dispose_engine()
    get_settings.cache_clear()


def test_import_is_idempotent_and_scoped(tmp_path: Path, monkeypatch: pytest.MonkeyPatch) -> None:
    _database(tmp_path, monkeypatch)
    private = _stage_private(tmp_path)
    engine = make_engine(get_settings().database_url)
    factory = make_session_factory(engine)
    try:
        with open_tenant_session(factory, TENANT) as session:
            first = import_tenant_config(private, TENANT, session)
        with open_tenant_session(factory, TENANT) as session:
            second = import_tenant_config(private, TENANT, session)
    finally:
        engine.dispose()
    assert first.pricebook and first.branding and first.asset_count >= 1
    assert second.pricebook and second.branding
    assert second.asset_count == first.asset_count
    assert brand_files_from_store("other-tenant") is None
    dispose_engine()
    get_settings.cache_clear()
