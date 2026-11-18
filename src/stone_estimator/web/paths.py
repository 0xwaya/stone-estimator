"""Locate templates and static assets from the package or the checkout."""

from pathlib import Path

PACKAGE_DIR = Path(__file__).resolve().parent
TEMPLATES_DIR = PACKAGE_DIR / "templates"
STATIC_DIR = PACKAGE_DIR / "static"

# Literal path Vercel's FastAPI static analysis can promote to the CDN.
# The same files are package data, so an installed wheel still has them.
SOURCE_STATIC = "src/stone_estimator/web/static"


def static_directory() -> Path:
    """Return the static directory that exists in this environment."""
    source = Path(SOURCE_STATIC)
    if source.is_dir():
        return source
    if STATIC_DIR.is_dir():
        return STATIC_DIR
    raise RuntimeError(f"static assets missing; looked in {source} and {STATIC_DIR}")


def templates_directory() -> Path:
    if not TEMPLATES_DIR.is_dir():
        raise RuntimeError(f"templates missing at {TEMPLATES_DIR}")
    return TEMPLATES_DIR
