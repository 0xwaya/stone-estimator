"""quote job type

Revision ID: f3c8a1d27b90
Revises: e7a3b9d15c24
Create Date: 2026-12-03 17:00:00.000000

Adds ``quotes.job_type`` so work can be tracked across trades. Existing rows become
``countertops`` (the column default fills them). The value set is a check constraint
rather than a Postgres enum type, so adding a trade later is a constraint swap, not a
type migration. Row-level security and grants on ``quotes`` are unchanged.
"""

from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = "f3c8a1d27b90"
down_revision: str | Sequence[str] | None = "e7a3b9d15c24"
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None

JOB_TYPES = ("countertops", "bathroom", "flooring", "general_remodel", "house_modification")
CONSTRAINT = "ck_quotes_job_type"
INDEX = "ix_quotes_tenant_job_type"


def upgrade() -> None:
    allowed = ", ".join(f"'{value}'" for value in JOB_TYPES)
    with op.batch_alter_table("quotes") as batch:
        batch.add_column(
            sa.Column(
                "job_type",
                sa.String(length=32),
                nullable=False,
                server_default="countertops",
            )
        )
        batch.create_check_constraint(CONSTRAINT, f"job_type IN ({allowed})")
        batch.create_index(INDEX, ["tenant_id", "job_type"])


def downgrade() -> None:
    with op.batch_alter_table("quotes") as batch:
        batch.drop_index(INDEX)
        batch.drop_constraint(CONSTRAINT, type_="check")
        batch.drop_column("job_type")
