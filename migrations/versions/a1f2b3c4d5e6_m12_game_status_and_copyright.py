"""m12 game status started_at and copyright setting

Revision ID: a1f2b3c4d5e6
Revises: d3f5a8c2e714
Create Date: 2026-12-22 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'a1f2b3c4d5e6'
down_revision = 'd3f5a8c2e714'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.add_column(sa.Column('started_at', sa.DateTime(), nullable=True))
        batch_op.add_column(
            sa.Column(
                'status',
                sa.String(length=16),
                nullable=False,
                server_default='unfinished',
            )
        )

    op.execute("UPDATE games SET status = 'completed' WHERE completed = 1")

    op.execute(
        "INSERT OR IGNORE INTO settings (key, value, updated_at) "
        "VALUES ('site.copyright', '\"© 2026 守望者的麦田\"', CURRENT_TIMESTAMP)"
    )


def downgrade():
    with op.batch_alter_table('games', schema=None) as batch_op:
        batch_op.drop_column('status')
        batch_op.drop_column('started_at')

    op.execute("DELETE FROM settings WHERE key = 'site.copyright'")
