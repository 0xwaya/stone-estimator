"""Read supplier list text from a .txt or .pdf path and normalize it."""

from __future__ import annotations

import shutil
import subprocess
from pathlib import Path

# Zero-width and BOM characters that Google Docs PDF exports often insert.
_STRIP_CHARS = {
    "\u200b": "",  # zero-width space
    "\u200c": "",
    "\u200d": "",
    "\ufeff": "",
}


class SourceReadError(ValueError):
    """The source file could not be read as text."""


def normalize_pdf_text(text: str) -> str:
    """Strip zero-width characters that break row parsing."""
    for src, dst in _STRIP_CHARS.items():
        text = text.replace(src, dst)
    return text


def dollars_to_cents(token: str) -> int | None:
    """Parse a printed money token into integer cents.

    Returns None for blank, missing, or call-for-price markers: ``-``, ``***``,
    ``N/A``, ``NA``. Accepts values with or without a leading ``$``.
    """
    raw = token.strip().replace(",", "")
    if not raw or raw in {"-", "—", "***", "N/A", "NA", "n/a"}:
        return None
    if raw.startswith("$"):
        raw = raw[1:].strip()
    if not raw:
        return None
    try:
        # Keep exact cents; reject values that aren't decimal money.
        if "." in raw:
            dollars, frac = raw.split(".", 1)
            if not dollars:
                dollars = "0"
            if not dollars.lstrip("-").isdigit() or not frac.isdigit():
                return None
            frac = (frac + "00")[:2]
            sign = -1 if dollars.startswith("-") else 1
            whole = int(dollars.lstrip("-") or "0")
            return sign * (whole * 100 + int(frac))
        if raw.lstrip("-").isdigit():
            return int(raw) * 100
    except ValueError:
        return None
    return None


def normalize_thickness(value: str | None) -> str | None:
    if not value:
        return None
    compact = value.strip().lower().replace(" ", "")
    # Source typo seen in one Mont heading: "3M" meaning 3cm.
    if compact == "3m":
        compact = "3cm"
    if compact.endswith("cm") or compact.endswith("mm"):
        return compact
    return value.strip().lower()


def read_source_text(path: Path) -> str:
    """Return layout-preserving text for a .txt or .pdf supplier list."""
    path = Path(path)
    if not path.is_file():
        raise SourceReadError(f"source not found: {path}")
    suffix = path.suffix.lower()
    if suffix in {".txt", ".text"}:
        return normalize_pdf_text(path.read_text(encoding="utf-8"))
    if suffix != ".pdf":
        raise SourceReadError(f"unsupported source type: {path.suffix}")
    pdftotext = shutil.which("pdftotext")
    if pdftotext is None:
        raise SourceReadError("pdftotext is required to import a PDF; pass a .txt extract instead")
    result = subprocess.run(
        [pdftotext, "-layout", str(path), "-"],
        check=False,
        capture_output=True,
    )
    if result.returncode != 0:
        err = result.stderr.decode("utf-8", errors="replace").strip()
        raise SourceReadError(f"pdftotext failed: {err or result.returncode}")
    return normalize_pdf_text(result.stdout.decode("utf-8", errors="replace"))


def read_source_pages(path: Path) -> list[tuple[int, str]]:
    """Return 1-indexed (page_number, text) pairs for a source list.

    PDF pages are split on form feeds from ``pdftotext -layout``. A
    ``.txt`` extract with no form feed is treated as a single page.
    """
    text = read_source_text(path)
    chunks = text.split("\f")
    pages: list[tuple[int, str]] = []
    for index, chunk in enumerate(chunks, start=1):
        if chunk.strip() or (index == 1 and not pages):
            pages.append((index, chunk))
    if not pages:
        pages.append((1, text))
    return pages
