"""m9 home themes and static backgrounds

Revision ID: c9f2a4b7d610
Revises: 2010d3a3fc9d
Create Date: 2026-12-17 18:05:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'c9f2a4b7d610'
down_revision = '2010d3a3fc9d'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'home_themes',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('name', sa.String(length=120), nullable=False),
        sa.Column('board_hash', sa.String(length=64), nullable=True),
        sa.Column('is_default', sa.Boolean(), nullable=False),
        sa.Column('interactions', sa.JSON(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_table(
        'static_home_backgrounds',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('image_hash', sa.String(length=64), nullable=False),
        sa.Column('sort', sa.Integer(), nullable=False),
        sa.Column('created_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('id'),
    )


def downgrade():
    op.drop_table('static_home_backgrounds')
    op.drop_table('home_themes')
