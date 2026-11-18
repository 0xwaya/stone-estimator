"""Stone-product module: supplier catalogs, tiering, and budget options.

Shared engine code (pricing, tax, terms, PDF, tenants) stays in
``stone_estimator.pipeline`` and ``stone_estimator.db``. This package holds
stone-only sourcing logic so a later general-contractor product can reuse the
engine without inheriting slab catalogs.
"""

from stone_estimator.stone.budget import BudgetOption, BudgetOptions, price_budget_options
from stone_estimator.stone.catalog import (
    PriceUnit,
    SupplierCatalog,
    SupplierCatalogItem,
    load_supplier_catalog,
    save_supplier_catalog,
)
from stone_estimator.stone.tiers import Tier, TierAssignment, TierMethod, assign_tiers

__all__ = [
    "BudgetOption",
    "BudgetOptions",
    "PriceUnit",
    "SupplierCatalog",
    "SupplierCatalogItem",
    "Tier",
    "TierAssignment",
    "TierMethod",
    "assign_tiers",
    "load_supplier_catalog",
    "price_budget_options",
    "save_supplier_catalog",
]
