"""Stone Mart adapters: natural and quartz full lists plus highlight sheets."""

from __future__ import annotations

import re
from datetime import date

from stone_estimator.stone.catalog import PriceUnit, SupplierCatalog, SupplierCatalogItem
from stone_estimator.stone.textio import dollars_to_cents, normalize_thickness

SUPPLIER = "Stone Mart"
EFFECTIVE_DATE = date(2025, 9, 23)
UPDATED_DATE = date(2025, 10, 16)

# Terms shared across Stone Mart sheets. Stored as notes, not used for pricing.
SUPPLIER_NOTES = [
    "Prices are subject to change without notice.",
    "A $50 delivery charge will apply for one-slab deliveries.",
    "Holds on material last at most 30 days.",
    "All damage to slabs must be reported at time of delivery.",
    "No claims will be considered after 3 days of delivery.",
]

_FOOTER = re.compile(
    r"Westbrooke Dr|Outerbelt St|Muhlhauser Rd|Zionsville Rd|"
    r"info@stonemart|stonemartmarblegranite\.com|614-527-0257|"
    r"614-604-9620|513-942-7625|317-991-4253",
    re.I,
)
_HEADER = re.compile(
    r"Price List|PRICE LIST|Highlights|9\.23\.2025|Name\b|"
    r"Slab Price / sqft|Bundle Price / sqft|Price/\s*SQFT|Brand\b|"
    r"Terms of Business|USE CONSTITUTES ACCEPTANCE|PRICE GROUP KEY|"
    r"^GRP\s+\d+|STONE MART|Verifythequality|Need to Return|Refinishing|"
    r"Missing corners|If a warranty|We will accept",
    re.I,
)
_GROUP_ROW = re.compile(r"^\$\s*\d+")
_NATURAL_ROW = re.compile(
    r"^(?P<name>.+?)\s+(?P<slab>\$?[\d,.]+|N/?A)\s+(?P<bundle>\$?[\d,.]+|N/?A)\s*$",
    re.I,
)
_QUARTZ_ROW = re.compile(
    r"^(?P<name>.+?)\s+(?P<brand>[A-Za-z][A-Za-z]+)\s+(?P<price>\$[\d,.]+)\s*$"
)
_SIZE = re.compile(r"\(?\s*(\d+\s*[xX]\s*\d+)(?:\s*/\s*\d+\s*[xX]\s*\d+)?\s*\)?")
_THICKNESS = re.compile(r"\b(\d+\s*cm)\b", re.I)

_CATEGORY_PATTERNS: list[tuple[re.Pattern[str], str]] = [
    (re.compile(r"\bquartzite\b", re.I), "quartzite"),
    (re.compile(r"\bmarble\b", re.I), "marble"),
    (re.compile(r"\bdolomite\b", re.I), "dolomite"),
    (re.compile(r"\bsoap\s*stone\b|\bsoapstone\b", re.I), "soapstone"),
    (re.compile(r"\bgranite\b", re.I), "granite"),
    (re.compile(r"\bonxy\b|\bonyx\b", re.I), "onyx"),
    (re.compile(r"\bquartz\b", re.I), "quartz"),
]
_FINISH = re.compile(
    r"\b(leather(?:ed)?|honed|polished|flamed|suede|dual(?:\s*\([^)]+\))?)\b",
    re.I,
)


def detect_list_kind(text: str, source_file: str = "", hint: str | None = None) -> str:
    if hint:
        return hint
    name = source_file.lower()
    if "quartz" in name and "highlight" in name:
        return "quartz_highlights"
    if "quartz" in name:
        return "quartz"
    if "highlight" in name:
        return "natural_highlights"
    body = text.lower()
    if "price/ sqft" in body.replace(" ", "") or "price/sqft" in body.replace(" ", ""):
        if "quartz price list" in body or re.search(r"\bBrand\b", text):
            return "quartz_highlights" if "highlight" in body else "quartz"
    if "highlight" in body and "slab price" in body:
        return "natural_highlights"
    return "natural"


