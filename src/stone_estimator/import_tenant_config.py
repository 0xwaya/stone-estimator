"""Import a tenant's price book and brand kit from a private data folder into Postgres.

The folder stays outside the git checkout. This command validates what it finds and
copies it into ``tenant_pricebooks`` and ``tenant_brand_files`` (forced row-level
security per tenant). Everything is validated before anything is written, and the
writes are one transaction. It prints counts and file names only: no prices, no
margins, no database URL.

Reads from ``<data-dir>/tenants/<tenant>/``:

- ``pricebook.yaml``: the full price book, including the private cost-plus settings.
  ``confirmed_by_owner`` is stored exactly as the file has it.
- ``branding.yaml`` and ``brand/``: the profile, logo, seal and fonts. A logo or font
  the profile names that is not in ``brand/`` is an error, not a Helvetica fallback.

Example:
    python -m stone_estimator.import_tenant_config --tenant t001 \\
        --data-dir "$STONE_ESTIMATOR_DATA_DIR" --dry-run
    python -m stone_estimator.import_tenant_config --tenant t001 \\
        --data-dir "$STONE_ESTIMATOR_DATA_DIR"

``--dry-run`` validates only and needs no database. A real run needs
``STONE_ESTIMATOR_DATABASE_URL`` set to the app role URL and ``alembic upgrade head``
already run with the owner URL.
"""

from __future__ import annotations

import argparse
import sys
from pathlib import Path

from stone_estimator.db.session import (
    dispose_engine,
    get_session_factory,
    open_tenant_session,
    validate_tenant_id,
)
from stone_estimator.pipeline.pricebook import PriceBook
from stone_estimator.tenant_config import (
    BrandKit,
    TenantConfigError,
    collect_brand_kit,
    ensure_tenant,
    open_items,
    read_pricebook_file,
    store_brand_kit,
    store_pricebook,
    validate_brand_kit,
)


def _parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        description=__doc__, formatter_class=argparse.RawTextHelpFormatter
    )
    parser.add_argument("--tenant", required=True, help="Tenant id, e.g. t001")
    parser.add_argument(
        "--data-dir",
        required=True,
        type=Path,
        help="private STONE_ESTIMATOR_DATA_DIR (not the git checkout)",
    )
    parser.add_argument(
        "--only",
        choices=("all", "pricebook", "branding"),
        default="all",
        help="what to import (default: all)",
    )
    parser.add_argument(
        "--dry-run",
        action="store_true",
        help="validate only; do not connect to a database or write anything",
    )
    return parser


def main(argv: list[str] | None = None) -> int:
    args = _parser().parse_args(argv)
    try:
        tenant_id = validate_tenant_id(args.tenant)
    except ValueError as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1
    folder = args.data_dir / "tenants" / tenant_id
    if not folder.is_dir():
        print(f"import failed: {folder} is not a directory", file=sys.stderr)
        return 1

    book: PriceBook | None = None
    kit: BrandKit | None = None
    try:
        if args.only in ("all", "pricebook"):
            book = read_pricebook_file(folder, tenant_id)
        if args.only in ("all", "branding"):
            kit = collect_brand_kit(folder)
            validate_brand_kit(kit, folder)
    except TenantConfigError as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1

    if book is not None:
        print(f"price book: valid, {len(book.price_lists)} price lists")
        print(f"  cost-plus settings present: {'yes' if book.cost_plus else 'no'}")
        print(f"  confirmed_by_owner: {str(book.confirmed_by_owner).lower()}")
        for item in open_items(book):
            print(f"  open: {item}")
    if kit is not None:
        print(f"brand kit: valid, {len(kit.files)} files ({', '.join(sorted(kit.files))})")
        for name in kit.skipped:
            print(f"  skipped: {name}")

    if args.dry_run:
        print("dry run: nothing was written")
        return 0

    try:
        with open_tenant_session(get_session_factory(), tenant_id) as session:
            ensure_tenant(session, tenant_id)
            if book is not None:
                print(f"price book: {store_pricebook(session, tenant_id, book)}")
            if kit is not None:
                stored = store_brand_kit(session, tenant_id, kit)
                print(
                    f"brand kit: {stored.created} created, {stored.updated} updated, "
                    f"{stored.unchanged} unchanged, {stored.removed} removed"
                )
    except TenantConfigError as exc:
        print(f"import failed: {exc}", file=sys.stderr)
        return 1
    except Exception as exc:
        print(
            "import failed: the database is not reachable or is not migrated "
            f"({type(exc).__name__})",
            file=sys.stderr,
        )
        return 1
    finally:
        dispose_engine()
    print(f"imported tenant config for {tenant_id}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
