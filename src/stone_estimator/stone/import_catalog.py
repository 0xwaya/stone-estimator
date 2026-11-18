"""CLI: import a supplier price list into the private tenant data directory.

Example:
    python -m stone_estimator.stone.import_catalog \\
        --adapter mont \\
        --source /path/to/list.pdf \\
        --tenant t001 \\
        --data-dir /workspace/stone-estimator-data
"""

from __future__ import annotations

import argparse
from pathlib import Path

from stone_estimator.stone.catalog import save_supplier_catalog
from stone_estimator.stone.needs_size import write_needs_size_csv
from stone_estimator.stone.suppliers import parse_source


def _default_catalog_id(adapter: str, list_kind: str | None, catalog: object) -> str:
    from stone_estimator.stone.catalog import SupplierCatalog

    assert isinstance(catalog, SupplierCatalog)
    stamp = catalog.effective_date.strftime("%Y-%m")
    if adapter == "mont":
        return f"mont-{stamp}"
    if adapter == "daltile":
        klass = (catalog.price_class or "ctf").lower()
        return f"daltile-{klass}-{catalog.effective_date.strftime('%Y-%m')}"
    if adapter == "quartz_america":
        return f"quartz-america-{catalog.effective_date.strftime('%Y-%m-%d')}"
    if adapter == "stone_mart":
        kind = list_kind or "natural"
        return f"stone-mart-{kind}-{stamp}"
    if adapter == "blanco":
        return f"blanco-{stamp}"
    if adapter == "citiquartz":
        return f"citiquartz-{stamp}"
    return f"{adapter}-{stamp}"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--adapter",
        required=True,
        help="mont, daltile, stone_mart, quartz_america, citiquartz, or blanco",
    )
    parser.add_argument("--source", required=True, type=Path, help="PDF or text extract")
    parser.add_argument("--tenant", required=True, help="Tenant id, e.g. t001")
    parser.add_argument("--data-dir", required=True, type=Path, help="STONE_ESTIMATOR_DATA_DIR")
    parser.add_argument("--catalog-id", default=None, help="Output stem (without .yaml)")
    parser.add_argument(
        "--list-kind",
        default=None,
        help="For stone_mart: natural, natural_highlights, quartz, quartz_highlights",
    )
    parser.add_argument(
        "--inactive",
        action="store_true",
        help="Save the catalog as an inactive alternate (skipped by select_catalog)",
    )
    parser.add_argument(
        "--price-adjustment-bps",
        type=int,
        default=None,
        help="Override the catalog's budget-time adjustment (default: leave adapter value)",
    )
    args = parser.parse_args(argv)

    catalog = parse_source(args.adapter, args.source, list_kind=args.list_kind)
    if args.inactive:
        catalog = catalog.model_copy(update={"active": False})
    if args.price_adjustment_bps is not None:
        catalog = catalog.model_copy(update={"price_adjustment_bps": args.price_adjustment_bps})
    catalog_id = args.catalog_id or _default_catalog_id(args.adapter, args.list_kind, catalog)
    path = save_supplier_catalog(args.data_dir, args.tenant, catalog_id, catalog)
    needs = write_needs_size_csv(args.data_dir, args.tenant)
    extra = ""
    if catalog.excluded_count:
        extra = f", {catalog.excluded_count} excluded"
    print(
        f"wrote {path} ({len(catalog.items)} items, "
        f"{catalog.skipped_count} skipped{extra}, {len(catalog.parse_warnings)} warnings)"
    )
    print(f"wrote {needs}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