def _category_from_name(name: str, default: str) -> tuple[str, list[str]]:
    found = []
    for pattern, slug in _CATEGORY_PATTERNS:
        if pattern.search(name):
            found.append(slug)
    # Jewel is a Stone Mart line, not a material category.
    unique = []
    for slug in found:
        if slug not in unique:
            unique.append(slug)
    if not unique:
        return default, []
    if len(unique) == 1:
        return unique[0], []
    # Conflicting tokens (e.g. "Soap Stone GRANITE"): do not guess.
    return "unknown", ["conflicting_category_tokens:" + ",".join(unique)]


def _finish_from_name(name: str) -> str | None:
    match = _FINISH.search(name)
    return match.group(1).strip() if match else None


def _size_from_name(name: str) -> str | None:
    match = _SIZE.search(name)
    return re.sub(r"\s+", "", match.group(1), flags=re.I) if match else None


def _thickness_from_name(name: str, *, infer_3cm: bool) -> tuple[str | None, bool]:
    match = _THICKNESS.search(name)
    if match:
        return normalize_thickness(match.group(1)), False
    if infer_3cm:
        return "3cm", True
    return None, False


def _is_skippable(line: str) -> bool:
    stripped = line.strip()
    if not stripped:
        return True
    if _FOOTER.search(stripped) or _HEADER.search(stripped) or _GROUP_ROW.match(stripped):
        return True
    if re.match(r"^\d+\.", stripped):
        return True
    if stripped.startswith(("●", "-", "ANY PRICE", "USE CONSTITUTES", "A $", "$")):
        return True
    return False


def _parse_natural(
    text: str, *, highlight: bool
) -> tuple[list[SupplierCatalogItem], int, list[str]]:
    items: list[SupplierCatalogItem] = []
    skipped = 0
    warnings: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if _is_skippable(line):
            continue
        match = _NATURAL_ROW.match(line)
        if not match:
            if re.search(r"\$", line):
                skipped += 1
                warnings.append(f"unparsed natural row: {line[:80]}")
            else:
                skipped += 1
            continue
        name = match.group("name").strip()
        slab = dollars_to_cents(match.group("slab"))
        bundle = dollars_to_cents(match.group("bundle"))
        category, flags = _category_from_name(name, "unknown")
        thickness, inferred = _thickness_from_name(name, infer_3cm=False)
        if "jewel" in name.lower():
            flags = list(flags) + (["jewel_line"] if "jewel_line" not in flags else [])
        if slab is None:
            flags.append("slab_price_unavailable")
        items.append(
            SupplierCatalogItem(
                category=category,
                color_name=name,
                thickness=thickness,
                price_cents=slab,
                unit=PriceUnit.PER_SQ_FT,
                unit_as_printed="Slab Price / sqft",
                bundle_price_cents=bundle,
                finish=_finish_from_name(name),
                highlight=highlight,
                thickness_inferred=inferred,
                series="Jewel" if re.search(r"\bjewel\b", name, re.I) else None,
                parse_flags=flags,
            )
        )
    return items, skipped, warnings


