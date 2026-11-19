"""supplier catalogs

Revision ID: d4a91c0e6b18
Revises: c1d8a4e07b62
Create Date: 2026-11-19 12:00:00.000000

SQLite upgrades create the table and stop. Postgres also grants the
non-owner app role and forces row-level security, matching the other
tenant-scoped tables.

The payload column holds supplier costs. Application code must not copy it
into a customer-facing response.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "d4a91c0e6b18"
down_revision: str | Sequence[str] | None = "c1d8a4e07b62"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "tenant_isolation"


def upgrade() -> None:
    """Store per-tenant supplier catalogs imported from private YAML."""
    op.create_table(
        "supplier_catalogs",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("catalog_id", sa.String(length=128), nullable=False),
        sa.Column("supplier", sa.String(length=200), nullable=False),
        sa.Column("active", sa.Boolean(), nullable=False),
        sa.Column("effective_on", sa.Date(), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "catalog_id", name="uq_supplier_catalogs_tenant_catalog"),
    )
    op.create_index(
        "ix_supplier_catalogs_tenant_id", "supplier_catalogs", ["tenant_id"], unique=False
    )

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    table = require_ident("supplier_catalogs")
    sequence = require_ident("supplier_catalogs_id_seq")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {role}")
    op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {sequence} TO {role}")
    _enable_tenant_policy(table, role)


def downgrade() -> None:
    """Drop imported supplier catalogs."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        role = require_ident(get_settings().app_db_role)
        table = require_ident("supplier_catalogs")
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        sequence = require_ident("supplier_catalogs_id_seq")
        op.execute(f"REVOKE ALL ON SEQUENCE {sequence} FROM {role}")
        op.execute(f"REVOKE ALL ON TABLE {table} FROM {role}")
    op.drop_index("ix_supplier_catalogs_tenant_id", table_name="supplier_catalogs")
    op.drop_table("supplier_catalogs")


def _enable_tenant_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )
