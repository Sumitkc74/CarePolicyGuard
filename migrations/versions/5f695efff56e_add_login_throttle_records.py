"""add_login_throttle_records

Revision ID: 5f695efff56e
Revises: 716b2f0e0fa7
Create Date: 2026-12-04 12:22:20.196322

"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

# revision identifiers, used by Alembic.
revision: str = '5f695efff56e'
down_revision: str | Sequence[str] | None = '716b2f0e0fa7'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    """Upgrade schema by creating login_throttle_records if absent."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("login_throttle_records"):
        op.create_table(
            "login_throttle_records",
            sa.Column("throttle_key", sa.String(length=255), nullable=False),
            sa.Column("failed_attempts", sa.Integer(), nullable=False),
            sa.Column("window_started_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("locked_until", sa.DateTime(timezone=True), nullable=True),
            sa.PrimaryKeyConstraint("throttle_key"),
        )


def downgrade() -> None:
    """Downgrade schema by dropping only login_throttle_records."""
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("login_throttle_records"):
        op.drop_table("login_throttle_records")