def _parse_quartz(
    text: str, *, highlight: bool, infer_3cm: bool
) -> tuple[list[SupplierCatalogItem], int, list[str]]:
    items: list[SupplierCatalogItem] = []
    skipped = 0
    warnings: list[str] = []
    for raw in text.splitlines():
        line = raw.strip()
        if _is_skippable(line):
            continue
        match = _QUARTZ_ROW.match(line)
        if not match:
            if re.search(r"\$", line):
                skipped += 1
                warnings.append(f"unparsed quartz row: {line[:80]}")
            else:
                skipped += 1
            continue
        name = match.group("name").strip()
        brand = match.group("brand").strip()
        # The brand group can swallow the last word of a long name if the
        # pattern is too greedy the other way; the row format is name, brand,
        # price, and brands are single tokens (Optra, Quantra, Compac, ...).
        price = dollars_to_cents(match.group("price"))
        thickness, inferred = _thickness_from_name(name, infer_3cm=infer_3cm)
        flags: list[str] = []
        if inferred:
            flags.append("thickness_inferred")
        if re.search(r"\bjewel\b", name, re.I):
            flags.append("jewel_line")
        if re.search(r"\bprinted\b", name, re.I):
            flags.append("printed")
        collection = None
        col = re.search(r"\*\*\s*(.+)$", name)
        if col:
            collection = col.group(1).strip()
        items.append(
            SupplierCatalogItem(
                category="quartz",
                color_name=name,
                thickness=thickness,
                price_cents=price,
                unit=PriceUnit.PER_SQ_FT,
                unit_as_printed="Price/ SQFT",
                brand=brand,
                slab_size=_size_from_name(name),
                finish=_finish_from_name(name),
                highlight=highlight,
                thickness_inferred=inferred,
                series=collection or ("Jewel" if "jewel_line" in flags else None),
                parse_flags=flags,
            )
        )
    return items, skipped, warnings


def parse_text(text: str, source_file: str, list_kind: str | None = None) -> SupplierCatalog:
    kind = detect_list_kind(text, source_file, list_kind)
    if kind in {"natural", "natural_highlights"}:
        items, skipped, warnings = _parse_natural(text, highlight=kind == "natural_highlights")
        unit_notes = (
            "Columns are printed as 'Slab Price / sqft' and 'Bundle Price / sqft'. "
            "Slab price is the default cost; bundle price is kept when present. "
            "Material type, thickness and finish are taken from the name when "
            "present; otherwise category is 'unknown' and thickness is left empty."
        )
        list_name = (
            "Natural Stone Price List Highlights"
            if kind == "natural_highlights"
            else "Natural Stone Price List"
        )
    else:
        # Full quartz list has 2cm rows beside unlabeled ones; unlabeled are
        # recorded as 3cm with thickness_inferred. Highlights use the same rule
        # so they can be compared as a subset.
        items, skipped, warnings = _parse_quartz(
            text, highlight=kind == "quartz_highlights", infer_3cm=True
        )
        unit_notes = (
            "The Price/ SQFT column is printed on the quartz list. "
            "Thickness is taken from '2cm'/'2CM' in the name when present; "
            "unlabeled rows are recorded as 3cm with an inferred marker, "
            "because 2cm rows appear alongside unlabeled ones."
        )
        list_name = (
            "Quartz Price List Highlights" if kind == "quartz_highlights" else "Quartz Price List"
        )
    return SupplierCatalog(
        supplier=SUPPLIER,
        effective_date=EFFECTIVE_DATE,
        updated_date=UPDATED_DATE,
        source_file=source_file,
        list_name=list_name,
        unit_notes=unit_notes,
        supplier_notes=list(SUPPLIER_NOTES),
        items=items,
        parse_warnings=warnings,
        skipped_count=skipped,
    )


def overlap_report(full: SupplierCatalog, highlights: SupplierCatalog) -> dict[str, int]:
    """Compare highlight rows to a full list of the same material family."""

    def key(item: SupplierCatalogItem) -> str:
        return re.sub(r"\s+", " ", item.color_name).strip().lower()

    full_by = {key(i): i for i in full.items if i.price_cents is not None}
    overlap = 0
    differ = 0
    only_highlight = 0
    for item in highlights.items:
        prior = full_by.get(key(item))
        if prior is None:
            only_highlight += 1
            continue
        overlap += 1
        if prior.price_cents != item.price_cents:
            differ += 1
    return {
        "highlight_items": len(highlights.items),
        "full_items": len(full.items),
        "overlap": overlap,
        "overlap_price_differs": differ,
        "highlight_only": only_highlight,
    }
