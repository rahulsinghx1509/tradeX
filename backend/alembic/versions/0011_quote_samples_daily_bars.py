"""SL-1.0 live quote samples (real slippage) and DM-1.0 daily bars (RK 2026-12-01)

Revision ID: 0011
Revises: 0010
Create Date: 2026-12-01 10:30:00
"""
import sqlalchemy as sa

from alembic import op

revision = '0011'
down_revision = '0010'
branch_labels = None
depends_on = None

PRICE = sa.Numeric(14, 4)
BIGPK = sa.BigInteger().with_variant(sa.Integer(), 'sqlite')


def upgrade() -> None:
    op.create_table(
        'quote_samples',
        sa.Column('id', BIGPK, primary_key=True),
        sa.Column('at', sa.DateTime(timezone=True), nullable=False),
        sa.Column('kind', sa.String(length=6), nullable=False),
        sa.Column('trade_no', sa.String(length=16), nullable=True),
        sa.Column('strategy', sa.String(length=16), nullable=True),
        sa.Column('side', sa.String(length=4), nullable=True),
        sa.Column('groww_symbol', sa.String(length=64), nullable=False),
        sa.Column('trading_symbol', sa.String(length=64), nullable=True),
        sa.Column('option_type', sa.String(length=2), nullable=True),
        sa.Column('strike', PRICE, nullable=True),
        sa.Column('expiry_date', sa.Date(), nullable=True),
        sa.Column('spot', PRICE, nullable=True),
        sa.Column('ref_price', PRICE, nullable=True),
        sa.Column('ltp', PRICE, nullable=True),
        sa.Column('bid', PRICE, nullable=True),
        sa.Column('ask', PRICE, nullable=True),
        sa.Column('bid_qty', sa.Integer(), nullable=True),
        sa.Column('ask_qty', sa.Integer(), nullable=True),
        sa.Column('lot_size', sa.Integer(), nullable=True),
    )
    op.create_index('ix_quote_samples_at', 'quote_samples', ['at'])
    op.create_index('ix_quote_samples_trade', 'quote_samples', ['trade_no', 'kind'])
    op.create_table(
        'daily_bars',
        sa.Column('id', BIGPK, primary_key=True),
        sa.Column('symbol', sa.String(length=32), nullable=False),
        sa.Column('trade_date', sa.Date(), nullable=False),
        sa.Column('open', PRICE, nullable=True),
        sa.Column('high', PRICE, nullable=True),
        sa.Column('low', PRICE, nullable=True),
        sa.Column('close', PRICE, nullable=True),
        sa.Column('volume', sa.BigInteger(), nullable=True),
        sa.UniqueConstraint('symbol', 'trade_date', name='uq_daily_bar'),
    )


def downgrade() -> None:
    op.drop_table('daily_bars')
    op.drop_index('ix_quote_samples_trade', 'quote_samples')
    op.drop_index('ix_quote_samples_at', 'quote_samples')
    op.drop_table('quote_samples')
