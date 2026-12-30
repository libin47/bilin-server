"""m16 drop legacy volumes.layout column

Revision ID: f5a6b7c8d9e0
Revises: e4f6a7b8c9d0
Create Date: 2026-12-30 21:45:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'f5a6b7c8d9e0'
down_revision = 'e4f6a7b8c9d0'
branch_labels = None
depends_on = None


def upgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("volumes")}
    if "layout" not in columns:
        return
    with op.batch_alter_table("volumes", schema=None) as batch_op:
        batch_op.drop_column("layout")


def downgrade():
    bind = op.get_bind()
    columns = {column["name"] for column in sa.inspect(bind).get_columns("volumes")}
    if "layout" in columns:
        return
    with op.batch_alter_table("volumes", schema=None) as batch_op:
        batch_op.add_column(
            sa.Column(
                "layout",
                sa.String(length=16),
                nullable=False,
                server_default="grid",
            )
        )
