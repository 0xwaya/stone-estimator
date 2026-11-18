"""Daltile fabricator price list adapter (price class CTF, March 16, 2026)."""

from __future__ import annotations

import re
from datetime import date

from stone_estimator.stone.catalog import PriceUnit, SupplierCatalog, SupplierCatalogItem
from stone_estimator.stone.textio import dollars_to_cents, normalize_thickness

SUPPLIER = "Daltile"
EFFECTIVE_DATE = date(2026, 3, 16)
PRICE_CLASS = "CTF"

_NATURAL_TYPES = {
    "Granite": "granite",
    "Marble": "marble",
    "Quartzite": "quartzite",
    "Soapstone": "soapstone",
}
_FINISH = r"Dual|Polished|Honed|Leathered|Leather|Lava|Matte"
_NATURAL = re.compile(
    r"^\s+(?P<ptype>Granite|Marble|Quartzite|Soapstone)\s+"
    r"(?P<cno>[A-Z]\d+)\s+"
    r"(?P<name>.+?)\s+"
    r"(?P<finish>" + _FINISH + r")\s+"
    r"(?P<rest>.+)$"
)
_QUARTZ = re.compile(
    r"^\s*(?P<ptype>One Quartz|Purevana)\s+"
    r"(?P<cno>[A-Z]{1,2}Q?\d+)\s+"
    r"(?P<name>.+?)\s+"
    r"(?P<finish>" + _FINISH + r")\s+"
    r"(?P<size>\d+\"\s*x\s*\d+\")\s+"
    r"(?P<rest>.+)$",
    re.IGNORECASE,
)
# Porcelain / luxora / accessories are parsed more loosely by tokenizing the tail.
_MONEY_OR_BLANK = re.compile(r"\$[\d,.]+|\d+\.\d{2}|-")
_CALL = "Please Call for 2cm Pricing"


def _prices_from_rest(rest: str, n: int) -> list[int | None]:
    """Read up to n trailing money/missing tokens from a column tail."""
    parts = rest.split()
    values: list[int | None] = []
    tokens = parts[-n:] if len(parts) >= n else parts
    # If fewer tokens than columns, left-pad with None (missing earlier columns).
    if len(tokens) < n:
        tokens = [""] * (n - len(tokens)) + tokens
    for tok in tokens:
        if tok in {"-", ""}:
            values.append(None)
        else:
            values.append(dollars_to_cents(tok))
    return values


def _dedupe_key(item: SupplierCatalogItem) -> tuple:
    return (
        item.product_type or "",
        item.color_no or "",
        item.color_name,
        item.finish or "",
        item.thickness or "",
        item.slab_size or "",
    )


