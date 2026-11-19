"""Import private supplier-catalog YAML into Postgres.

The YAML stays in ``STONE_ESTIMATOR_DATA_DIR`` (never in the git repo). This
command copies it into ``supplier_catalogs``, which has row-level security
per tenant. It prints counts only. It does not print prices, margins, or the
database URL.

Example:
    alembic upgrade head
    python -m stone_estimator.stone.import_db_catalogs \\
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
from stone_estimator.stone.catalog_store import import_supplier_catalogs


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
            result = import_supplier_catalogs(args.data_dir, args.tenant, session)
    except ValueError as exc:
        print(f"import failed: {exc}")
        return 1
    except Exception:
        print("import failed: the database is not reachable or is not migrated")
        return 1
    finally:
        dispose_engine()
    print(
        f"imported {result.catalog_count} catalogs for {args.tenant} "
        f"({result.item_count} items, {result.skipped} skipped, {result.removed} removed)"
    )
    if result.catalog_count == 0 and result.removed == 0:
        print("no supplier catalogs were imported")
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
