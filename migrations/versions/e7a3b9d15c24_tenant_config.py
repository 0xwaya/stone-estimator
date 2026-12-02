"""tenant config: price books and brand files

Revision ID: e7a3b9d15c24
Revises: d4a91c0e6b18
Create Date: 2026-12-01 18:00:00.000000

Moves tenant configuration that used to be files into tenant-scoped tables:
the full price book (including private cost-plus settings) and the brand kit
(``branding.yaml``, logo, seal, fonts). SQLite upgrades create the tables and
stop. Postgres also grants the non-owner app role and forces row-level
security, matching ``supplier_catalogs``.

The price book payload holds cost-plus margins. Application code must not copy
it into a customer-facing response.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "e7a3b9d15c24"
down_revision: str | Sequence[str] | None = "d4a91c0e6b18"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "tenant_isolation"
TABLES = ("tenant_pricebooks", "tenant_brand_files")


def upgrade() -> None:
    """Create the tenant config tables."""
    op.create_table(
        "tenant_pricebooks",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("payload", sa.JSON(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", name="uq_tenant_pricebooks_tenant"),
    )
    op.create_index("ix_tenant_pricebooks_tenant_id", "tenant_pricebooks", ["tenant_id"])
    op.create_table(
        "tenant_brand_files",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("path", sa.String(length=200), nullable=False),
        sa.Column("content", sa.LargeBinary(), nullable=False),
        sa.Column("sha256", sa.String(length=64), nullable=False),
        sa.Column("size_bytes", sa.Integer(), nullable=False),
        sa.Column("imported_at", sa.DateTime(timezone=True), nullable=False),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "path", name="uq_tenant_brand_files_path"),
    )
    op.create_index("ix_tenant_brand_files_tenant_id", "tenant_brand_files", ["tenant_id"])

    if op.get_bind().dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    for table in TABLES:
        ident = require_ident(table)
        op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {ident} TO {role}")
        op.execute(f"GRANT USAGE, SELECT ON SEQUENCE {require_ident(table + '_id_seq')} TO {role}")
        _enable_tenant_policy(ident, role)


def downgrade() -> None:
    """Drop the tenant config tables and everything imported into them."""
    if op.get_bind().dialect.name == "postgresql":
        role = require_ident(get_settings().app_db_role)
        for table in TABLES:
            ident = require_ident(table)
            op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {ident}")
            op.execute(f"ALTER TABLE {ident} NO FORCE ROW LEVEL SECURITY")
            op.execute(f"ALTER TABLE {ident} DISABLE ROW LEVEL SECURITY")
            sequence = require_ident(table + "_id_seq")
            op.execute(f"REVOKE ALL ON SEQUENCE {sequence} FROM {role}")
            op.execute(f"REVOKE ALL ON TABLE {ident} FROM {role}")
    op.drop_index("ix_tenant_brand_files_tenant_id", table_name="tenant_brand_files")
    op.drop_table("tenant_brand_files")
    op.drop_index("ix_tenant_pricebooks_tenant_id", table_name="tenant_pricebooks")
    op.drop_table("tenant_pricebooks")


def _enable_tenant_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )
