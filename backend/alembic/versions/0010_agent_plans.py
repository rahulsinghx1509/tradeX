"""AD-1.1 self-fixing PAPER agent: monthly plans and the decision journal (RK 2026-11-30)

Revision ID: 0010
Revises: 0009
Create Date: 2026-11-30 07:30:00
"""
import sqlalchemy as sa

from alembic import op

revision = '0010'
down_revision = '0009'
branch_labels = None
depends_on = None


def upgrade() -> None:
    op.create_table(
        'agent_plans',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('month', sa.String(length=7), nullable=False),
        sa.Column('status', sa.String(length=10), nullable=False),
        sa.Column('picks', sa.JSON(), nullable=False),
        sa.Column('note', sa.String(length=300), nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('decided_at', sa.DateTime(timezone=True), nullable=True),
    )
    op.create_index('ix_agent_plans_month', 'agent_plans', ['month'])
    op.create_table(
        'agent_events',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('kind', sa.String(length=10), nullable=False),
        sa.Column('text', sa.String(length=500), nullable=False),
        sa.Column('action', sa.String(length=20), nullable=True),
        sa.Column('plan_id', sa.Integer(), nullable=True),
        sa.Column('answer', sa.String(length=10), nullable=True),
    )
    op.create_index('ix_agent_events_at', 'agent_events', ['at'])


def downgrade() -> None:
    op.drop_index('ix_agent_events_at', 'agent_events')
    op.drop_table('agent_events')
    op.drop_index('ix_agent_plans_month', 'agent_plans')
    op.drop_table('agent_plans')
