"""Mont Surfaces complete price list adapter (November 2025 book)."""

from __future__ import annotations

import re
from datetime import date

from stone_estimator.stone.catalog import PriceUnit, SupplierCatalog, SupplierCatalogItem
from stone_estimator.stone.textio import dollars_to_cents, normalize_thickness

SUPPLIER = "Mont Surfaces"
EFFECTIVE_DATE = date(2025, 11, 1)  # Cover says "November 2025"; first of the month.

_MATERIAL_ALIASES = {
    "GRANITE": "granite",
    "QUARTZITE": "quartzite",
    "NATURAL QUARTZ": "natural_quartz",
    "DOLOMITE": "dolomite",
    "SCHIST": "schist",
    "SOAPSTONE": "soapstone",
    "MARBLE": "marble",
    "TRAVERTINE": "travertine",
    "ONYX": "onyx",
    "ENGINEERED QUARTZ": "quartz",
    "ENGINEERED SURFACE": "engineered_surface",
    "PRECIOUS STONE": "precious_stone",
    "PORCELAIN PANELS": "porcelain",
    "PORCELAIN SLABS": "porcelain",
    "2CM PORCELAIN SLABS": "porcelain",
    "10MM PORCELAIN SLABS": "porcelain",
    "12MM PORCELAIN SLABS": "porcelain",
}

_MISSING = re.compile(r"^(?:-|\*{3}|)$")
_MONEY = re.compile(r"\$[\d,]+(?:\.\d+)?")
_SIZE = re.compile(r"\d+\s*[Xx]\s*\d+")
_NAME_THICKNESS = re.compile(r"^(?P<th>\d+(?:CM|MM|cm|mm|M))\s+(?P<name>.+)$", re.IGNORECASE)
_SERIES = re.compile(r"^\s*\((.+)\)\s*$")
_PAGE = re.compile(r"^\s*Page\s+\d+\s*$", re.IGNORECASE)
_LETTER_ROW = re.compile(r"^\s+(?P<grp>[A-Z])\s+(?P<rest>.+)$")
_NUM_ROW = re.compile(r"^\s+(?P<grp>\d+)\s+(?P<rest>.+)$")
_PANEL_ROW = re.compile(
    r"^(?P<name>\d+(?:MM|CM)\s+.+?)\s+"
    r"(?P<pattern>RANDOM|BLOCK A & BLOCK B)\s+"
    r"(?P<p1>\$[\d,.]+|[A-Z0-9][A-Z0-9 *]+)\s+"
    r"(?P<p2>\$[\d,.]+)\s+"
    r"(?P<grp>\d+)\s*$"
)


def _is_missing(token: str) -> bool:
    return _MISSING.match(token.strip()) is not None


def _tokens_from_tail(rest: str) -> list[str]:
    return rest.split()


def _split_name_and_fields(rest: str, n_fields: int) -> tuple[str, list[str]]:
    """Split a row body into a name and the last n_fields whitespace tokens."""
    parts = rest.split()
    if len(parts) <= n_fields:
        return rest.strip(), parts
    return " ".join(parts[:-n_fields]), parts[-n_fields:]


def _thickness_and_name(raw: str) -> tuple[str | None, str]:
    match = _NAME_THICKNESS.match(raw.strip())
    if not match:
        return None, raw.strip()
    return normalize_thickness(match.group("th")), match.group("name").strip()


def _looks_header(line: str) -> bool:
    stripped = line.strip()
    if not stripped or _PAGE.match(stripped):
        return True
    upper = stripped.upper()
    if upper in {"MONTSURFACES.COM", "COMPLETE PRICE LIST", "NOVEMBER 2025"}:
        return True
    if "MATERIAL:" in upper or stripped.startswith("Category"):
        return True
    if stripped in {"Last", "Column", "Last Column", "Super Jumbo", "Size", "Notes:"}:
        return True
    if stripped.startswith("TOWER COLORS ARE SOLD"):
        return True
    return False


