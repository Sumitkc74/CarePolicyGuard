"""demo workspace isolation column"""
from alembic import op
import sqlalchemy as sa
revision = 'e5f7a9b31c04'
down_revision = 'd9e2f4a61c37'
branch_labels = None
depends_on = None
def upgrade():
    bind = op.get_bind()
    insp = sa.inspect(bind)
    if "adjudication_logs" in insp.get_table_names():
        cols = [c["name"] for c in insp.get_columns("adjudication_logs")]
        if "workspace_id" not in cols:
            op.add_column("adjudication_logs", sa.Column("workspace_id", sa.String(64), nullable=True))
def downgrade():
    pass  # keep column; dropping would lose isolation labels
