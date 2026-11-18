"""Verify catalog rows against the text on each source-list page.

Re-extracts each source PDF (or text extract), then checks that every
catalog item's printed name, price, and size appear on its page.
Reports mismatches and unparsed rows per list. Default output is names
and counts only; printed costs are not written.

Example:
    python -m stone_estimator.stone.verify_catalogs \\
        --data-dir /workspace/stone-estimator-data \\
        --tenant t001 \\
        --sources-dir /workspace/stone-estimator-data/sources
"""

from __future__ import annotations

import argparse
import re
from collections.abc import Iterable
from pathlib import Path

from pydantic import BaseModel, Field

from stone_estimator.stone.catalog import (
    SupplierCatalog,
    SupplierCatalogItem,
    finalize_catalog,
)
from stone_estimator.stone.textio import read_source_pages


class FieldMismatch(BaseModel):
    color_name: str
    page_number: int | None = None
    fields: list[str] = Field(default_factory=list)


class ListVerification(BaseModel):
    supplier: str
    source_file: str
    catalog_id: str | None = None
    item_count: int = 0
    matched_count: int = 0
    mismatch_count: int = 0
    unparsed_count: int = 0
    skipped_count: int = 0
    excluded_count: int = 0
    excluded_notes: list[str] = Field(default_factory=list)
    match_rate: float = 0.0
    mismatches: list[FieldMismatch] = Field(default_factory=list)
    unparsed_names: list[str] = Field(default_factory=list)
    missing_source: bool = False


def price_tokens(cents: int) -> list[str]:
    """Printed forms of an integer-cent price, without inventing a unit."""
    sign = "-" if cents < 0 else ""
    cents = abs(cents)
    dollars, frac = divmod(cents, 100)
    whole = f"{sign}{dollars}"
    grouped = f"{sign}{dollars:,}"
    tokens = [f"${whole}.{frac:02d}", f"{whole}.{frac:02d}"]
    if dollars >= 1000:
        tokens.extend([f"${grouped}.{frac:02d}", f"{grouped}.{frac:02d}"])
    if frac == 0:
        tokens.extend([f"${whole}", whole])
        if dollars >= 1000:
            tokens.extend([f"${grouped}", grouped])
    # Unique, longest first so $12.00 is tried before $12.
    seen: set[str] = set()
    out: list[str] = []
    for token in tokens:
        if token not in seen:
            seen.add(token)
            out.append(token)
    return out


def _flex_pattern(text: str) -> re.Pattern[str]:
    """Case-insensitive pattern that allows flexible whitespace."""
    escaped = re.escape(re.sub(r"\s+", " ", text).strip())
    return re.compile(escaped.replace(r"\ ", r"\s+"), re.IGNORECASE)


def _contains(page: str, needle: str) -> bool:
    if not needle or not needle.strip():
        return False
    compact_page = re.sub(r"\s+", " ", page)
    compact_needle = re.sub(r"\s+", " ", needle).strip()
    if compact_needle.lower() in compact_page.lower():
        return True
    return _flex_pattern(needle).search(page) is not None


def _size_needles(slab_size: str) -> list[str]:
    compact = re.sub(r"\s+", "", slab_size)
    # Keep the printed form plus a compact form (126x63 vs 126 X 63).
    needles = [slab_size.strip()]
    if compact != slab_size.strip():
        needles.append(compact)
    # 126*64*3CM and 126x64
    dim = re.search(
        r"(\d+(?:\.\d+)?)\s*(?:[xX*×]|by)\s*(\d+(?:\.\d+)?)",
        slab_size,
    )
    if dim:
        a, b = dim.group(1), dim.group(2)
        needles.extend([f"{a}x{b}", f"{a} x {b}", f"{a}*{b}", f"{a} X {b}"])
    # Unique, longest first.
    seen: set[str] = set()
    out: list[str] = []
    for n in needles:
        if n and n not in seen:
            seen.add(n)
            out.append(n)
    return out


def locate_item_page(item: SupplierCatalogItem, pages: list[tuple[int, str]]) -> int | None:
    """Pick the page whose text best matches the printed name, price, and size."""
    if not pages:
        return None
    best: tuple[int, int] | None = None  # score, page
    for number, text in pages:
        score = 0
        if _contains(text, item.color_name):
            score += 4
        elif item.color_no and _contains(text, item.color_no):
            score += 2
        if item.price_cents is not None and any(
            _contains(text, token) for token in price_tokens(item.price_cents)
        ):
            score += 2
        if item.slab_size and any(_contains(text, n) for n in _size_needles(item.slab_size)):
            score += 1
        if score and (best is None or score > best[0]):
            best = (score, number)
    if item.page_number is not None:
        # Prefer the stamped page when it also has the name.
        for number, text in pages:
            if number == item.page_number and _contains(text, item.color_name):
                return number
    return best[1] if best else None


def assign_page_numbers(catalog: SupplierCatalog, pages: list[tuple[int, str]]) -> SupplierCatalog:
    """Stamp page_number on items that do not already have one."""
    items: list[SupplierCatalogItem] = []
    for item in catalog.items:
        if item.page_number is not None:
            items.append(item)
            continue
        page = locate_item_page(item, pages)
        items.append(item.model_copy(update={"page_number": page}) if page else item)
    return catalog.model_copy(update={"items": items})


def _page_text(item: SupplierCatalogItem, pages: list[tuple[int, str]]) -> tuple[int | None, str]:
    by_number = {n: t for n, t in pages}
    if item.page_number is not None and item.page_number in by_number:
        return item.page_number, by_number[item.page_number]
    # Fall back to searching every page so a missing stamp can still match.
    found = locate_item_page(item, pages)
    if found is not None:
        return found, by_number[found]
    return item.page_number, "\n".join(t for _, t in pages)


