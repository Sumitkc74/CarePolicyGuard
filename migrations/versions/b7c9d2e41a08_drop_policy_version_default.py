"""drop invented policy_version default

Revision ID: b7c9d2e41a08
Revises: a1b2c3d4e5f6

evaluation_runs.policy_version previously carried a Python-side ORM
default of "2024.1", so a run with no recorded policy version was stored
as if that version had been recorded. The model default is removed
(null = not recorded). That default was Python-side only, never a
server default, so most databases need no DDL; this migration drops a
server default only where one somehow exists (PostgreSQL/MySQL).
Existing rows are left untouched: a stored "2024.1" cannot be told apart
from a genuinely recorded 2024.1 policy version.
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'b7c9d2e41a08'
down_revision: str | Sequence[str] | None = 'a1b2c3d4e5f6'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("evaluation_runs"):
        return
    cols = {c["name"]: c for c in inspector.get_columns("evaluation_runs")}
    if "policy_version" not in cols:
        return
    if bind.dialect.name in ("postgresql", "mysql"):
        op.alter_column(
            "evaluation_runs",
            "policy_version",
            existing_type=sa.String(length=50),
            server_default=None,
            existing_nullable=True,
        )
    # SQLite/other: the old default was Python-side only and was never
    # written into the table DDL, so there is nothing to drop.


def downgrade() -> None:
    # Deliberately no-op: downgrading must not restore an invented
    # policy version as a default. Null remains "not recorded".
    pass
