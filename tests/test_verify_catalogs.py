"""Catalog verification against synthetic page text. No real supplier costs."""

from datetime import date
from pathlib import Path

from stone_estimator.stone.catalog import (
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    UnitConfidence,
    finalize_item,
)
from stone_estimator.stone.textio import read_source_pages
from stone_estimator.stone.verify_catalogs import (
    assign_page_numbers,
    format_report,
    verify_catalog,
)

FIXTURE = Path(__file__).resolve().parent / "fixtures" / "suppliers" / "example-verify-pages.txt"


def _item(name: str, cents: int, *, size: str | None = None, page: int | None = None):
    return finalize_item(
        SupplierCatalogItem(
            category="quartz",
            color_name=name,
            thickness="3cm",
            price_cents=cents,
            unit=PriceUnit.PER_SQ_FT,
            unit_as_printed="SQ.FT",
            unit_confidence=UnitConfidence.PRINTED,
            slab_size=size,
            page_number=page,
        )
    )


def test_read_source_pages_splits_form_feed() -> None:
    pages = read_source_pages(FIXTURE)
    assert [n for n, _ in pages] == [1, 2]
    assert "Example Alpha" in pages[0][1]
    assert "Example Beta" in pages[1][1]


def test_verify_matches_printed_name_price_and_size() -> None:
    pages = read_source_pages(FIXTURE)
    catalog = SupplierCatalog(
        supplier="Example Supplier",
        effective_date=date(2026, 1, 1),
        source_file=FIXTURE.name,
        items=[
            _item("Example Alpha", 1200, size="126x63", page=1),
            _item("Example Beta", 1850, size="127 x 64 in", page=2),
            _item("Example Gamma", 2200, page=2),
        ],
    )
    catalog = assign_page_numbers(catalog, pages)
    result = verify_catalog(catalog, pages, catalog_id="example-verify")
    assert result.item_count == 3
    assert result.matched_count == 3
    assert result.mismatch_count == 0
    assert result.match_rate == 1.0
    report = format_report([result])
    assert "3 matched (100.0%)" in report
    assert "$" not in report.split("mismatch:")[0] or "12.00" not in report


def test_verify_reports_name_and_price_mismatches_without_costs() -> None:
    pages = read_source_pages(FIXTURE)
    catalog = SupplierCatalog(
        supplier="Example Supplier",
        effective_date=date(2026, 1, 1),
        source_file=FIXTURE.name,
        items=[
            _item("Example Alpha", 1200, size="126x63", page=1),
            # Name does not appear on any page.
            _item("Example Missing Stone", 1200, page=1),
            # Price 99.99 does not appear on page 2.
            _item("Example Beta", 9999, size="127 x 64 in", page=2),
        ],
        parse_warnings=["unparsed row: Example Zeta   $9.00"],
        skipped_count=1,
    )
    result = verify_catalog(catalog, pages, catalog_id="example-verify")
    assert result.matched_count == 1
    assert result.mismatch_count == 2
    fields_by_name = {m.color_name: m.fields for m in result.mismatches}
    assert fields_by_name["Example Missing Stone"] == ["name"]
    assert "price" in fields_by_name["Example Beta"]
    report = format_report([result])
    assert "Example Missing Stone" in report
    assert "Example Beta" in report
    assert "Example Zeta" in report
    # Report names and counts only — no dollar amounts or cent figures.
    assert "$" not in report
    assert "99.99" not in report
    assert "9999" not in report


def test_verify_missing_size_is_not_a_failure() -> None:
    pages = read_source_pages(FIXTURE)
    catalog = SupplierCatalog(
        supplier="Example Supplier",
        effective_date=date(2026, 1, 1),
        source_file=FIXTURE.name,
        items=[
            _item("Example Gamma", 2200, size=None, page=2),
        ],
        excluded_count=2,
        excluded_notes=["Excluded porcelain panels for tests"],
    )
    result = verify_catalog(catalog, pages, catalog_id="example-verify")
    assert result.mismatch_count == 0
    assert result.matched_count == 1
    assert result.excluded_count == 2
    report = format_report([result])
    assert "excluded (intentional)" in report
    assert "Example Gamma" not in report or "mismatch" not in report.split("Example Gamma")[0][-40:]
