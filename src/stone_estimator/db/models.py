"""ORM models. Money in integer cents. Tenant-scoped tables carry tenant_id.

Composite foreign keys (tenant_id, id) make it impossible to attach one tenant's quote
to another tenant's customer, even by mistake. Postgres row-level security is applied
by the Alembic migration, not by these classes.
"""

from datetime import UTC, date, datetime

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    ForeignKey,
    ForeignKeyConstraint,
    Integer,
    LargeBinary,
    String,
    UniqueConstraint,
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column


def _now() -> datetime:
    return datetime.now(UTC)


class Base(DeclarativeBase):
    pass


class Tenant(Base):
    __tablename__ = "tenants"

    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    name: Mapped[str] = mapped_column(String(200))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class CustomerRow(Base):
    __tablename__ = "customers"
    __table_args__ = (UniqueConstraint("tenant_id", "id", name="uq_customers_tenant_id_id"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    company: Mapped[str | None] = mapped_column(String(200))
    email: Mapped[str | None] = mapped_column(String(320))
    phone: Mapped[str | None] = mapped_column(String(50))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class QuoteRow(Base):
    __tablename__ = "quotes"
    __table_args__ = (
        UniqueConstraint("tenant_id", "quote_number", name="uq_quotes_tenant_number"),
        ForeignKeyConstraint(
            ["tenant_id", "customer_id"],
            ["customers.tenant_id", "customers.id"],
            name="fk_quotes_customer_same_tenant",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    customer_id: Mapped[int | None] = mapped_column(Integer)
    quote_number: Mapped[str | None] = mapped_column(String(40))
    status: Mapped[str] = mapped_column(String(20), default="draft")
    total_cents: Mapped[int] = mapped_column(Integer)
    price_list_id: Mapped[str | None] = mapped_column(String(64))
    snapshot: Mapped[dict] = mapped_column(JSON, doc="Frozen priced Quote; never recomputed")
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    approved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    approved_by_key_id: Mapped[int | None] = mapped_column(Integer)


class SupplierCatalogRow(Base):
    """One imported supplier catalog for a tenant.

    ``payload`` is the parsed catalog, including supplier costs. It is read
    only by the estimator on the server. Do not put this column, or any field
    inside it, into HTML, JavaScript, or a customer-facing response.
    """

    __tablename__ = "supplier_catalogs"
    __table_args__ = (
        UniqueConstraint("tenant_id", "catalog_id", name="uq_supplier_catalogs_tenant_catalog"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    catalog_id: Mapped[str] = mapped_column(String(128))
    supplier: Mapped[str] = mapped_column(String(200))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    effective_on: Mapped[date] = mapped_column(Date)
    payload: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TenantPricebookRow(Base):
    """Imported price book for one tenant.

    ``payload`` is the parsed pricebook.yaml, including ``cost_plus`` when the
    file has it. That block is internal. Do not copy this column into a
    customer-facing response.
    """

    __tablename__ = "tenant_pricebooks"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_tenant_pricebooks_tenant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    payload: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TenantBrandingRow(Base):
    """Imported branding.yaml for one tenant. Logos and fonts are separate rows."""

    __tablename__ = "tenant_branding"
    __table_args__ = (UniqueConstraint("tenant_id", name="uq_tenant_branding_tenant"),)

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    payload: Mapped[dict] = mapped_column(JSON)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class TenantBrandAssetRow(Base):
    """One file from ``tenants/<id>/brand/`` (font, logo, seal, or other).

    ``asset_name`` is the path relative to that folder, so ``logo_path`` and
    ``*_font_file`` still resolve by file name.
    """

    __tablename__ = "tenant_brand_assets"
    __table_args__ = (
        UniqueConstraint("tenant_id", "asset_name", name="uq_tenant_brand_assets_tenant_name"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    asset_name: Mapped[str] = mapped_column(String(200))
    content: Mapped[bytes] = mapped_column(LargeBinary)
    imported_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)


class ApiKeyRow(Base):
    """A tenant API key. Only the sha256 of the full key is stored.

    The plaintext key is shown once, by the management CLI. ``key_prefix`` is the
    first characters of the secret, so an operator can tell keys apart.
    """

    __tablename__ = "api_keys"
    __table_args__ = (
        UniqueConstraint("tenant_id", "id", name="uq_api_keys_tenant_id_id"),
        UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    tenant_id: Mapped[str] = mapped_column(
        String(64), ForeignKey("tenants.id", ondelete="CASCADE"), index=True
    )
    name: Mapped[str] = mapped_column(String(200))
    key_hash: Mapped[str] = mapped_column(String(64))
    key_prefix: Mapped[str] = mapped_column(String(16))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), default=_now)
    revoked_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))


def tenant_scoped_table_names() -> tuple[str, ...]:
    """Tables that carry tenant_id. The tenants registry is not one of them."""
    return tuple(table.name for table in Base.metadata.sorted_tables if "tenant_id" in table.c)
