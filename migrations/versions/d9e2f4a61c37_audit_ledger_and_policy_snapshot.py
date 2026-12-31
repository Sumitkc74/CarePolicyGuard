"""Append-only audit ledger, policy snapshot, nullable engine version."""
import sqlalchemy as sa
from alembic import op

revision = 'd9e2f4a61c37'
down_revision = 'c8d1e3f52b19'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = insp.get_table_names()
    if "audit_events" not in tables:
        op.create_table(
            "audit_events",
            sa.Column("id", sa.Integer(), primary_key=True),
            sa.Column("event_id", sa.String(64), nullable=False, unique=True),
            sa.Column("case_id", sa.String(100), nullable=True),
            sa.Column("patient_id_masked", sa.String(100), nullable=True),
            sa.Column("event_type", sa.String(64), nullable=False),
            sa.Column("actor_user_id", sa.Integer(), nullable=True),
            sa.Column("actor_role", sa.String(50), nullable=True),
            sa.Column("details", sa.Text(), nullable=True),
            sa.Column("audit_hash", sa.String(64), nullable=True),
            sa.Column("created_at", sa.DateTime(timezone=True), nullable=False),
        )
    if "evaluation_runs" in tables:
        cols = {c["name"] for c in insp.get_columns("evaluation_runs")}
        if "policy_snapshot_json" not in cols:
            op.add_column("evaluation_runs", sa.Column("policy_snapshot_json", sa.Text(), nullable=True))
        # engine_version: drop invented default / NOT NULL where supported; never rewrite rows.
        if bind.dialect.name in ("postgresql", "mysql"):
            op.alter_column("evaluation_runs", "engine_version", nullable=True, server_default=None)


def downgrade():
    # Deliberately no-op for data-bearing changes; ledger rows are audit history.
    pass