def parse_text(text: str, source_file: str) -> SupplierCatalog:
    items: list[SupplierCatalogItem] = []
    warnings: list[str] = []
    skipped = 0
    seen: dict[tuple, SupplierCatalogItem] = {}
    duplicates = 0

    def add(item: SupplierCatalogItem) -> None:
        nonlocal duplicates
        key = _dedupe_key(item)
        prior = seen.get(key)
        if prior is not None:
            duplicates += 1
            prior_cents = prior.price_cents
            new_cents = item.price_cents
            if prior_cents == new_cents:
                return
            # Edward, Nov 18, 2026: keep the highest price (likely the most
            # recent). The other printed price stays in an internal note.
            keep_new = (new_cents or -1) > (prior_cents or -1)
            kept = item if keep_new else prior
            other = prior_cents if keep_new else new_cents
            notes = list(kept.notes)
            if other is not None:
                notes.append(f"duplicate listing also had {other} cents; kept the higher price")
            flags = list(kept.parse_flags)
            if "duplicate_kept_highest_price" not in flags:
                flags.append("duplicate_kept_highest_price")
            kept = kept.model_copy(update={"notes": notes, "parse_flags": flags})
            if prior in items:
                items[items.index(prior)] = kept
            seen[key] = kept
            warnings.append(
                f"duplicate {item.color_no} {item.color_name} {item.finish} "
                f"{item.thickness} has a different price; kept the highest"
            )
            return
        seen[key] = item
        items.append(item)

    for raw in text.splitlines():
        line = raw.rstrip()
        stripped = line.strip()
        if not stripped:
            continue
        if _CALL.lower() in stripped.lower():
            continue
        if re.search(
            r"Price Class|Product Type|Natrural Stones|ONE Quartz|PUREVANA|"
            r"PANORAMIC|LUXORA|Bookmatch|^\*|^Actual Size|^Available Panel|"
            r"^Infinity Vein|^Accessories$|^Elemental Series$|^Exclusive Series|"
            r"^Industrial Series|^Metallic Series|^48 x 96|^Shower Panels|"
            r"^2cm Full Body|^Material Weight|^Full crate|^Minimum purchase|"
            r"^Shipping charges|^CTF$|^\d{6}$",
            stripped,
            re.I,
        ) and not re.search(r"One Quartz|Purevana|Granite|Marble|Quartzite|Soapstone", stripped):
            # Series-prefixed porcelain rows still need to be parsed below.
            if re.match(
                r"^\s*(Elemental Series|Exclusive Series|Industrial Series|"
                r"Metallic Series|48 x 96 Panels|Shower Panels|"
                r"2cm Full Body Vein|Luxora Panels|Accessories)\s+",
                line,
            ):
                pass
            else:
                continue

        nat = _NATURAL.match(line)
        if nat:
            rest = nat.group("rest").strip()
            # 2cm then 3cm. A single number is usually 3cm (most rows omit 2cm).
            # Soapstone uses an explicit '-' in the 2cm column.
            parts = rest.split()
            price_2 = price_3 = None
            if len(parts) == 1:
                # Ambiguous column; almost every one-price natural row is 3cm.
                # Riovalli prints 25.95 without a dollar sign in the 2cm area.
                only = dollars_to_cents(parts[0])
                # Place a lone price in 3cm unless the token sits far left.
                # The extract puts a lone 25.95 under 2cm for Riovalli; flag it.
                if "  " not in rest and only is not None and not parts[0].startswith("$"):
                    price_2 = only
                    flags = ["price_column_uncertain"]
                else:
                    price_3 = only
                    flags = []
            elif len(parts) >= 2:
                price_2 = None if parts[0] == "-" else dollars_to_cents(parts[0])
                price_3 = None if parts[1] == "-" else dollars_to_cents(parts[1])
                flags = []
            else:
                flags = []
            category = _NATURAL_TYPES[nat.group("ptype")]
            for thickness, price in (("2cm", price_2), ("3cm", price_3)):
                if price is None:
                    continue
                add(
                    SupplierCatalogItem(
                        category=category,
                        color_name=nat.group("name").strip(),
                        thickness=thickness,
                        price_cents=price,
                        unit=PriceUnit.UNSPECIFIED,
                        supplier_group=None,
                        finish=nat.group("finish"),
                        color_no=nat.group("cno"),
                        product_type=nat.group("ptype"),
                        parse_flags=list(flags),
                    )
                )
            continue

        qz = _QUARTZ.match(line)
        if qz:
            rest = qz.group("rest").strip()
            parts = rest.split()
            # Optional Grp, then 1.6cm, 2cm, 3cm (some blank).
            grp = None
            money_tokens = []
            if parts and parts[0].isdigit() and len(parts[0]) <= 2:
                grp = parts[0]
                money_tokens = parts[1:]
            else:
                money_tokens = parts
            # Pad on the left so a single trailing price is 3cm.
            while len(money_tokens) < 3:
                money_tokens = [""] + money_tokens
            cents = [dollars_to_cents(t) if t else None for t in money_tokens[:3]]
            ptype = qz.group("ptype").strip()
            category = "quartz" if ptype.lower() == "one quartz" else "purevana"
            for thickness, price in (("1.6cm", cents[0]), ("2cm", cents[1]), ("3cm", cents[2])):
                if price is None:
                    continue
                add(
                    SupplierCatalogItem(
                        category=category,
                        color_name=qz.group("name").strip(),
                        thickness=thickness,
                        price_cents=price,
                        unit=PriceUnit.UNSPECIFIED,
                        supplier_group=grp,
                        finish=qz.group("finish"),
                        color_no=qz.group("cno"),
                        product_type=ptype,
                        slab_size=qz.group("size"),
                    )
                )
            continue

        # Porcelain, luxora, accessories: "Product Type  ColorNo  Name  [Size]  prices..."
        porcelain = re.match(
            r"^\s+(?P<ptype>Elemental Series|Exclusive Series|Industrial Series|"
            r"Metallic Series|48 x 96 Panels|Shower Panels|2cm Full Body Vein|"
            r"Luxora Panels|Accessories)\s+"
            r"(?P<cno>[A-Z]{0,2}\d+)\s+"
            r"(?P<rest>.+)$",
            line,
        )
        if porcelain:
            ptype = porcelain.group("ptype")
            cno = porcelain.group("cno")
            rest = porcelain.group("rest").strip()
            # Trailing money tokens; size may sit just before them.
            tokens = rest.split()
            size = None
            # Walk from the right collecting money; stop at a size or name word.
            money_rev = []
            idx = len(tokens)
            for j in range(len(tokens) - 1, -1, -1):
                if dollars_to_cents(tokens[j]) is not None:
                    money_rev.append(dollars_to_cents(tokens[j]))
                    idx = j
                else:
                    break
            name_tokens = tokens[:idx]
            if name_tokens and re.search(r'\d+"?\s*x\s*\d+', " ".join(name_tokens[-3:]), re.I):
                # Size is one or three tokens at the end of the name, e.g. 32" x 63" or 96"
                if re.match(r'^\d+"?$', name_tokens[-1]) and (
                    len(name_tokens) < 2 or name_tokens[-2].lower() != "x"
                ):
                    size = name_tokens[-1]
                    name_tokens = name_tokens[:-1]
                elif len(name_tokens) >= 3 and name_tokens[-2].lower() == "x":
                    size = " ".join(name_tokens[-3:])
                    name_tokens = name_tokens[:-3]
            name = " ".join(name_tokens).strip()
            money = list(reversed(money_rev))
            # Map known column layouts roughly; record finish/thickness in notes when known.
            series_types = {
                "Elemental Series",
                "Exclusive Series",
                "Industrial Series",
                "Metallic Series",
            }
            if ptype in series_types:
                labels = ["6mm matte", "12mm matte", "6mm polished", "12mm polished"]
                # Fewer prices: keep as many as we have, left-aligned to labels when 4 columns,
                # but missing middle columns are common. Record available prices
                # with uncertain labels
                # if the count isn't 4.
                if len(money) == 4:
                    for label, price in zip(labels, money, strict=True):
                        if price is None:
                            continue
                        th, finish = label.split(" ", 1)
                        add(
                            SupplierCatalogItem(
                                category="porcelain",
                                color_name=name,
                                thickness=normalize_thickness(th),
                                price_cents=price,
                                unit=PriceUnit.UNSPECIFIED,
                                finish=finish,
                                color_no=cno,
                                product_type=ptype,
                                series=ptype,
                            )
                        )
                else:
                    for price in money:
                        add(
                            SupplierCatalogItem(
                                category="porcelain",
                                color_name=name,
                                thickness=None,
                                price_cents=price,
                                unit=PriceUnit.UNSPECIFIED,
                                color_no=cno,
                                product_type=ptype,
                                series=ptype,
                                parse_flags=["porcelain_columns_unmapped"],
                            )
                        )
            elif ptype == "Luxora Panels":
                # Matte, Polished
                finishes = ["Matte", "Polished"]
                for finish, price in zip(finishes[: len(money)], money, strict=False):
                    add(
                        SupplierCatalogItem(
                            category="porcelain",
                            color_name=name,
                            price_cents=price,
                            unit=PriceUnit.UNSPECIFIED,
                            finish=finish,
                            color_no=cno,
                            product_type=ptype,
                            slab_size=size,
                            series="Luxora",
                        )
                    )
            elif ptype == "Accessories":
                for price in money:
                    add(
                        SupplierCatalogItem(
                            category="accessories",
                            color_name=name,
                            price_cents=price,
                            unit=PriceUnit.PER_PIECE,
                            color_no=cno,
                            product_type=ptype,
                            slab_size=size,
                        )
                    )
            else:
                for price in money:
                    add(
                        SupplierCatalogItem(
                            category="porcelain",
                            color_name=name,
                            price_cents=price,
                            unit=PriceUnit.UNSPECIFIED,
                            color_no=cno,
                            product_type=ptype,
                            slab_size=size,
                        )
                    )
            continue

        if re.search(r"\$|\d+\.\d{2}", stripped):
            skipped += 1

    if duplicates:
        warnings.append(
            f"dropped {duplicates} repeated rows (same color no, finish, thickness, size)"
        )

    unit_notes = (
        "The CTF list does not print a price unit on the stone or quartz tables. "
        "A Luxora note prints 'Material Weight - 1.7 lbs/sf', which is a weight, "
        "not a price unit. Column headers are 2cm / 3cm (natural stone) and "
        "1.6cm / 2cm / 3cm plus Size and Grp (ONE Quartz / PUREVANA). "
        "An unlabeled '1.05' appears next to Price Class in the text extract "
        "but is not visible as a labeled multiplier on the pages; it is not applied. "
        "'**Please Call for 2cm Pricing and availability' means no 2cm price."
    )
    return SupplierCatalog(
        supplier=SUPPLIER,
        effective_date=EFFECTIVE_DATE,
        source_file=source_file,
        price_class=PRICE_CLASS,
        list_name="Price Class CTF, effective March 16, 2026",
        unit_notes=unit_notes,
        items=items,
        parse_warnings=warnings,
        skipped_count=skipped,
    )
