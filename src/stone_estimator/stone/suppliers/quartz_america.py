"""Quartz America price sheet adapter (PDF dated September 18, 2026)."""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from stone_estimator.stone.catalog import PriceUnit, SupplierCatalog, SupplierCatalogItem
from stone_estimator.stone.textio import dollars_to_cents, normalize_thickness

SUPPLIER = "Quartz America"
# The sheet does not print an effective date. The PDF was created on this day.
EFFECTIVE_DATE = date(2026, 9, 18)
EFFECTIVE_DATE_NOTE = (
    "Effective date is the PDF creation date (September 18, 2026); "
    "the sheet itself does not print an effective date."
)

_TYPES = (
    "Through Body Printed",
    "CALCATTA POLISHED",
    "MULTI COLOR",
    "BLACK & WHITE",
    "AGGREGATE",
    "LEATHER GRANITE",
    "POLISH GRANITE",
    "DUAL-P/L",
)
_TYPE = "|".join(re.escape(t) for t in _TYPES)
_ROW = re.compile(
    rf"^(?P<name>.+?)\s+(?P<type>{_TYPE})\s+"
    rf"(?P<dim>\d+\s*[xX]\s*\d+\s*in)\s+"
    rf"(?P<price>\$.+)$",
    re.IGNORECASE,
)
_DIM = re.compile(r"(\d+)\s*[xX]\s*(\d+)", re.I)
_GRANITE_TYPES = {"LEATHER GRANITE", "POLISH GRANITE", "DUAL-P/L"}


def slab_area_sq_ft(dimension: str) -> Decimal | None:
    match = _DIM.search(dimension)
    if not match:
        return None
    return (Decimal(match.group(1)) * Decimal(match.group(2))) / Decimal(144)


def equivalent_cents_per_sq_ft(slab_cents: int, dimension: str) -> int | None:
    area = slab_area_sq_ft(dimension)
    if area is None or area <= 0:
        return None
    return int((Decimal(slab_cents) / area).quantize(Decimal("1"), rounding=ROUND_HALF_UP))


def parse_text(text: str, source_file: str) -> SupplierCatalog:
    items: list[SupplierCatalogItem] = []
    warnings: list[str] = []
    skipped = 0
    for raw in text.splitlines():
        stripped = raw.strip()
        if not stripped or re.match(r"^\d+$", stripped):
            continue
        if re.search(
            r"PRICE SHEET|SR NO|PICTURE|NAME OF MATERIAL|Visit Us|Contact Us",
            stripped,
            re.I,
        ):
            continue
        match = _ROW.match(stripped)
        if not match:
            if "$" in stripped:
                skipped += 1
                warnings.append(f"unparsed row: {stripped[:80]}")
            else:
                skipped += 1
            continue
        name = re.sub(r"\s+", " ", match.group("name")).strip()
        # A leading SR NO can sit on the same line as the name.
        name = re.sub(r"^\d+\s+", "", name)
        ptype = match.group("type").strip()
        dim = re.sub(r"\s+", " ", match.group("dim")).strip()
        price_raw = re.sub(r"\s+", " ", match.group("price")).strip()
        per_sft = bool(re.search(r"PER\s+SFT", price_raw, re.I))
        money = re.search(r"\$\s*[\d,]+(?:\.\d+)?", price_raw)
        price = dollars_to_cents(money.group(0).replace(" ", "")) if money else None
        category = "granite" if ptype.upper() in _GRANITE_TYPES else "quartz"
        thickness = None
        th = re.search(r"\b(\d+\s*cm)\b", name, re.I)
        if th:
            thickness = normalize_thickness(th.group(1))
        flags: list[str] = []
        equiv = None
        if per_sft:
            unit = PriceUnit.PER_SQ_FT
            unit_as_printed = price_raw
        else:
            unit = PriceUnit.PER_SLAB
            unit_as_printed = "Price per slab"
            if price is not None:
                equiv = equivalent_cents_per_sq_ft(price, dim)
                if equiv is None:
                    flags.append("slab_area_unknown")
        items.append(
            SupplierCatalogItem(
                category=category,
                color_name=name,
                thickness=thickness,
                price_cents=price,
                unit=unit,
                unit_as_printed=unit_as_printed,
                product_type=ptype,
                slab_size=dim,
                equivalent_cents_per_sq_ft=equiv,
                parse_flags=flags,
            )
        )
    return SupplierCatalog(
        supplier=SUPPLIER,
        effective_date=EFFECTIVE_DATE,
        source_file=source_file,
        list_name="Quartz America Price Sheet",
        unit_notes=(
            "The header on quartz rows (1-18) is 'Price per slab'. "
            "Granite rows (19-25) print prices as '$N PER SFT'. "
            "Per-slab prices are kept as printed and also converted to a "
            "per-sq-ft equivalent using the printed dimension (inches² / 144). "
            + EFFECTIVE_DATE_NOTE
        ),
        items=items,
        parse_warnings=warnings,
        skipped_count=skipped,
    )
