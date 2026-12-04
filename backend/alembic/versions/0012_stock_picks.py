"""T5-1.0 top-5 NIFTY 50 morning picks, PAPER (RK 2026-12-04)

Revision ID: 0012
Revises: 0011
Create Date: 2026-12-04 07:00:00
"""
import sqlalchemy as sa

from alembic import op

revision = '0012'
down_revision = '0011'
branch_labels = None
depends_on = None

PRICE = sa.Numeric(14, 4)
MONEY = sa.Numeric(14, 2)


def upgrade() -> None:
    op.create_table(
        'stock_picks',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('trade_no', sa.String(length=16), nullable=True),
        sa.Column('strategy', sa.String(length=16), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('rank', sa.Integer(), nullable=False),
        sa.Column('symbol', sa.String(length=32), nullable=False),
        sa.Column('points', sa.Integer(), nullable=False),
        sa.Column('reasons', sa.String(length=400), nullable=False),
        sa.Column('ref_price', PRICE, nullable=False),
        sa.Column('atr', PRICE, nullable=False),
        sa.Column('entry_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('entry_price', PRICE, nullable=True),
        sa.Column('entry_fill', PRICE, nullable=True),
        sa.Column('stop', PRICE, nullable=True),
        sa.Column('target', PRICE, nullable=True),
        sa.Column('qty', sa.Integer(), nullable=True),
        sa.Column('exit_time', sa.DateTime(timezone=True), nullable=True),
        sa.Column('exit_price', PRICE, nullable=True),
        sa.Column('exit_fill', PRICE, nullable=True),
        sa.Column('exit_reason', sa.String(length=12), nullable=True),
        sa.Column('gross_pnl', MONEY, nullable=True),
        sa.Column('slippage', MONEY, nullable=True),
        sa.Column('charges', MONEY, nullable=True),
        sa.Column('net_pnl', MONEY, nullable=True),
        sa.Column('status', sa.String(length=8), nullable=False),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('closed_at', sa.DateTime(timezone=True), nullable=True),
        sa.UniqueConstraint('strategy', 'trade_date', 'symbol', name='uq_stock_pick'),
        sa.UniqueConstraint('trade_no', name='uq_stock_pick_no'),
    )
    op.create_index('ix_stock_picks_trade_date', 'stock_picks', ['trade_date'])


def downgrade() -> None:
    op.drop_index('ix_stock_picks_trade_date', 'stock_picks')
    op.drop_table('stock_picks')
