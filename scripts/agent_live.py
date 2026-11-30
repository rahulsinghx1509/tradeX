"""AD-1.1 self-fixing PAPER agent: make a plan, see its status, answer its questions.

The agent itself runs inside the `signals` service (every minute in market hours). These
commands only talk to it through the database. PAPER only: no order is ever placed.

Usage (from the repository root):
    python scripts/agent_live.py status          # plan, picks, questions, last decisions
    python scripts/agent_live.py plan            # (re)build this month's plan now (asks to approve)
    python scripts/agent_live.py approve 12      # answer question 12 with YES
    python scripts/agent_live.py reject 12       # answer question 12 with NO
On the server:
    ~/tradex/deploy/tradex.sh agent-status
    ~/tradex/deploy/tradex.sh agent-plan
    ~/tradex/deploy/tradex.sh agent-approve 12
    ~/tradex/deploy/tradex.sh agent-reject 12
"""

import argparse
import sys

import _bootstrap  # noqa: F401

from app.agent import live as AG
from app.core.config import get_settings
from app.db.session import get_sessionmaker
from app.ema921.loader import ist_today
from app.ema921.paper import utc_now


def main() -> int:
    p = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawTextHelpFormatter)
    p.add_argument("command", choices=["status", "plan", "approve", "reject"])
    p.add_argument("question", nargs="?", type=int, help="question number (approve / reject)")
    p.add_argument("--month", help="YYYY-MM for plan (default this month)")
    p.add_argument("--no-load", action="store_true", help="plan from stored data only (no Groww)")
    a = p.parse_args()
    with get_sessionmaker()() as session:
        if a.command == "status":
            print(AG.status_text(session, ist_today()))
            return 0
        if a.command in ("approve", "reject"):
            if a.question is None:
                p.error("give the question number, e.g. agent-approve 12")
            print(AG.answer(session, a.question, a.command == "approve", utc_now()))
            print("\n" + AG.status_text(session, ist_today()))
            return 0
        client = None
        if not a.no_load:
            from agent_load import connect

            from app.providers.groww import GrowwProvider
            provider = GrowwProvider(get_settings())
            if not connect(provider):
                print("Groww login failed: run again later, or add --no-load to plan from stored data.")
                return 1
            client = provider.client()
        month = a.month or f"{ist_today():%Y-%m}"
        plan = AG.make_plan(session, client, month, utc_now(), fetch_cap=None, log_fn=print)
        print(f"\nPlan #{plan.id} for {month}: {plan.status}\n")
        print(AG.status_text(session, ist_today()))
    return 0


if __name__ == "__main__":
    sys.exit(main())
