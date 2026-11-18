"""Supplier list adapters. Each adapter turns a printed list into a SupplierCatalog."""

from __future__ import annotations

from collections.abc import Callable
from pathlib import Path

from stone_estimator.stone.catalog import SupplierCatalog, finalize_catalog
from stone_estimator.stone.textio import SourceReadError, read_source_pages, read_source_text
from stone_estimator.stone.verify_catalogs import assign_page_numbers

Adapter = Callable[[str, str], SupplierCatalog]


def _load_adapters() -> dict[str, Adapter]:
    # Imported lazily so a missing adapter file doesn't break the package.
    from stone_estimator.stone.suppliers import (
        citiquartz,
        daltile,
        mont,
        quartz_america,
        stone_mart,
    )

    return {
        "mont": mont.parse_text,
        "daltile": daltile.parse_text,
        "stone_mart": stone_mart.parse_text,
        "quartz_america": quartz_america.parse_text,
        "citiquartz": citiquartz.parse_text,
    }


def parse_source(adapter: str, path: Path, *, list_kind: str | None = None) -> SupplierCatalog:
    path = Path(path)
    adapters = _load_adapters()
    if adapter not in adapters:
        raise SourceReadError(f"unknown supplier adapter: {adapter}")
    text = read_source_text(path)
    if adapter == "stone_mart":
        from stone_estimator.stone.suppliers import stone_mart

        catalog = stone_mart.parse_text(text, path.name, list_kind=list_kind)
    else:
        catalog = adapters[adapter](text, path.name)
    catalog = finalize_catalog(catalog)
    try:
        pages = read_source_pages(path)
    except SourceReadError:
        return catalog
    return assign_page_numbers(catalog, pages)
