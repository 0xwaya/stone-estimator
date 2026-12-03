"""tenant price book, branding, and brand assets

Revision ID: e5c1a9b24f30
Revises: d4a91c0e6b18
Create Date: 2026-12-02 12:00:00.000000

SQLite upgrades create the tables and stop. Postgres also grants the
non-owner app role and forces row-level security, matching supplier_catalogs.

The price book payload may include a cost-plus block. Application code must
not copy that block into a customer-facing response.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "e5c1a9b24f30"
down_revision: str | Sequence[str] | None = "d4a91c0e6b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "tenant_isolation"
TABLES = ("tenant_pricebooks", "tenant_branding", "tenant_brand_assets")


def upgrade() -> None:
    """Store per-tenant price book, branding, and brand files."""
    op.create_table(
        "tenant_pricebooks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_pricebooks_tenant"),
    )
    op.create_index(
        "ix_tenant_pricebooks_tenant_id", "tenant_pricebooks", ["tenant_id"], unique=False
    )
    op.create_table(
        "tenant_branding",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_branding_tenant"),
    )
    op.create_index(
        "ix_tenant_branding_tenant_id", "tenant_branding", ["tenant_id"], unique=False
    )
    op.create_table(
        "tenant_brand_assets",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("asset_name", sa.String(length=200), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "asset_name", name="uq_tenant_brand_assets_tenant_name"),
    )
    op.create_index(
        "ix_tenant_brand_assets_tenant_id", "tenant_brand_assets", ["tenant_id"], unique=False
    )

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    for name in TABLES:
        table = require_ident(name)
        sequence = require_ident(f"{name}_id_seq")
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {role}")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {sequence} TO {role}")
        _enable_tenant_policy(table, role)


def downgrade() -> None:
    """Drop imported tenant price books, branding, and brand files."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        role = require_ident(get_settings().app_db_role)
        for name in TABLES:
            table = require_ident(name)
            sequence = require_ident(f"{name}_id_seq")
            op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
            op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
            op.execute(f"REVOKE ALL ON SEQUENCE {sequence} FROM {role}")
            op.execute(f"REVOKE ALL ON TABLE {table} FROM {role}")
    for name in reversed(TABLES):
        op.drop_index(f"ix_{name}_tenant_id", table_name=name)
        op.drop_table(name)


def _enable_tenant_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )
