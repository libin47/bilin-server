"""m13 album volume items description date and drop layout

Revision ID: b2c3d4e5f6a7
Revises: a1f2b3c4d5e6
Create Date: 2026-12-23 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b2c3d4e5f6a7'
down_revision = 'a1f2b3c4d5e6'
branch_labels = None
depends_on = None


def upgrade():
    with op.batch_alter_table('volume_images', schema=None) as batch_op:
        batch_op.add_column(sa.Column('description', sa.Text(), nullable=True))
        batch_op.add_column(sa.Column('photo_date', sa.Date(), nullable=True))
        batch_op.alter_column(
            'image_id', existing_type=sa.Integer(), nullable=True
        )

    op.execute(
        "UPDATE volume_images SET photo_date = DATE(created_at) "
        "WHERE photo_date IS NULL"
    )

    op.execute(
        "INSERT OR IGNORE INTO settings (key, value, updated_at) "
        "VALUES ('site.album_gallery_desc', '\"一册一卷，都是走过的光景。\"', CURRENT_TIMESTAMP)"
    )


def downgrade():
    op.execute("DELETE FROM settings WHERE key = 'site.album_gallery_desc'")
    with op.batch_alter_table('volume_images', schema=None) as batch_op:
        batch_op.alter_column(
            'image_id', existing_type=sa.Integer(), nullable=False
        )
        batch_op.drop_column('photo_date')
        batch_op.drop_column('description')
