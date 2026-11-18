"""api keys and quote approval columns

Revision ID: b7e4c1a82d05
Revises: 9f2c6b1e4a70
Create Date: 2026-11-18 00:20:00.000000

SQLite upgrades create the table and columns and stop. Postgres also grants
the non-owner app role and forces row-level security on api_keys, matching
the policy on the other tenant-scoped tables.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "b7e4c1a82d05"
down_revision: str | Sequence[str] | None = "9f2c6b1e4a70"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

POLICY = "tenant_isolation"


def upgrade() -> None:
    """Add hashed API keys and the columns a saved quote needs to be re-rendered."""
    op.create_table(
        "api_keys",
        sa.Column("id", sa.Integer(), autoincrement=True, nullable=False),
        sa.Column("tenant_id", sa.String(length=64), nullable=False),
        sa.Column("name", sa.String(length=200), nullable=False),
        sa.Column("key_hash", sa.String(length=64), nullable=False),
        sa.Column("key_prefix", sa.String(length=16), nullable=False),
        sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        sa.Column("revoked_at", sa.DateTime(timezone=True), nullable=True),
        sa.ForeignKeyConstraint(["tenant_id"], ["tenants.id"], ondelete="CASCADE"),
        sa.PrimaryKeyConstraint("id"),
        sa.UniqueConstraint("tenant_id", "id", name="uq_api_keys_tenant_id_id"),
        sa.UniqueConstraint("key_hash", name="uq_api_keys_key_hash"),
    )
    op.create_index("ix_api_keys_tenant_id", "api_keys", ["tenant_id"], unique=False)
    op.add_column("quotes", sa.Column("price_list_id", sa.String(length=64), nullable=True))
    op.add_column("quotes", sa.Column("approved_at", sa.DateTime(timezone=True), nullable=True))
    op.add_column("quotes", sa.Column("approved_by_key_id", sa.Integer(), nullable=True))

    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    table = require_ident("api_keys")
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {table} TO {role}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
    _enable_tenant_policy(table, role)


def downgrade() -> None:
    """Drop API keys and the quote approval columns."""
    bind = op.get_bind()
    if bind.dialect.name == "postgresql":
        role = require_ident(get_settings().app_db_role)
        table = require_ident("api_keys")
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {table}")
        op.execute(f"ALTER TABLE {table} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {table} DISABLE ROW LEVEL SECURITY")
        op.execute(f"REVOKE ALL ON TABLE {table} FROM {role}")
    op.drop_column("quotes", "approved_by_key_id")
    op.drop_column("quotes", "approved_at")
    op.drop_column("quotes", "price_list_id")
    op.drop_index("ix_api_keys_tenant_id", table_name="api_keys")
    op.drop_table("api_keys")


def _enable_tenant_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )
