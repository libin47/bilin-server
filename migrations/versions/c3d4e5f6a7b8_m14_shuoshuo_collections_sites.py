"""m14 shuoshuo collections sites and new settings

Revision ID: c3d4e5f6a7b8
Revises: b2c3d4e5f6a7
Create Date: 2026-12-24 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c3d4e5f6a7b8'
down_revision = 'b2c3d4e5f6a7'
branch_labels = None
depends_on = None


NEW_SETTINGS = (
    ('site.about_desc', '关于这片麦田、关于我，以及一些想说的话。'),
    ('site.about_default_path', ''),
    ('site.collection_gallery_desc', '收藏的其他网站的好东西，散落在各处。'),
    ('site.site_gallery_desc', '我的其他站点，各自生长。'),
    ('game.steamgriddb_api_key', ''),
)


def upgrade():
    op.create_table(
        'shuoshuos',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('content', sa.Text(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    for table in ('collections', 'sites'):
        op.create_table(
            table,
            sa.Column('id', sa.Integer(), nullable=False),
            sa.Column('name', sa.String(length=120), nullable=False),
            sa.Column('tags', sa.JSON(), nullable=False),
            sa.Column('description', sa.Text(), nullable=False),
            sa.Column('url', sa.String(length=500), nullable=False),
            sa.Column('cover_hash', sa.String(length=64), nullable=True),
            sa.Column('created_at', sa.DateTime(), nullable=False),
            sa.Column('updated_at', sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint('id'),
        )
    for key, value in NEW_SETTINGS:
        op.execute(
            "INSERT OR IGNORE INTO settings (key, value, updated_at) "
            f"VALUES ('{key}', '\"{value}\"', CURRENT_TIMESTAMP)"
        )


def downgrade():
    for key, _ in NEW_SETTINGS:
        op.execute("DELETE FROM settings WHERE key = '" + key + "'")
    op.drop_table('sites')
    op.drop_table('collections')
    op.drop_table('shuoshuos')
