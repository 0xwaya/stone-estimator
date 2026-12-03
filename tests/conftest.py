import os
from datetime import date
from pathlib import Path
from typing import Any

import pytest

from stone_estimator.pipeline.models import QuoteRequest
from stone_estimator.pipeline.pricebook import PriceBook, load_pricebook
from stone_estimator.pipeline.tax import TaxTable, load_tax_table

REPO_ROOT = Path(__file__).resolve().parent.parent
DATA_DIR = REPO_ROOT / "data"
TODAY = date(2026, 11, 17)


@pytest.fixture
def data_dir() -> Path:
    return DATA_DIR


@pytest.fixture
def example_book() -> PriceBook:
    return load_pricebook(DATA_DIR, "example")


PRIVATE_DATA_DIR_ENV = "STONE_ESTIMATOR_PRIVATE_DATA_DIR"


@pytest.fixture
def t001_book() -> PriceBook:
    """The first tenant's book. The repo copy has no cost-plus settings.

    Set STONE_ESTIMATOR_PRIVATE_DATA_DIR to the private data folder to run the
    cost-plus regression cases against the full book. Without it they are skipped.
    """
    private = os.environ.get(PRIVATE_DATA_DIR_ENV)
    return load_pricebook(Path(private) if private else DATA_DIR, "t001")


@pytest.fixture
def tax_table() -> TaxTable:
    return load_tax_table(DATA_DIR)


def make_request(**overrides: Any) -> QuoteRequest:
    base: dict[str, Any] = {
        "tenant_id": "example",
        "customer": {"name": "Test Customer"},
        "project_name": "Test project",
        "project_address": "1 Example St",
        "project_state": "OH",
        "quote_date": TODAY,
        "material_category": "quartz",
        "material_name": "Example White",
        "thickness": "3cm",
        "sq_ft_override": 40,
        "rate_cents_per_sq_ft": 5500,
    }
    base.update(overrides)
    return QuoteRequest.model_validate(base)


@pytest.fixture(autouse=True)
def _fresh_rate_limiter() -> None:
    from stone_estimator.ratelimit import reset_limiter

    reset_limiter()
