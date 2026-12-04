"""Multi-strategy PAPER signal engine: EMA-921, ORB-1.0 and ET-1.0 run live on NIFTY options.

Every trade gets a number. Telegram gets one ENTRY message per trade (strategy, contract,
quantity, price, exit plan) and one EXIT message quoting the same trade number, plus a 15:05
day report. PAPER only: no order is ever placed (no order code exists in TradeX).

Usage (from the repository root):
    python scripts/signals_paper.py                         # all 3 strategies, ATM buy
    python scripts/signals_paper.py --strategies ORB-1.0,ET-1.0 --mode ATM_SELL
    python scripts/signals_paper.py --once                  # one step, then exit
On the server it runs by itself as the "signals" service. Settings in .env:
    SIGNALS_STRATEGIES=all  SIGNALS_MODE=ATM_BUY   SIGNALS_OFF=1 keeps it switched off
    SLIPPAGE_LOG_OFF=1 stops the SL-1.0 live bid/ask quote readings (docs/01 §33)
    TOP5_OFF=1 stops the T5-1.0 09:21 top-5 NIFTY 50 morning picks (docs/01 §34)
    DIPBUY_OFF=1 stops the DM-2.0 swing dip-buy PAPER trades (docs/01 §35)
"""

import argparse
import logging
import os
import time as _time

import _bootstrap  # noqa: F401
from ema921_paper import SafeNotifier

from app.agent import live as AG
from app.alerts.telegram import get_notifier
from app.core.config import get_settings
from app.core.log_setup import setup_logging
from app.db.session import get_sessionmaker
from app.dipbuy import live as DM
from app.ema921 import engine as E
from app.ema921.paper import utc_now
from app.live import engine as LE
from app.providers.base import ProviderError
from app.providers.groww import GrowwProvider
from app.slippage import sampler as SL
from app.top5 import live as T5

setup_logging()
log = logging.getLogger("signals")


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("--strategies", default="all", help=f"all, or some of {list(LE.STRATEGIES)}")
    p.add_argument("--mode", default="ATM_BUY", choices=E.MODES)
    p.add_argument("--once", action="store_true")
    a = p.parse_args()
    try:
        strategies = LE.parse_strategies(a.strategies)
    except ValueError as exc:
        p.error(str(exc))

    if os.environ.get("SIGNALS_OFF", "").strip() in ("1", "true", "yes"):
        log.info("SIGNALS_OFF is set: the signal engine stays idle.")
        while True:  # idle rather than exit, so Docker doesn't keep restarting it
            _time.sleep(3600)

    s = get_settings()
    provider = GrowwProvider(s)
    notifier = SafeNotifier(get_notifier(s))
    state = LE.LiveState()
    agent_state = AG.AgentState()
    agent_on = os.environ.get("AGENT_OFF", "").strip() not in ("1", "true", "yes")
    # SL-1.0: read live bid/ask quotes to measure real slippage (quotes only, never orders).
    slip_on = os.environ.get("SLIPPAGE_LOG_OFF", "").strip() not in ("1", "true", "yes")
    slip_state = SL.SamplerState()
    # T5-1.0: 09:21 top-5 NIFTY 50 morning picks, PAPER longs (never orders).
    top5_on = os.environ.get("TOP5_OFF", "").strip() not in ("1", "true", "yes")
    top5_state = T5.Top5State()
    # DM-2.0: swing dip-buy, evening plan + fills at the next open, PAPER (never orders).
    dip_on = os.environ.get("DIPBUY_OFF", "").strip() not in ("1", "true", "yes")
    dip_state = DM.DipState()
    Session = get_sessionmaker()
    log.info("PAPER signal engine started: %s, mode %s. No orders, ever.", ",".join(strategies), a.mode)
    while True:
        try:
            client = provider.client()
            with Session() as session:
                log.info(LE.step(session, client, notifier, strategies, a.mode, state, utc_now()))
            if agent_on:  # AD-1.1 self-fixing PAPER agent (AGENT_OFF=1 in .env switches it off)
                with Session() as session:
                    try:
                        log.info(AG.step(session, client, notifier, agent_state, utc_now(), state.options))
                    except Exception:
                        session.rollback()
                        log.exception("AD-1.1 agent step crashed; the other strategies go on")
            if slip_on:  # after the signals, so it never delays an alert
                with Session() as session:
                    try:
                        log.info(SL.step(session, client, slip_state, utc_now()))
                    except Exception:
                        session.rollback()
                        log.exception("SL-1.0 quote sampler failed this minute; signals go on")
            if top5_on:  # after the signals, so it never delays an option alert
                with Session() as session:
                    try:
                        log.info(T5.step(session, client, notifier, top5_state, utc_now()))
                    except Exception:
                        session.rollback()
                        log.exception("T5-1.0 morning picks failed this minute; signals go on")
            if dip_on:  # last, so it never delays an option alert
                with Session() as session:
                    try:
                        log.info(DM.step(session, client, notifier, dip_state, utc_now()))
                    except Exception:
                        session.rollback()
                        log.exception("DM-2.0 dip-buy step failed this minute; signals go on")
        except ProviderError as exc:
            log.error("Groww unavailable: %s", exc)
        except Exception:
            log.exception("signal step crashed; will retry next minute")
        if a.once:
            return 0
        # 5 seconds after each minute, and also at :20 and :35 on 5-minute closes, when the
        # signals and exits are decided (a second look catches a candle Groww sent late).
        _time.sleep(LE.seconds_to_next_look(_time.time()))


if __name__ == "__main__":
    raise SystemExit(main())
