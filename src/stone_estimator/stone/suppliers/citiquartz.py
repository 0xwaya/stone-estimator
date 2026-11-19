"""CitiQuartz November 2025 price list adapter.

The sheet is one page, two columns. Each row is ITEM, NAME, SQ.FT, PRICE.
SQ.FT is dollars per square foot; PRICE is dollars per slab. Leading ``*``
and ``(new)`` are tags, not part of the item code or a distinct color.
A printed header that names another shop is stored only as CitiQuartz.
"""

from __future__ import annotations

import re
from datetime import date
from decimal import ROUND_HALF_UP, Decimal

from stone_estimator.stone.catalog import (
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    scrub_catalog,
)
from stone_estimator.stone.textio import dollars_to_cents, normalize_thickness

SUPPLIER = "CitiQuartz"
BRAND = "CitiQuartz"
EFFECTIVE_DATE = date(2025, 11, 1)
PRICE_CAVEAT = "possibly_understated"
CAVEAT_NOTE = (
    "possibly_understated: Edward noted these November 2025 prices may be "
    "slightly higher now. No automatic adjustment was applied."
)
# Flag a printed slab price that is more than $2 off SQ.FT times the heading area.
_AREA_TOLERANCE_CENTS = 200

_SIZE = re.compile(
    r"SIZE\s*[：:]\s*(?P<w>\d+)\s*\*\s*(?P<h>\d+)\s*\*\s*(?P<th>\d+\s*CM)"
    r"\s*[（(](?P<area>[\d.]+)\s*SF[）)]",
    re.IGNORECASE,
)
_ITEM = re.compile(
    r"(?:^|(?<=\s))(?P<star>\*)?(?P<code>(?:CT|PT)\s*\d+[A-Za-z]?)\s+"
    r"(?P<name>.+?)\s+"
    r"(?P<sqft>\d+(?:\.\d+)?)\s+"
    r"(?P<price>[\d,]+)",
    re.IGNORECASE,
)
_HEADER = re.compile(r"ITEM\s+NAME\s+SQ\.FT\s+PRICE", re.IGNORECASE)
_JUMBO = re.compile(r"SUPER\s+JUMBO\s+SIZE|\bJUMBO\s+SIZE\b", re.IGNORECASE)


def _normalize_code(code: str) -> str:
    return re.sub(r"\s+", "", code).upper()


_ITEM_START = re.compile(r"(?:^|(?<=\s))\*?(?:CT|PT)\s*\d+[A-Za-z]?\b", re.IGNORECASE)


