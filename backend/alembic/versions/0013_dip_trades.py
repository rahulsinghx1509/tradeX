"""DM-2.0 swing dip-buy PAPER trades (RK 2026-12-04)

Revision ID: 0013
Revises: 0012
Create Date: 2026-12-04 09:00:00
"""
import sqlalchemy as sa

from alembic import op

revision = '0013'
down_revision = '0012'
branch_labels = None
depends_on = None

PRICE = sa.Numeric(14, 4)
MONEY = sa.Numeric(14, 2)


def upgrade() -> None:
    op.create_table(
        'dip_trades',
        sa.Column('id', sa.Integer(), primary_key=True),
        sa.Column('trade_no', sa.String(length=16), nullable=True),
        sa.Column('strategy', sa.String(length=16), nullable=False),
        sa.Column('symbol', sa.String(length=32), nullable=False),
        sa.Column('signal_day', sa.Date(), nullable=False),
        sa.Column('rsi2', PRICE, nullable=False),
        sa.Column('signal_close', PRICE, nullable=False),
        sa.Column('status', sa.String(length=8), nullable=False),
        sa.Column('entry_day', sa.Date(), nullable=True),
        sa.Column('entry_price', PRICE, nullable=True),
        sa.Column('qty', sa.Integer(), nullable=True),
        sa.Column('exit_signal_day', sa.Date(), nullable=True),
        sa.Column('exit_reason', sa.String(length=8), nullable=True),
        sa.Column('exit_day', sa.Date(), nullable=True),
        sa.Column('exit_price', PRICE, nullable=True),
        sa.Column('last_close', PRICE, nullable=True),
        sa.Column('last_close_day', sa.Date(), nullable=True),
        sa.Column('days_held', sa.Integer(), nullable=True),
        sa.Column('gross_pnl', MONEY, nullable=True),
        sa.Column('slippage', MONEY, nullable=True),
        sa.Column('charges', MONEY, nullable=True),
        sa.Column('net_pnl', MONEY, nullable=True),
        sa.Column('created_at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('updated_at', sa.DateTime(timezone=True), nullable=False),
        sa.UniqueConstraint('strategy', 'symbol', 'signal_day', name='uq_dip_trade'),
        sa.UniqueConstraint('trade_no', name='uq_dip_trade_no'),
    )
    op.create_index('ix_dip_trades_signal_day', 'dip_trades', ['signal_day'])
    op.create_index('ix_dip_trades_entry_day', 'dip_trades', ['entry_day'])
    op.create_index('ix_dip_trades_exit_day', 'dip_trades', ['exit_day'])


def downgrade() -> None:
    for c in ('exit_day', 'entry_day', 'signal_day'):
        op.drop_index(f'ix_dip_trades_{c}', 'dip_trades')
    op.drop_table('dip_trades')
