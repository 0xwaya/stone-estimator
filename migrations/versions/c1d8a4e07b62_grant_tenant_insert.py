"""grant the app role insert on the tenant registry

Revision ID: c1d8a4e07b62
Revises: b7e4c1a82d05
Create Date: 2026-11-18 22:40:00.000000

The registry policy already limits writes to the bound tenant id. The app
role previously had SELECT only, so a bootstrap key could not create its
tenant. SQLite upgrades record this revision and do nothing.
"""

from collections.abc import Sequence

from alembic import op

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "c1d8a4e07b62"
down_revision: str | Sequence[str] | None = "b7e4c1a82d05"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Let the non-owner app role insert its own tenant row."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    table = require_ident("tenants")
    op.execute(f"GRANT INSERT ON TABLE {table} TO {role}")


def downgrade() -> None:
    """Remove the registry insert grant. SELECT remains."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    table = require_ident("tenants")
    op.execute(f"REVOKE INSERT ON TABLE {table} FROM {role}")
