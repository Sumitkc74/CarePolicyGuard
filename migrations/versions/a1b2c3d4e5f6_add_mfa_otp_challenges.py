"""add_mfa_otp_challenges and signer_user_id

Revision ID: a1b2c3d4e5f6
Revises: 5f695efff56e
"""
from collections.abc import Sequence

import sqlalchemy as sa
from alembic import op

revision: str = 'a1b2c3d4e5f6'
down_revision: str | Sequence[str] | None = '5f695efff56e'
branch_labels: str | Sequence[str] | None = None
depends_on: str | Sequence[str] | None = None


def upgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if not inspector.has_table("mfa_otp_challenges"):
        op.create_table(
            "mfa_otp_challenges",
            sa.Column("id", sa.Integer(), primary_key=True, autoincrement=True),
            sa.Column("nonce", sa.String(length=64), nullable=False, unique=True),
            sa.Column("user_id", sa.Integer(), sa.ForeignKey("users.id", ondelete="CASCADE"), nullable=False),
            sa.Column("method", sa.String(length=20), nullable=False, server_default="email_otp"),
            sa.Column("code_hash", sa.String(length=64), nullable=False),
            sa.Column("attempts", sa.Integer(), nullable=False, server_default="0"),
            sa.Column("expires_at", sa.DateTime(timezone=True), nullable=False),
            sa.Column("consumed_at", sa.DateTime(timezone=True), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
        op.create_index("ix_mfa_otp_challenges_nonce", "mfa_otp_challenges", ["nonce"])
        op.create_index("ix_mfa_otp_challenges_user_id", "mfa_otp_challenges", ["user_id"])
    if inspector.has_table("adjudication_logs"):
        cols = {c["name"] for c in inspector.get_columns("adjudication_logs")}
        if "signer_user_id" not in cols:
            op.add_column("adjudication_logs", sa.Column("signer_user_id", sa.Integer(), nullable=True))


def downgrade() -> None:
    bind = op.get_bind()
    inspector = sa.inspect(bind)
    if inspector.has_table("adjudication_logs"):
        cols = {c["name"] for c in inspector.get_columns("adjudication_logs")}
        if "signer_user_id" in cols:
            op.drop_column("adjudication_logs", "signer_user_id")
    if inspector.has_table("mfa_otp_challenges"):
        op.drop_table("mfa_otp_challenges")
