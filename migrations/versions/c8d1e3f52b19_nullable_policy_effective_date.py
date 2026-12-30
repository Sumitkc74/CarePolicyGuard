"""nullable medicare_policies.effective_date

Revision ID: c8d1e3f52b19
Revises: b7c9d2e41a08

DeclarativePolicy.effective_date previously defaulted to "2024-01-01",
so a policy definition with no recorded effective date was stored and
shown as if that date had been recorded. The schema default is removed
(null = not recorded); this migration makes the column nullable so a
missing date can be stored honestly. Existing rows are left untouched:
a stored "2024-01-01" cannot be told apart from a genuinely recorded
2024-01-01 effective date (two catalog policies record exactly that).
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'c8d1e3f52b19'
down_revision: str | Sequence[str] | None = 'b7c9d2e41a08'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("medicare_policies"):
        return
    cols = {c["name"]: c for c in inspector.get_columns("medicare_policies")}
    if "effective_date" not in cols or cols["effective_date"]["nullable"]:
        return
    if bind.dialect.name == "sqlite":
        # SQLite cannot ALTER a column's nullability in place.
        with op.batch_alter_table("medicare_policies") as batch_op:
            batch_op.alter_column(
                "effective_date",
                existing_type=sa.String(length=50),
                nullable=True,
            )
    else:
        op.alter_column(
            "medicare_policies",
            "effective_date",
            existing_type=sa.String(length=50),
            nullable=True,
        )


def downgrade() -> None:
    # Deliberately no-op: restoring NOT NULL would require inventing an
    # effective date for rows where none is recorded. Null remains
    # "not recorded".
    pass