def _column_split(lines: list[str]) -> int:
    """Split two-column rows at the start of the right-hand item, not the header.

    On the November 2025 sheet the second header ITEM sits two characters to
    the right of where the data items actually begin.
    """
    starts: list[int] = []
    for line in lines:
        found = [m.start() for m in _ITEM_START.finditer(line)]
        if len(found) >= 2:
            starts.append(found[1])
    if starts:
        starts.sort()
        return starts[len(starts) // 2]
    for line in lines:
        if not _HEADER.search(line):
            continue
        first = line.find("ITEM")
        second = line.find("ITEM", first + 1)
        if second > 0:
            return max(0, second - 2)
    return 54


def _jumbo_label(width: int, height: int, pending: str | None) -> str | None:
    if pending:
        return pending
    if (width, height) == (127, 64):
        return "Jumbo"
    if (width, height) in {(139, 80), (138, 80)}:
        return "Super Jumbo"
    return None


def _pending_from_text(text: str) -> str | None:
    upper = text.upper()
    if "SUPER" in upper and "JUMBO" in upper:
        return "Super Jumbo"
    if "JUMBO" in upper:
        return "Jumbo"
    return None


def _check_area(sqft_cents: int | None, slab_cents: int | None, area: Decimal | None) -> list[str]:
    if sqft_cents is None or slab_cents is None or area is None or area <= 0:
        return ["slab_area_unknown"] if slab_cents is not None else []
    # sqft_cents is cents per square foot; area is square feet; product is cents.
    expected = int((Decimal(sqft_cents) * area).quantize(Decimal("1"), rounding=ROUND_HALF_UP))
    if abs(expected - slab_cents) > _AREA_TOLERANCE_CENTS:
        return ["slab_times_area_mismatch"]
    return []


def _apply_headings(fragment: str, state: dict, warnings: list[str]) -> int:
    """Update size/thickness state from a column fragment. Returns skipped."""
    skipped = 0
    text = fragment.strip()
    if not text:
        return 0
    size_match = _SIZE.search(text)
    if size_match:
        width = int(size_match.group("w"))
        height = int(size_match.group("h"))
        state["thickness"] = normalize_thickness(size_match.group("th"))
        thick = size_match.group("th").upper().replace(" ", "")
        state["slab_size"] = f"{width}*{height}*{thick}"
        state["area"] = Decimal(size_match.group("area"))
        state["label"] = _jumbo_label(width, height, state.get("pending"))
        state["pending"] = None
        return 0
    if _JUMBO.search(text) or _HEADER.search(text):
        pending = _pending_from_text(text)
        if pending:
            state["pending"] = pending
        return 0
    if re.search(r"^SIZE\b", text, re.I):
        skipped += 1
        warnings.append(f"unparsed size heading: {text[:80]}")
    return skipped


def _append_item(
    match: re.Match[str],
    state: dict,
    items: list[SupplierCatalogItem],
) -> None:
    raw_name = re.sub(r"\s+", " ", match.group("name")).strip()
    flags: list[str] = []
    if match.group("star"):
        flags.append("star_tag")
    if re.search(r"\(new\)", raw_name, re.I):
        flags.append("new")
        raw_name = re.sub(r"\s*\(new\)", "", raw_name, flags=re.I).strip()
    finish = None
    finish_match = re.search(r"\((honed|leathered)\)", raw_name, re.I)
    if finish_match:
        finish = finish_match.group(1).lower()
    sqft_cents = dollars_to_cents(match.group("sqft"))
    slab_cents = dollars_to_cents(match.group("price"))
    flags.extend(_check_area(sqft_cents, slab_cents, state.get("area")))
    items.append(
        SupplierCatalogItem(
            category="quartz",
            color_name=raw_name,
            thickness=state.get("thickness"),
            price_cents=sqft_cents,
            unit=PriceUnit.PER_SQ_FT,
            unit_as_printed="SQ.FT",
            slab_price_cents=slab_cents,
            color_no=_normalize_code(match.group("code")),
            slab_size=state.get("slab_size"),
            product_type=state.get("label"),
            brand=BRAND,
            finish=finish,
            parse_flags=flags,
        )
    )


def parse_text(text: str, source_file: str) -> SupplierCatalog:
    lines = text.splitlines()
    split_at = _column_split(lines)
    items: list[SupplierCatalogItem] = []
    warnings: list[str] = []
    skipped = 0
    left_state: dict = {}
    right_state: dict = {}
    seen_header = False
    for raw in lines:
        if _HEADER.search(raw):
            seen_header = True
            continue
        if not seen_header:
            continue
        left = raw[:split_at]
        right = raw[split_at:] if len(raw) > split_at else ""
        skipped += _apply_headings(left, left_state, warnings)
        skipped += _apply_headings(right, right_state, warnings)
        covered_to = 0
        for match in _ITEM.finditer(raw):
            state = left_state if match.start() < split_at else right_state
            _append_item(match, state, items)
            covered_to = match.end()
        # Anything that still looks like an item and wasn't consumed is a gap.
        leftover = raw[covered_to:] if covered_to else raw
        # Don't count size/jumbo/header leftovers; those are headings.
        probe = leftover.strip()
        if (
            probe
            and _ITEM_START.search(probe)
            and not _SIZE.search(probe)
            and not _JUMBO.search(probe)
        ):
            # If the leftover is only the right-column portion after a left
            # item, finditer should already have consumed it. Flag otherwise.
            if not _ITEM.search(raw):
                skipped += 1
                warnings.append(f"unparsed CitiQuartz row: {probe[:80]}")

    list_name = "CitiQuartz Price List November 2025"
    if re.search(r"\bcopy\b", source_file, re.I):
        list_name = "Copy of CitiQuartz Price List November 2025"

    return scrub_catalog(
        SupplierCatalog(
            supplier=SUPPLIER,
            effective_date=EFFECTIVE_DATE,
            source_file=source_file,
            list_name=list_name,
            unit_notes="SQ.FT is dollars per square foot; PRICE is dollars per slab.",
            supplier_notes=[CAVEAT_NOTE],
            items=items,
            parse_warnings=warnings,
            skipped_count=skipped,
            price_adjustment_bps=0,
            price_caveat=PRICE_CAVEAT,
            active=True,
        )
    )


def item_key(item: SupplierCatalogItem) -> tuple[str, str]:
    return ((item.color_no or item.color_name).upper(), (item.slab_size or ""))


def diff_catalogs(current: SupplierCatalog, other: SupplierCatalog) -> dict:
    """Compare two CitiQuartz lists (or any catalogs that share item_key).

    ``added`` are in current but not other; ``removed`` are in other but not
    current; ``changed_prices`` share a key but differ in SQ.FT or slab price.
    """
    current_map = {item_key(i): i for i in current.items}
    other_map = {item_key(i): i for i in other.items}
    added = sorted(current_map.keys() - other_map.keys())
    removed = sorted(other_map.keys() - current_map.keys())
    changed: list[tuple[str, str]] = []
    unchanged = 0
    for key in sorted(current_map.keys() & other_map.keys()):
        left = current_map[key]
        right = other_map[key]
        if left.price_cents != right.price_cents or left.slab_price_cents != right.slab_price_cents:
            changed.append(key)
        else:
            unchanged += 1
    return {
        "current_count": len(current.items),
        "other_count": len(other.items),
        "added": added,
        "removed": removed,
        "changed_prices": changed,
        "unchanged": unchanged,
        "added_count": len(added),
        "removed_count": len(removed),
        "changed_count": len(changed),
    }
