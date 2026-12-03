"""Import a tenant price book, branding, and brand files into Postgres.

The files stay in ``STONE_ESTIMATOR_DATA_DIR`` (private; not the git checkout).
This command copies ``tenants/<id>/pricebook.yaml``, ``tenants/<id>/branding.yaml``,
and ``tenants/<id>/brand/*`` into tables with row-level security. It prints
counts only. It does not print prices, margins, file paths, or the database URL.
Supplier catalogs are a separate command.

Example:
    alembic upgrade head
    python -m stone_estimator.stone.import_db_config \\
        --tenant t001 \\
        --data-dir "$STONE_ESTIMATOR_DATA_DIR"

``STONE_ESTIMATOR_DATABASE_URL`` must be the app role URL. On Postgres that
role is ``stone_estimator_app`` (or ``STONE_ESTIMATOR_APP_DB_ROLE``). Run
``alembic upgrade head`` first, with ``STONE_ESTIMATOR_MIGRATION_DATABASE_URL``
set to the owner URL when the app role cannot create tables.
"""

from __future__ import annotations

import argparse
from pathlib import Path

from stone_estimator.db.session import dispose_engine, get_session_factory, open_tenant_session
from stone_estimator.stone.config_store import import_tenant_config


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--tenant", required=True, help="Tenant id, e.g. t001")
    parser.add_argument(
        "--data-dir",
        required=True,
        type=Path,
        help="STONE_ESTIMATOR_DATA_DIR (private; not the git checkout)",
    )
    args = parser.parse_args(argv)
    try:
        factory = get_session_factory()
        with open_tenant_session(factory, args.tenant) as session:
            result = import_tenant_config(args.data_dir, args.tenant, session)
    except ValueError as exc:
        print(f"import failed: {exc}")
        return 1
    except Exception:
        print("import failed: the database is not reachable or is not migrated")
        return 1
    finally:
        dispose_engine()
    book = "yes" if result.pricebook else "no"
    branding = "yes" if result.branding else "no"
    print(
        f"imported pricebook={book} branding={branding} "
        f"assets={result.asset_count} removed={result.removed} for {args.tenant}"
    )
    if result.failed:
        print("import failed: a config file could not be read")
        return 1
    if (
        not result.pricebook
        and not result.branding
        and result.asset_count == 0
        and result.removed == 0
    ):
        print("nothing was imported")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
