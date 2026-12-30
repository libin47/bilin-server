"""m11 system

Revision ID: d3f5a8c2e714
Revises: b7e1c4d9a2f3
Create Date: 2026-12-18 12:00:00.000000

"""
from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision = 'd3f5a8c2e714'
down_revision = 'b7e1c4d9a2f3'
branch_labels = None
depends_on = None


def upgrade():
    op.create_table(
        'async_jobs',
        sa.Column('id', sa.Integer(), nullable=False),
        sa.Column('job_type', sa.String(length=64), nullable=False),
        sa.Column('status', sa.String(length=16), nullable=False),
        sa.Column('params', sa.JSON(), nullable=True),
        sa.Column('result', sa.JSON(), nullable=True),
        sa.Column('error', sa.Text(), nullable=True),
        sa.Column('started_at', sa.DateTime(), nullable=False),
        sa.Column('finished_at', sa.DateTime(), nullable=True),
        sa.PrimaryKeyConstraint('id'),
    )
    op.create_index('ix_async_jobs_job_type', 'async_jobs', ['job_type'], unique=False)
    op.create_index('ix_async_jobs_status', 'async_jobs', ['status'], unique=False)
    op.create_index(
        'ix_async_jobs_type_time', 'async_jobs', ['job_type', 'started_at'], unique=False
    )


def downgrade():
    op.drop_index('ix_async_jobs_type_time', table_name='async_jobs')
    op.drop_index('ix_async_jobs_status', table_name='async_jobs')
    op.drop_index('ix_async_jobs_job_type', table_name='async_jobs')
    op.drop_table('async_jobs')