def _detect_material(line: str) -> str | None:
    cleaned = re.sub(r"\s+", " ", line).strip().upper()
    cleaned = cleaned.replace(" COLUMN", "").replace("LAST", "").strip()
    # Drop trailing words like "COLUMN" already handled.
    for label, slug in _MATERIAL_ALIASES.items():
        if cleaned == label or cleaned.endswith(label) and "CM" not in cleaned:
            if cleaned == label or cleaned == label + " COLUMN":
                return slug
            if cleaned in {label, f"{label} COLUMN"}:
                return slug
    # Headers place the material name on its own line, possibly padded.
    for label, slug in _MATERIAL_ALIASES.items():
        if re.fullmatch(rf"{label}(?:\s+COLUMN)?", cleaned):
            return slug
    return None


def _natural_item(
    grp: str,
    raw_name: str,
    price_2: str,
    price_3: str,
    last: str,
    category: str,
    flags: list[str],
) -> list[SupplierCatalogItem]:
    name_th, color = _thickness_and_name(raw_name)
    cents_2 = None if _is_missing(price_2) else dollars_to_cents(price_2)
    cents_3 = None if _is_missing(price_3) else dollars_to_cents(price_3)
    last_cents = None if _is_missing(last) else dollars_to_cents(last)
    items: list[SupplierCatalogItem] = []

    def make(thickness: str, price: int, extra: list[str]) -> SupplierCatalogItem:
        return SupplierCatalogItem(
            category=category,
            color_name=color or raw_name.strip(),
            thickness=thickness,
            price_cents=price,
            unit=PriceUnit.UNSPECIFIED,
            unit_as_printed=None,
            supplier_group=grp,
            last_column_cents=last_cents,
            parse_flags=list(flags) + extra,
        )

    if cents_2 is not None:
        extra = []
        if name_th and name_th not in {"2cm", "18mm", "20mm"}:
            extra.append("thickness_column_mismatch")
        # Onyx 18mm/20mm prices sit in the 2cm column; keep the name thickness.
        thickness = name_th if name_th and name_th not in {"3cm"} else "2cm"
        if name_th and name_th not in {"2cm", "3cm"} and cents_3 is None:
            thickness = name_th
        items.append(make(thickness, cents_2, extra))
    if cents_3 is not None:
        extra = []
        if name_th and name_th != "3cm":
            extra.append("thickness_column_mismatch")
        items.append(make("3cm", cents_3, extra))
    if not items:
        return []
    return items