def check_item_against_pages(
    item: SupplierCatalogItem, pages: list[tuple[int, str]]
) -> FieldMismatch | None:
    """Return the fields that could not be found in the page text."""
    page_number, text = _page_text(item, pages)
    missing: list[str] = []
    if not _contains(text, item.color_name):
        missing.append("name")
    if item.price_cents is not None:
        if not any(_contains(text, token) for token in price_tokens(item.price_cents)):
            missing.append("price")
    # A missing slab size is not a verification failure; suppliers often
    # omit sizes, especially on natural stone. Only a printed size that
    # cannot be found on the page is reported.
    if item.slab_size:
        if not any(_contains(text, n) for n in _size_needles(item.slab_size)):
            missing.append("size")
    if not missing:
        return None
    return FieldMismatch(color_name=item.color_name, page_number=page_number, fields=missing)


def _unparsed_names(warnings: Iterable[str]) -> list[str]:
    names: list[str] = []
    for warning in warnings:
        if warning.startswith("unparsed row:"):
            snippet = warning.split(":", 1)[1].strip()
            # First word-ish token as a stand-in; no prices in the report.
            token = re.split(r"\s{2,}|\s\$", snippet, maxsplit=1)[0].strip()
            token = re.sub(r"\$[\d,]+(?:\.\d+)?", "", token).strip()
            if token:
                names.append(token[:80])
    return names


def verify_catalog(
    catalog: SupplierCatalog,
    pages: list[tuple[int, str]],
    *,
    catalog_id: str | None = None,
    missing_source: bool = False,
) -> ListVerification:
    catalog = finalize_catalog(catalog)
    mismatches: list[FieldMismatch] = []
    if not missing_source:
        for item in catalog.items:
            miss = check_item_against_pages(item, pages)
            if miss is not None:
                mismatches.append(miss)
    item_count = len(catalog.items)
    matched = 0 if missing_source else item_count - len(mismatches)
    unparsed_names = _unparsed_names(catalog.parse_warnings)
    rate = (matched / item_count) if item_count and not missing_source else 0.0
    return ListVerification(
        supplier=catalog.supplier,
        source_file=catalog.source_file,
        catalog_id=catalog_id,
        item_count=item_count,
        matched_count=matched,
        mismatch_count=item_count if missing_source else len(mismatches),
        unparsed_count=len(unparsed_names),
        skipped_count=catalog.skipped_count,
        excluded_count=catalog.excluded_count,
        excluded_notes=list(catalog.excluded_notes),
        match_rate=round(rate, 4),
        mismatches=mismatches,
        unparsed_names=unparsed_names,
        missing_source=missing_source,
    )


def format_report(results: list[ListVerification]) -> str:
    """Human-readable report: names and counts only, no costs."""
    lines: list[str] = []
    for result in results:
        rate_pct = f"{result.match_rate * 100:.1f}%"
        header = (
            f"{result.supplier} ({result.source_file}): "
            f"{result.item_count} items, {result.matched_count} matched ({rate_pct}), "
            f"{result.mismatch_count} mismatch, {result.unparsed_count} unparsed"
        )
        if result.skipped_count:
            header += f", {result.skipped_count} skipped at parse"
        if result.excluded_count:
            header += f", {result.excluded_count} excluded (intentional)"
        if result.missing_source:
            header += " — source file not found"
        lines.append(header)
        for miss in result.mismatches:
            page = f"p.{miss.page_number}" if miss.page_number else "page unknown"
            lines.append(f"  mismatch: {miss.color_name} ({page}; {', '.join(miss.fields)})")
        for name in result.unparsed_names:
            lines.append(f"  unparsed: {name}")
    return "\n".join(lines)


def _resolve_source(source_file: str, sources_dir: Path | None) -> Path | None:
    direct = Path(source_file)
    if direct.is_file():
        return direct
    if sources_dir is None:
        return None
    candidate = sources_dir / Path(source_file).name
    if candidate.is_file():
        return candidate
    # Also try the stem with .txt if the PDF name was stored.
    txt = candidate.with_suffix(".txt")
    if txt.is_file():
        return txt
    return None


def verify_tenant_catalogs(
    data_dir: Path,
    tenant_id: str,
    *,
    sources_dir: Path | None = None,
    include_inactive: bool = True,
) -> list[ListVerification]:
    from stone_estimator.stone.catalog import list_supplier_catalogs, load_supplier_catalog

    results: list[ListVerification] = []
    for catalog_id in list_supplier_catalogs(data_dir, tenant_id):
        catalog = load_supplier_catalog(data_dir, tenant_id, catalog_id)
        if not include_inactive and not catalog.active:
            continue
        source = _resolve_source(catalog.source_file, sources_dir)
        if source is None:
            results.append(verify_catalog(catalog, [], catalog_id=catalog_id, missing_source=True))
            continue
        pages = read_source_pages(source)
        results.append(verify_catalog(catalog, pages, catalog_id=catalog_id))
    return results


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--data-dir", required=True, type=Path)
    parser.add_argument("--tenant", required=True)
    parser.add_argument(
        "--sources-dir",
        type=Path,
        default=None,
        help="Directory of original PDFs or text extracts",
    )
    parser.add_argument(
        "--active-only",
        action="store_true",
        help="Skip inactive catalogs",
    )
    args = parser.parse_args(argv)
    results = verify_tenant_catalogs(
        args.data_dir,
        args.tenant,
        sources_dir=args.sources_dir,
        include_inactive=not args.active_only,
    )
    print(format_report(results) if results else "no catalogs found")
    # Exit 0 even with mismatches; this is a report, not a gate.
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
