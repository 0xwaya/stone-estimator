"""postgres row level security

Revision ID: 9f2c6b1e4a70
Revises: 3e3bb823c292
Create Date: 2026-11-17 16:46:00.000000

SQLite upgrades record this revision and do nothing. Postgres enables forced
row-level security on every tenant-scoped table and on the tenants registry,
and grants the non-owner app role access through those policies.

The role is left in place on downgrade. It is cluster-wide and may be used by
another database; passwords are set outside this migration.
"""

from collections.abc import Sequence

from alembic import op
from sqlalchemy import text

from stone_estimator.config import get_settings
from stone_estimator.sql_ident import require_ident

revision: str = "9f2c6b1e4a70"
down_revision: str | Sequence[str] | None = "3e3bb823c292"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

# Tables that existed when this migration was written. A later tenant-scoped
# table adds its own policy in a later revision. Tests fail when a tenant-scoped
# table is not named beside FORCE ROW LEVEL SECURITY in some revision.
TENANT_SCOPED_TABLES = ("customers", "quotes")
REGISTRY_TABLE = "tenants"
POLICY = "tenant_isolation"


def upgrade() -> None:
    """Enable forced tenant row-level security on Postgres."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    _create_app_role(role)
    op.execute(f"GRANT USAGE ON SCHEMA public TO {role}")
    scoped = ", ".join(require_ident(name) for name in TENANT_SCOPED_TABLES)
    op.execute(f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLE {scoped} TO {role}")
    op.execute(f"GRANT SELECT ON TABLE {require_ident(REGISTRY_TABLE)} TO {role}")
    op.execute(f"GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA public TO {role}")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"GRANT SELECT, INSERT, UPDATE, DELETE ON TABLES TO {role}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public GRANT USAGE, SELECT ON SEQUENCES TO {role}"
    )
    for table in TENANT_SCOPED_TABLES:
        _enable_tenant_policy(require_ident(table), role)
    _enable_registry_policy(require_ident(REGISTRY_TABLE), role)


def downgrade() -> None:
    """Remove policies and grants. The login role itself is not dropped."""
    bind = op.get_bind()
    if bind.dialect.name != "postgresql":
        return
    role = require_ident(get_settings().app_db_role)
    for table in (*TENANT_SCOPED_TABLES, REGISTRY_TABLE):
        ident = require_ident(table)
        op.execute(f"DROP POLICY IF EXISTS {POLICY} ON {ident}")
        op.execute(f"ALTER TABLE {ident} NO FORCE ROW LEVEL SECURITY")
        op.execute(f"ALTER TABLE {ident} DISABLE ROW LEVEL SECURITY")
    op.execute(
        "ALTER DEFAULT PRIVILEGES IN SCHEMA public "
        f"REVOKE SELECT, INSERT, UPDATE, DELETE ON TABLES FROM {role}"
    )
    op.execute(
        f"ALTER DEFAULT PRIVILEGES IN SCHEMA public REVOKE USAGE, SELECT ON SEQUENCES FROM {role}"
    )
    op.execute(f"REVOKE ALL ON ALL SEQUENCES IN SCHEMA public FROM {role}")
    names = ", ".join(require_ident(name) for name in (*TENANT_SCOPED_TABLES, REGISTRY_TABLE))
    op.execute(f"REVOKE ALL ON TABLE {names} FROM {role}")
    op.execute(f"REVOKE USAGE ON SCHEMA public FROM {role}")


def _create_app_role(role: str) -> None:
    row = (
        op.get_bind()
        .execute(
            text("SELECT rolsuper, rolbypassrls FROM pg_roles WHERE rolname = :role"),
            {"role": role},
        )
        .first()
    )
    if row is None:
        op.execute(
            f"CREATE ROLE {role} LOGIN NOSUPERUSER NOCREATEDB NOCREATEROLE NOINHERIT NOBYPASSRLS"
        )
        return
    if row.rolsuper or row.rolbypassrls:
        raise RuntimeError(
            f"{role} already exists as a superuser or with BYPASSRLS. "
            "The app role must be subject to row-level security."
        )


def _enable_tenant_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (tenant_id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (tenant_id = current_setting('app.tenant_id', true))"
    )


def _enable_registry_policy(table: str, role: str) -> None:
    op.execute(f"ALTER TABLE {table} ENABLE ROW LEVEL SECURITY")
    op.execute(f"ALTER TABLE {table} FORCE ROW LEVEL SECURITY")
    op.execute(
        f"CREATE POLICY {POLICY} ON {table} "
        f"AS PERMISSIVE FOR ALL TO {role} "
        "USING (id = current_setting('app.tenant_id', true)) "
        "WITH CHECK (id = current_setting('app.tenant_id', true))"
    )
