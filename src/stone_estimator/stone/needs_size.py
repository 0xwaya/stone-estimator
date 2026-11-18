"""Flag per-slab items that have no printed size and list them for a sales rep.

Edward, Nov 18, 2026: a missing slab size is normal, especially on natural
stone, and must not drop a per-sq-ft item from the pool. Only a per-slab
price with no size is flagged ``needs_size_from_rep`` so the size can be
confirmed with the supplier's sales rep. The size is never guessed.
"""

from __future__ import annotations

import csv
from pathlib import Path

from stone_estimator.pipeline.models import QuoteRequest, ReviewFlag
from stone_estimator.pipeline.pricebook import tenant_dir
from stone_estimator.stone.catalog import (
    NEEDS_SIZE_FLAG,
    SupplierCatalog,
    SupplierCatalogItem,
    finalize_item,
    item_needs_size_from_rep,
    list_supplier_catalogs,
    load_supplier_catalog,
    normalize_color_name,
)

NEEDS_SIZE_MESSAGE = "needs_review: slab size unknown, confirm with sales rep"
NEEDS_SIZE_CSV = "needs-size.csv"
CSV_COLUMNS = (
    "supplier",
    "list",
    "list_date",
    "page",
    "printed_name",
    "color_code",
    "thickness",
)


def needs_size_review_flag() -> ReviewFlag:
    return ReviewFlag(
        code=NEEDS_SIZE_FLAG,
        severity="medium",
        message=NEEDS_SIZE_MESSAGE,
    )


def needs_size_csv_path(data_dir: Path, tenant_id: str) -> Path:
    return tenant_dir(data_dir, tenant_id) / NEEDS_SIZE_CSV


def iter_needs_size_items(
    catalogs: list[SupplierCatalog], *, active_only: bool = True
) -> list[tuple[SupplierCatalog, SupplierCatalogItem]]:
    rows: list[tuple[SupplierCatalog, SupplierCatalogItem]] = []
    for catalog in catalogs:
        if active_only and not catalog.active:
            continue
        for item in catalog.items:
            finalized = finalize_item(item)
            if item_needs_size_from_rep(finalized):
                rows.append((catalog, finalized))
    return rows


def write_needs_size_csv(
    data_dir: Path,
    tenant_id: str,
    catalogs: list[SupplierCatalog] | None = None,
    *,
    active_only: bool = True,
) -> Path:
    """Regenerate the sales-rep list of per-slab items that have no size.

    The file contains names and list references only, never prices.
    """
    if catalogs is None:
        catalogs = [
            load_supplier_catalog(data_dir, tenant_id, catalog_id)
            for catalog_id in list_supplier_catalogs(data_dir, tenant_id)
        ]
    path = needs_size_csv_path(data_dir, tenant_id)
    path.parent.mkdir(parents=True, exist_ok=True)
    records = []
    for catalog, item in iter_needs_size_items(catalogs, active_only=active_only):
        records.append(
            {
                "supplier": catalog.supplier,
                "list": catalog.list_name or catalog.source_file,
                "list_date": catalog.effective_date.isoformat(),
                "page": item.page_number if item.page_number is not None else "",
                "printed_name": item.color_name,
                "color_code": item.color_no or "",
                "thickness": item.thickness or "",
            }
        )
    records.sort(key=lambda r: (r["supplier"], r["list"], r["printed_name"], r["thickness"]))
    with path.open("w", encoding="utf-8", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=CSV_COLUMNS)
        writer.writeheader()
        writer.writerows(records)
    return path


def _citation_keys(request: QuoteRequest, option_names: list[str]) -> set[str]:
    keys = {normalize_color_name(request.material_name)}
    if request.specified_material:
        keys.add(normalize_color_name(request.specified_material))
    for name in option_names:
        if name:
            keys.add(normalize_color_name(name))
    return keys


def cited_stone_needs_size(
    request: QuoteRequest,
    catalogs: list[SupplierCatalog],
    *,
    option_names: list[str] | None = None,
) -> bool:
    """True when a chosen or cited stone is a per-slab item with no size."""
    keys = _citation_keys(request, option_names or [])
    for _catalog, item in iter_needs_size_items(catalogs, active_only=True):
        item_key = item.match_key or normalize_color_name(item.color_name)
        if item_key in keys:
            return True
        if item.color_no and item.color_no.strip().casefold() in {
            request.material_name.strip().casefold(),
            (request.specified_material or "").strip().casefold(),
        }:
            return True
    return False
