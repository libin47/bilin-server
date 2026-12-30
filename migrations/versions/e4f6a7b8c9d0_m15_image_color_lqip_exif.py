"""m15 image dominant color lqip and exif fields

Revision ID: e4f6a7b8c9d0
Revises: c3d4e5f6a7b8
Create Date: 2026-12-26 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'e4f6a7b8c9d0'
down_revision = 'c3d4e5f6a7b8'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('images', schema=None) as batch_op:
        batch_op.add_column(sa.Column('dominant_color', sa.String(length=16), nullable=True))
        batch_op.add_column(sa.Column('lqip', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('exif', sa.JSON(), nullable=True))


def downgrade():
    with op.batch_alter_table('images', schema=None) as batch_op:
        batch_op.drop_column('exif')
        batch_op.drop_column('lqip')
        batch_op.drop_column('dominant_color')
