"""m10 visits

Revision ID: b7e1c4d9a2f3
Revises: c9f2a4b7d610
Create Date: 2026-12-18 10:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'b7e1c4d9a2f3'
down_revision = 'c9f2a4b7d610'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'visit_daily',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('pv', sa.Integer(), nullable=False),
        sa.Column('uv', sa.Integer(), nullable=False),
        sa.Column('ip_uv', sa.Integer(), nullable=False),
        sa.Column('updated_at', sa.DateTime(), nullable=False),
        sa.PrimaryKeyConstraint('date'),
    )
    op.create_table(
        'visit_page_daily',
        sa.Column('date', sa.Date(), nullable=False),
        sa.Column('path', sa.String(length=255), nullable=False),
        sa.Column('pv', sa.Integer(), nullable=False),
        sa.PrimaryKeyConstraint('date', 'path'),
    )


def downgrade():
    op.drop_table('visit_page_daily')
    op.drop_table('visit_daily')
