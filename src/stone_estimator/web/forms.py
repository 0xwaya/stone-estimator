"""Parse the preliminary-estimate form into a public check payload.

The payload is the same shape ``POST /v1/estimate/check`` accepts. It carries
customer prices and job inputs only. Supplier costs, margins, and price-list
rows are never fields on this form.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from dataclasses import dataclass, field
from datetime import date
from decimal import Decimal, InvalidOperation

from pydantic import ValidationError

from stone_estimator.config import Settings
from stone_estimator.db.session import validate_tenant_id
from stone_estimator.pipeline.models import (
    CustomerRelationship,
    CustomerType,
    EstimateStage,
    MaterialCategory,
    QuoteRequest,
)
from stone_estimator.pipeline.pricebook import PricingConfigError, load_pricebook

# Used when the form leaves a quote detail blank so a ballpark can still run.
# Saving refuses these sentinels until a person fills the real values in.
PLACEHOLDER_NAME = "Preliminary"
PLACEHOLDER_PROJECT = "Preliminary estimate"
PLACEHOLDER_ADDRESS = "Address pending"

_MATERIALS = (
    MaterialCategory.QUARTZ,
    MaterialCategory.GRANITE,
    MaterialCategory.QUARTZITE,
    MaterialCategory.MARBLE,
)
_THICKNESS = ("2cm", "3cm")
_TEXT_LIMIT = 200
_MAX_MEASURE = Decimal("1000000")
_MAX_PRICE_CENTS = 1_000_000  # $10,000 per sq ft
_ADDON_CODE = re.compile(r"^[A-Za-z0-9_-]+$")


@dataclass
class AddonField:
    code: str
    description: str
    quantity: str = ""


@dataclass
class FormState:
    values: dict[str, str]
    addons: list[AddonField] = field(default_factory=list)
    errors: list[str] = field(default_factory=list)
    request: QuoteRequest | None = None
    payload: dict | None = None


def _text(raw: Mapping[str, str], key: str) -> str:
    value = raw.get(key, "")
    if not isinstance(value, str):
        return ""
    return value.strip()


def _base_values(raw: Mapping[str, str]) -> dict[str, str]:
    values = {
        "tenant_id": _text(raw, "tenant_id") or "example",
        "approx_sq_ft": _text(raw, "approx_sq_ft"),
        "approx_linear_ft": _text(raw, "approx_linear_ft"),
        "approx_depth_in": _text(raw, "approx_depth_in"),
        "material_category": _text(raw, "material_category") or MaterialCategory.QUARTZ.value,
        "material_name": _text(raw, "material_name"),
        "thickness": _text(raw, "thickness") or "3cm",
        "customer_type": _text(raw, "customer_type") or CustomerType.HOMEOWNER.value,
        "customer_relationship": (
            _text(raw, "customer_relationship") or CustomerRelationship.REPEAT.value
        ),
        "customer_name": _text(raw, "customer_name"),
        "project_name": _text(raw, "project_name"),
        "project_address": _text(raw, "project_address"),
        "project_state": _text(raw, "project_state").upper(),
        "installed_price": _text(raw, "installed_price"),
    }
    return values


def _positive(raw: str, label: str, errors: list[str]) -> Decimal | None:
    if not raw:
        return None
    try:
        amount = Decimal(raw)
    except InvalidOperation:
        errors.append(f"{label} needs to be a number.")
        return None
    if amount <= 0:
        errors.append(f"{label} needs to be greater than zero.")
        return None
    if amount > _MAX_MEASURE:
        errors.append(f"{label} is too large.")
        return None
    return amount


def _dollars_to_cents(raw: str, errors: list[str]) -> int | None:
    text = raw.replace("$", "").replace(",", "").strip()
    if not text:
        return None
    try:
        amount = Decimal(text)
    except InvalidOperation:
        errors.append("Installed price needs to be dollars and cents, like 65.00.")
        return None
    if amount < 0:
        errors.append("Installed price can't be negative.")
        return None
    cents = amount.quantize(Decimal("0.01"))
    if cents != amount:
        errors.append("Installed price needs to be dollars and cents, like 65.00.")
        return None
    value = int(cents * 100)
    if value > _MAX_PRICE_CENTS:
        errors.append("Installed price is too large.")
        return None
    return value


def _quantity(raw: str, label: str, errors: list[str]) -> int:
    if not raw:
        return 0
    if not raw.isdigit():
        errors.append(f"{label} quantity needs to be a whole number.")
        return 0
    qty = int(raw)
    if qty > 1000:
        errors.append(f"{label} quantity is too large.")
        return 0
    return qty


def _limited(value: str, label: str, errors: list[str]) -> str:
    if len(value) > _TEXT_LIMIT:
        errors.append(f"{label} is too long.")
    return value


def _load_addons(
    tenant_id: str, settings: Settings, raw: Mapping[str, str], errors: list[str]
) -> list[AddonField]:
    try:
        validate_tenant_id(tenant_id)
    except ValueError:
        errors.append("Price book id uses letters, digits, '_' or '-' only.")
        return []
    try:
        book = load_pricebook(settings.data_dir, tenant_id)
        price_list = book.active_price_list(date.today())
    except PricingConfigError as exc:
        message = str(exc)
        if message.startswith("no price book"):
            errors.append("No price book is on file for that id.")
        elif message.startswith("no price list"):
            errors.append("That price book has no list in effect today.")
        else:
            errors.append("That price book can't be used for an estimate.")
        return []
    addons: list[AddonField] = []
    for code, addon in sorted(price_list.addons.items(), key=lambda item: item[1].description):
        if _ADDON_CODE.fullmatch(code) is None:
            continue
        posted = _text(raw, f"addon_{code}")
        addons.append(AddonField(code=code, description=addon.description, quantity=posted))
    return addons


def _choice(value: str, allowed: set[str], label: str, errors: list[str]) -> None:
    if value not in allowed:
        errors.append(f"Choose a {label}.")


def prepare_form(raw: Mapping[str, str], settings: Settings, *, price: bool) -> FormState:
    """Build the form state. ``price=True`` validates and prepares a check call."""
    values = _base_values(raw)
    errors: list[str] = []
    for key, label in (
        ("customer_name", "Customer name"),
        ("project_name", "Project name"),
        ("project_address", "Project address"),
        ("material_name", "Color or material name"),
    ):
        _limited(values[key], label, errors)
    _choice(values["material_category"], {item.value for item in _MATERIALS}, "material", errors)
    _choice(values["thickness"], set(_THICKNESS), "thickness", errors)
    _choice(
        values["customer_type"],
        {item.value for item in CustomerType},
        "customer type",
        errors,
    )
    _choice(
        values["customer_relationship"],
        {item.value for item in CustomerRelationship},
        "new or repeat relationship",
        errors,
    )
    if values["project_state"] and (
        len(values["project_state"]) != 2 or not values["project_state"].isalpha()
    ):
        errors.append("State needs to be two letters, or left blank.")
    addons = _load_addons(values["tenant_id"], settings, raw, errors)
    state = FormState(values=values, addons=addons, errors=errors)
    if not price or state.errors:
        return state
    return _with_request(state)


def _with_request(state: FormState) -> FormState:
    values = state.values
    sq_ft = _positive(values["approx_sq_ft"], "Square feet", state.errors)
    linear = _positive(values["approx_linear_ft"], "Length", state.errors)
    depth = _positive(values["approx_depth_in"], "Depth", state.errors)
    rate = _dollars_to_cents(values["installed_price"], state.errors)
    if sq_ft is None and (linear is None or depth is None):
        state.errors.append("Enter square feet, or a length and a depth.")
    quantities: dict[str, int] = {}
    for addon in state.addons:
        qty = _quantity(addon.quantity, addon.description, state.errors)
        if qty > 0:
            quantities[addon.code] = qty
    if state.errors:
        return state
    material_name = values["material_name"] or values["material_category"].replace("_", " ").title()
    data: dict = {
        "tenant_id": values["tenant_id"],
        "customer": {"name": values["customer_name"] or PLACEHOLDER_NAME},
        "project_name": values["project_name"] or PLACEHOLDER_PROJECT,
        "project_address": values["project_address"] or PLACEHOLDER_ADDRESS,
        "material_category": values["material_category"],
        "material_name": material_name,
        "thickness": values["thickness"],
        "stage": EstimateStage.PRELIMINARY.value,
        "customer_type": values["customer_type"],
        "customer_relationship": values["customer_relationship"],
        "addons": quantities,
    }
    if values["project_state"]:
        data["project_state"] = values["project_state"]
    if sq_ft is not None:
        data["approx_sq_ft"] = format(sq_ft, "f")
    else:
        data["approx_linear_ft"] = format(linear, "f")
        data["approx_depth_in"] = format(depth, "f")
    if rate is not None:
        data["rate_cents_per_sq_ft"] = rate
    try:
        request = QuoteRequest.model_validate(data)
    except ValidationError:
        state.errors.append("This estimate couldn't be read. Check the sizes and try again.")
        return state
    include = {
        "tenant_id",
        "customer",
        "project_name",
        "project_address",
        "project_state",
        "material_category",
        "material_name",
        "thickness",
        "stage",
        "approx_sq_ft",
        "approx_linear_ft",
        "approx_depth_in",
        "customer_type",
        "customer_relationship",
        "addons",
        "rate_cents_per_sq_ft",
    }
    state.request = request
    state.payload = request.model_dump(mode="json", include=include, exclude_none=True)
    return state