def parse_text(text: str, source_file: str) -> SupplierCatalog:
    items: list[SupplierCatalogItem] = []
    warnings: list[str] = []
    skipped = 0
    category = "unknown"
    series: str | None = None
    section = "natural"  # natural, engineered, panels, slabs, precious

    lines = text.splitlines()
    i = 0
    while i < len(lines):
        raw = lines[i]
        line = raw.rstrip()
        stripped = line.strip()
        i += 1
        if not stripped:
            continue
        upper = stripped.upper()
        # Section titles sometimes sit on a line that is not a generic header.
        if "PORCELAIN PANELS" in upper:
            category = "porcelain"
            section = "panels"
            continue
        if re.search(r"PORCELAIN SLABS", stripped, re.I):
            category = "porcelain"
            section = "slabs"
            continue
        if "ENGINEERED QUARTZ" in upper and "$" not in stripped:
            category = "quartz"
            section = "engineered"
            continue
        if "ENGINEERED SURFACE" in upper and "$" not in stripped:
            category = "engineered_surface"
            section = "engineered"
            continue
        if "PRECIOUS STONE" in upper and "$" not in stripped:
            category = "precious_stone"
            section = "precious"
            continue

        if _looks_header(stripped) or stripped.startswith("MontSurfaces"):
            continue

        series_match = _SERIES.match(stripped)
        if series_match and "CM" not in stripped.upper() and "$" not in stripped:
            series = series_match.group(1).strip()
            continue

        detected = _detect_material(stripped)
        if detected and "$" not in stripped:
            category = detected
            if detected == "quartz":
                section = "engineered"
            elif detected == "porcelain":
                section = "slabs" if "SLAB" in stripped.upper() else section
            elif detected == "precious_stone":
                section = "precious"
            elif detected == "engineered_surface":
                section = "engineered"
            else:
                section = "natural"
            continue

        # Notes under porcelain panels (crate facts, etc.) — skip numbered notes.
        if re.match(r"^\d+\.\s", stripped) or stripped.startswith("*"):
            skipped += 1
            continue

        if section == "panels":
            match = _PANEL_ROW.match(stripped)
            if not match:
                # Might be a wrapped header leftover.
                skipped += 1
                warnings.append(f"unparsed porcelain panel row: {stripped[:80]}")
                continue
            name_th, color = _thickness_and_name(match.group("name"))
            panel_price = dollars_to_cents(match.group("p1"))
            crate_price = dollars_to_cents(match.group("p2"))
            flags = []
            if panel_price is None:
                flags.append("panel_price_unreadable")
                # Keep the crate price as a secondary figure only.
            items.append(
                SupplierCatalogItem(
                    category="porcelain",
                    color_name=color,
                    thickness=name_th,
                    price_cents=panel_price,
                    unit=PriceUnit.PER_SQ_FT,
                    unit_as_printed="Panel Price per Sq.ft.",
                    supplier_group=match.group("grp"),
                    pattern_available=match.group("pattern"),
                    crate_price_cents=crate_price,
                    product_type="Porcelain Panels",
                    parse_flags=flags,
                    notes=["second price column header wraps as Price Per Sq. Ft. by the Crate"],
                )
            )
            continue

        letter = _LETTER_ROW.match(line)
        numbered = _NUM_ROW.match(line) if not letter else None
        if not letter and not numbered:
            skipped += 1
            continue
        grp = (letter or numbered).group("grp")
        rest = (letter or numbered).group("rest").strip()

        if section in {"engineered", "slabs"}:
            money = re.search(r"\$[\d,.]+", rest)
            if not money:
                skipped += 1
                warnings.append(f"unparsed engineered/slab row: {stripped[:80]}")
                continue
            name = rest[: money.start()].strip()
            tail = rest[money.end() :].strip()
            sizes = [re.sub(r"\s+", "", s) for s in re.findall(r"\d+\s*[Xx]\s*\d+", tail)]
            price = dollars_to_cents(money.group(0))
            name_th, color = _thickness_and_name(name)
            items.append(
                SupplierCatalogItem(
                    category=category if section != "slabs" else "porcelain",
                    color_name=color or name,
                    thickness=name_th or ("3cm" if section == "engineered" else None),
                    price_cents=price,
                    unit=PriceUnit.UNSPECIFIED,
                    supplier_group=grp,
                    slab_size=sizes[0] if sizes else None,
                    super_jumbo_size=sizes[1] if len(sizes) > 1 else None,
                    series=series,
                    product_type=(
                        "Engineered Quartz" if section == "engineered" else "Porcelain Slabs"
                    ),
                    thickness_inferred=bool(section == "engineered" and not name_th),
                )
            )
            continue

        # Natural stone / precious: 2cm, 3cm, Last Column.
        name, fields = _split_name_and_fields(rest, 3)
        if len(fields) < 3:
            skipped += 1
            warnings.append(f"unparsed natural row: {stripped[:80]}")
            continue
        items.extend(_natural_item(grp, name, fields[0], fields[1], fields[2], category, []))

    unit_notes = (
        "Porcelain panels print 'Panel Price per Sq.ft.' and a second column "
        "whose header wraps as 'Price Per Sq. Ft. by the Crate'. "
        "Natural stone, engineered quartz, porcelain slabs, and precious stone "
        "pages do not print a price unit. The 'Category' letter (or number on "
        "some porcelain rows) is Mont's own price group. 'Last Column' is "
        "recorded as printed; the list does not define it."
    )
    return SupplierCatalog(
        supplier=SUPPLIER,
        effective_date=EFFECTIVE_DATE,
        source_file=source_file,
        list_name="Complete Price List, November 2025",
        unit_notes=unit_notes,
        items=items,
        parse_warnings=warnings,
        skipped_count=skipped,
    )
