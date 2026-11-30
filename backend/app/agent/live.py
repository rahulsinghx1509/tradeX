"""AD-1.1: the self-fixing PAPER agent, run inside the `signals` service every minute.

What it does (RK 2026-11-30: "agentic ... ask and take decision and then execute, if strategy is
failing change it"; "paper for now"). Every decision comes from AD-1.0's fixed rules, never from
an AI model, and every one is written to the journal (table agent_events) in plain words.

1. PLAN (once a month, 08:00-09:10 IST on the first trading day without a plan, or
   `tradex.sh agent-plan`): fetch the option candles the last 6 months' signals need, score every
   intraday candidate on those 6 months after costs (AD-1.0 rules), keep the best 3 (different
   entry types) plus 5 reserves.
2. ASK: the plan stays PENDING and a QUESTION is written. Nothing is traded until RK runs
   `tradex.sh agent-approve <number>` (or `agent-reject`). No answer = NO TRADE (safe).
3. WATCH + ACT (09:16-15:15): each minute, on closed NIFTY 1-minute candles only, check the
   day's condition (the day before's ADX / VIX, plus the live trend/flat check) and each active
   pick's signal. A signal opens a numbered PAPER trade (signal_trades, trade ID YYYYMMDD-NN,
   strategy "AD-1.1"); its stop / target / trailing stop / time exit closes it, priced at the
   option's 1-minute open, with AD-1.0's slippage and charges.
4. SELF-FIX: after each closed trade, if that pick is FAILING (AD-1.1 rule in agent/__init__.py)
   it is paused and the best reserve of another entry type replaces it (automatic, journalled).
5. KILL SWITCH: realised AD-1.1 drawdown >= ₹15,000 = NO TRADE and a QUESTION "resume?"; it
   waits for `agent-approve`. Day loss ₹3,000 / week ₹6,000 = no new trades that day / week.
6. EXPLAIN: plan, switches, questions and trades are in the 15:05 day report and in
   `tradex.sh agent-status`.

PAPER ONLY: nothing here places, modifies or cancels an order. Swing picks (overnight / weekend
/ weekly) are not traded live yet: they are priced on day closes, which the live loop does not
have before 15:30.
"""

from __future__ import annotations

import logging
from dataclasses import dataclass
from datetime import date, datetime, time, timedelta
from typing import Any

import numpy as np
import pandas as pd
from sqlalchemy import select
from sqlalchemy.orm import Session

from app import agent as A
from app.agent import data as D
from app.agent import intraday as I
from app.agent import regime as R
from app.agent import walkforward as W
from app.agent.report import describe
from app.core.market_time import IST, is_trading_day
from app.db.models import AgentEvent, AgentPlan, SignalTrade
from app.ema921 import costs as C
from app.ema921 import store as S
from app.ema921.engine import pick_expiry

log = logging.getLogger(__name__)

STRATEGY = "AD-1.1"
PAPER = "🧪 PAPER"
PLAN_FROM, PLAN_UNTIL = time(8, 0), time(9, 10)
PLAN_RETRY = timedelta(minutes=30)
MAX_PLAN_FETCH = 800  # option contract-days fetched by the automatic monthly plan (resumes next try)
TRADE_FROM = time(9, 16)
STOP_AT = time(15, 5)
LATE_MINUTES = 2  # a signal seen later than this (e.g. after a restart) is not chased


@dataclass
class AgentState:
    day: date | None = None
    plan_tried: datetime | None = None
    options: Any = None


# ----------------------------------------------------------------------------- journal
def note(session: Session, now: datetime, kind: str, text: str, action: str | None = None,
         plan_id: int | None = None) -> AgentEvent:
    ev = AgentEvent(at=now, kind=kind, text=text[:500], action=action, plan_id=plan_id,
                    answer="OPEN" if kind == "QUESTION" else None)
    session.add(ev)
    session.flush()
    log.info("AD-1.1 %s: %s", kind, text)
    return ev


def _key(p: dict) -> str:
    return f"{p['base']}@{p['regime']}"


def _words(p: dict) -> str:
    return describe(p["base"], p["regime"])


def _month(d: date) -> str:
    return f"{d:%Y-%m}"


def latest_plan(session: Session, month: str) -> AgentPlan | None:
    return session.scalar(select(AgentPlan).where(AgentPlan.month == month)
                          .order_by(AgentPlan.id.desc()).limit(1))


def approved_plan(session: Session, month: str) -> AgentPlan | None:
    p = latest_plan(session, month)
    return p if p is not None and p.status == "APPROVED" else None


# ----------------------------------------------------------------------------- plan
def train_window(month: str) -> tuple[date, date]:
    m = pd.Period(month, "M")
    return (m - A.TRAIN_MONTHS).start_time.date(), (m.start_time - timedelta(days=1)).date()


def build_picks(trades: pd.DataFrame, info: dict) -> dict:
    """Picks and reserves from a frame of intraday base trades (the training months)."""
    if trades.empty:
        return {"active": [], "reserves": [], "paused": []}
    t = W.add_regimes(trades, info)
    stats = W.train_stats(t, "net")
    picks = W.select(stats, ("I",))
    return {"active": picks, "reserves": W.reserves(stats, picks), "paused": []}


def make_plan(session: Session, client: Any, month: str, now: datetime,
              fetch_cap: int | None = MAX_PLAN_FETCH, log_fn=log.info) -> AgentPlan:
    """Build this month's plan (PENDING) and ask RK to approve it."""
    start, end = train_window(month)
    if client is not None:
        from app.agent import loader as AL
        from app.ema921 import loader as L
        rep = L.LoadReport()
        L.load_spot(session, client, start, end, rep, log_fn, A.SYMBOL)
        L.load_expiries(session, client, start, end, rep, log_fn, A.SYMBOL)
        legs = AL.legs_to_fetch(session, start, end)
        if fetch_cap is not None:
            done = S.done_set(session, f"NSE-{A.SYMBOL}-")
            data = S.DbOptionData(session, A.SYMBOL)
            missing = [x for x in legs if (data.contract(x[1], x[2], x[3]), x[0]) not in done]
            legs = missing[:fetch_cap]
        L.fetch_legs(session, client, legs, rep, A.SYMBOL, "AD-1.1 plan legs", log_fn)
        session.commit()
    skipped: dict[str, int] = {}
    trades, _ = D.intraday_trades(session, start, end, skipped, log_fn)
    daily, vix = D.daily(session)
    info = R.labels(daily, vix, sorted(set(trades["entry_day"]))) if not trades.empty else {}
    picks = build_picks(trades, info)
    picks["trained"] = f"{start} to {end}"
    for old in session.scalars(select(AgentPlan).where(AgentPlan.month == month,
                                                       AgentPlan.status == "PENDING")):
        old.status = "REPLACED"
    plan = AgentPlan(month=month, status="PENDING", picks=picks, created_at=now,
                     note=f"trained on {start} to {end}, {len(trades)} base trades")
    session.add(plan)
    session.flush()
    if not picks["active"]:
        plan.status, plan.decided_at = "APPROVED", now
        note(session, now, "PLAN", f"Plan #{plan.id} for {month}: no strategy passed its checks on "
             f"{start} to {end} after costs. NO TRADE this month.", plan_id=plan.id)
        session.commit()
        return plan
    lines = "; ".join(f"{i + 1}) {_words(p)} (6 months: {p['train_n']} trades, net "
                      f"₹{p['train_net']:,.0f}, PF {p['train_pf']:.2f})"
                      for i, p in enumerate(picks["active"]))
    note(session, now, "PLAN", f"Plan #{plan.id} for {month}: {lines}. "
         f"{len(picks['reserves'])} reserves ready.", plan_id=plan.id)
    q = note(session, now, "QUESTION", f"Approve plan #{plan.id} for {month} (PAPER trades)?",
             action="APPROVE_PLAN", plan_id=plan.id)
    q.text = (f"Q{q.id}: Approve plan #{plan.id} for {month} (PAPER trades)? Reply on the server: "
              f"~/tradex/deploy/tradex.sh agent-approve {q.id}  (or agent-reject {q.id})")
    session.commit()
    return plan


def answer(session: Session, qid: int, yes: bool, now: datetime) -> str:
    q = session.get(AgentEvent, qid)
    if q is None or q.kind != "QUESTION":
        return f"No question number {qid}. Run ~/tradex/deploy/tradex.sh agent-status to see them."
    if q.answer != "OPEN":
        return f"Question {qid} was already answered: {q.answer}."
    q.answer = "APPROVED" if yes else "REJECTED"
    msg = f"RK {'approved' if yes else 'rejected'} Q{qid}"
    if q.action == "APPROVE_PLAN" and q.plan_id:
        plan = session.get(AgentPlan, q.plan_id)
        if plan is not None and plan.status == "PENDING":
            plan.status, plan.decided_at = ("APPROVED" if yes else "REJECTED"), now
            msg += f": plan #{plan.id} {plan.status.lower()}" + (
                "" if yes else ". NO TRADE this month unless a new plan is made (agent-plan).")
        else:
            msg += " (that plan was replaced; nothing changed)"
    elif q.action == "RESUME":
        msg += ": trading resumes" if yes else ": stays stopped (NO TRADE)"
    note(session, now, "ANSWER", msg + ".")
    session.commit()
    return msg + "."


def open_questions(session: Session) -> list[AgentEvent]:
    return list(session.scalars(select(AgentEvent).where(AgentEvent.kind == "QUESTION",
                                                         AgentEvent.answer == "OPEN")
                                .order_by(AgentEvent.id)))


# ----------------------------------------------------------------------------- trades
def _rows(session: Session, since: date | None = None) -> list[SignalTrade]:
    q = select(SignalTrade).where(SignalTrade.strategy == STRATEGY)
    if since is not None:
        q = q.where(SignalTrade.trade_date >= since)
    return list(session.scalars(q.order_by(SignalTrade.id)))


def _meta(r: SignalTrade) -> dict:
    """pick=<key>;legs=CE:22000:1,CE:22100:-1;e=<minute> (stored in exit_plan)."""
    out = {}
    for part in (r.exit_plan or "").split(";"):
        if "=" in part:
            k, v = part.split("=", 1)
            out[k.strip()] = v.strip()
    return out


def _legs(text: str) -> list[tuple[str, float, int]]:
    out = []
    for leg in text.split(","):
        kind, strike, side = leg.split(":")
        out.append((kind, float(strike), int(side)))
    return out


def _resume_time(session: Session) -> datetime | None:
    return session.scalar(select(AgentEvent.at).where(
        AgentEvent.kind == "QUESTION", AgentEvent.action == "RESUME",
        AgentEvent.answer == "APPROVED").order_by(AgentEvent.id.desc()).limit(1))


def _aware(t):
    ts = pd.Timestamp(t)
    return ts.tz_localize("UTC") if ts.tzinfo is None else ts


def drawdown(session: Session) -> float:
    since = _resume_time(session)
    nets = [float(r.net_pnl) for r in _rows(session) if r.net_pnl is not None
            and (since is None or _aware(r.closed_at or r.exit_time) > _aware(since))]
    if not nets:
        return 0.0
    eq = np.cumsum(nets)
    return float((np.maximum.accumulate(np.concatenate([[0.0], eq]))[1:] - eq).max())


def killed(session: Session) -> bool:
    return any(q.action == "RESUME" for q in open_questions(session))


def pick_results(session: Session, key: str, since: datetime | None) -> list[float]:
    out = []
    for r in _rows(session):
        if r.net_pnl is None or _meta(r).get("pick") != key:
            continue
        if since is not None and _aware(r.created_at) < _aware(since):
            continue
        out.append(float(r.net_pnl))
    return out


def self_fix(session: Session, plan: AgentPlan, key: str, now: datetime) -> str | None:
    """Pause a failing pick and swap in the best reserve of another entry type."""
    picks = dict(plan.picks)
    active = list(picks.get("active", []))
    p = next((x for x in active if _key(x) == key), None)
    if p is None or not W.failing(pick_results(session, key, plan.decided_at)):
        return None
    active.remove(p)
    paused = list(picks.get("paused", [])) + [p]
    fams = {x["family"] for x in active + paused}  # never the failing entry type again this month
    reserves = list(picks.get("reserves", []))
    new = next((x for x in reserves if x["family"] not in fams), None)
    nets = pick_results(session, key, plan.decided_at)
    why = f"{len(nets)} trades since picked, net ₹{sum(nets):,.0f}"
    if new is not None:
        reserves.remove(new)
        active.append(new)
        text = f"Paused '{_words(p)}' ({why}). Switched to '{_words(new)}'."
    else:
        text = f"Paused '{_words(p)}' ({why}). No tested reserve left: that slot stays empty."
    picks.update(active=active, paused=paused, reserves=reserves)
    plan.picks = picks  # reassign so the JSON change is saved
    note(session, now, "SWITCH", text, plan_id=plan.id)
    return text


def _ts(day: date, minute: int) -> datetime:
    return I._ts(day, minute).tz_convert("UTC").to_pydatetime()


def _fill(price: float, buying: bool) -> float:
    return (C.buy_fill if buying else C.sell_fill)(price, A.SLIP_PCT, A.SLIP_PTS)


class LivePanel:
    """Today's option opens by minute, fetched through the signals service's LiveOptions."""

    def __init__(self, options: Any, day: date, expiry: date):
        self.options, self.day, self.expiry = options, day, expiry
        self.symbols: dict[tuple[str, float], str | None] = {}

    def symbol(self, kind: str, strike: float) -> str | None:
        k = (kind, float(strike))
        if k not in self.symbols:
            self.symbols[k] = self.options.contract(self.expiry, float(strike), kind)
        return self.symbols[k]

    def __call__(self, kind: str, strike: float) -> np.ndarray | None:
        sym = self.symbol(kind, strike)
        if sym is None:
            return None
        df = self.options.minutes(sym, self.day)
        if df is None or df.empty:
            return None
        arr = np.full(I.N_MIN, np.nan)
        ist = pd.to_datetime(df["time"], utc=True).dt.tz_convert(IST)
        idx = (ist.dt.hour * 60 + ist.dt.minute - (9 * 60 + 15)).to_numpy()
        ok = (idx >= 0) & (idx < I.N_MIN)
        arr[idx[ok]] = df["open"].to_numpy(dtype=float)[ok]
        return arr


def entry_message(r: SignalTrade, words: str) -> str:
    m = _meta(r)
    legs = ", ".join(f"{'BUY' if s > 0 else 'SELL'} NIFTY {k:g} {t}" for t, k, s in _legs(m["legs"]))
    arrow = "▲ LONG" if r.direction > 0 else "▼ SHORT"
    return "\n".join([
        f"{PAPER} · Trade #{r.trade_no} · ENTRY · AD-1.1 agent",
        f"{I._ts(r.trade_date, int(m['e'])):%H:%M} IST · {arrow} NIFTY at {float(r.nifty_entry):,.2f}",
        f"Strategy: {words}",
        f"Action: {legs} · expiry {r.expiry_date:%d %b %Y} · 1 lot = {r.lot_size}",
        f"First leg price ₹{float(r.entry_price):g} (1-min open)",
        "I'll send the EXIT with the same trade number.",
        "Paper trade only. No order was placed."])


def exit_message(r: SignalTrade) -> str:
    return "\n".join([
        f"{PAPER} · Trade #{r.trade_no} · EXIT · AD-1.1 agent",
        f"{pd.Timestamp(_aware(r.exit_time)).tz_convert(IST):%H:%M} IST · reason: {r.exit_reason}",
        f"P&L: gross ₹{float(r.gross_pnl):,.0f} · costs ₹{float(r.charges):,.0f} · "
        f"net ₹{float(r.net_pnl):,.0f}",
        "Paper trade only. No order was placed."])


def _parse(key: str) -> tuple[str, float, str, int | None, str, str]:
    base, regime = key.split("@")
    _, entry, stop, exit_mode, te, structure = base.split("|")
    return entry, float(stop.rstrip("%")) / 100, exit_mode, (60 if te == "60m" else None), structure, regime


def _week(d: date) -> tuple[int, int]:
    y, w, _ = d.isocalendar()
    return y, w


def step(session: Session, client: Any, notifier: Any, state: AgentState, now: datetime,
         options: Any = None) -> str:
    """One minute of the agent. Returns a short status for the log."""
    ist = now.astimezone(IST)
    today, t = ist.date(), ist.time()
    if not is_trading_day(today):
        return "AD-1.1: closed"
    if state.day != today:
        state.day, state.options = today, None
    month = _month(today)
    if latest_plan(session, month) is None:
        if t < PLAN_FROM or t >= STOP_AT:
            return "AD-1.1: waiting to plan"
        if state.plan_tried is None or now - state.plan_tried >= PLAN_RETRY:
            state.plan_tried = now
            cap = MAX_PLAN_FETCH if t < PLAN_UNTIL else 100  # never hold up market hours long
            try:
                plan = make_plan(session, client, month, now, cap)
            except Exception:
                session.rollback()
                log.exception("AD-1.1 plan failed; retrying in 30 minutes")
                return "AD-1.1: plan failed"
            q = open_questions(session)
            notifier.send(f"{PAPER} · AD-1.1 agent · new plan #{plan.id} for {month}.\n"
                          + "\n".join(_words(p) for p in plan.picks.get("active", []))
                          + ("\n" + q[-1].text if q else ""))
            return f"AD-1.1: plan #{plan.id} made ({plan.status})"
        return "AD-1.1: plan retry later"
    if t < TRADE_FROM or t >= STOP_AT:
        return "AD-1.1: outside trading minutes"
    plan = approved_plan(session, month)
    if plan is None:
        return "AD-1.1: NO TRADE (plan waiting for RK's approval)"
    if killed(session):
        return "AD-1.1: NO TRADE (kill switch, waiting for RK)"
    m = (ist.hour * 60 + ist.minute) - (9 * 60 + 15)  # minutes before this one have closed
    spot = S.load_spot(session, today, today, 10, A.SYMBOL)
    sd = next((s for s in I.spot_days(spot, live_day=today, live_upto=m) if s.day == today), None)
    if sd is None:
        return "AD-1.1: NO TRADE (NIFTY 1-minute data has a gap today)"
    daily, vix = D.daily(session)
    info = R.labels(daily, vix, [today])[today]
    if not info.ok:
        return "AD-1.1: NO TRADE (yesterday's ADX / VIX missing)"
    opts = options or state.options
    if opts is None:
        from app.ema921.paper import LiveOptions
        opts = state.options = LiveOptions(session, client, today)
    opts.as_of = pd.Timestamp(ist.replace(second=0, microsecond=0))
    expiry = pick_expiry(today, opts.expiries(), True)
    if expiry is None:
        return "AD-1.1: NO TRADE (no expiry listed)"
    panel = LivePanel(opts, today, expiry)
    rows_today = [r for r in _rows(session, today) if r.trade_date == today]
    out = []
    for r in [x for x in rows_today if x.status == "OPEN"]:
        msg = _maybe_close(session, r, sd, panel, m, now, plan, notifier)
        if msg:
            out.append(msg)
    session.commit()
    if any(r.status == "OPEN" for r in rows_today) or killed(session):
        return "AD-1.1: " + ("; ".join(out) or "position open")
    if len(rows_today) >= A.MAX_INTRADAY_DAY:
        return "AD-1.1: 2 trades already today"
    nets = [float(r.net_pnl) for r in _rows(session, today - timedelta(days=7)) if r.net_pnl is not None
            and _week(r.trade_date) == _week(today)]
    day_net = sum(float(r.net_pnl) for r in rows_today if r.net_pnl is not None)
    if day_net <= -A.DAY_LOSS or sum(nets) <= -A.WEEK_LOSS:
        return "AD-1.1: NO TRADE (day or week loss limit)"
    traded = {_meta(r).get("pick") for r in rows_today}
    for rank, p in enumerate(plan.picks.get("active", [])):
        key = _key(p)
        if key in traded:
            continue
        opened = _maybe_open(session, key, rank, sd, info, panel, m, expiry, now, notifier, p)
        if opened:
            out.append(opened)
            break
    session.commit()
    return "AD-1.1: " + ("; ".join(out) or "watching")


def _maybe_open(session, key, rank, sd, info, panel, m, expiry, now, notifier, p) -> str | None:
    entry, stop, exit_mode, te, structure, regime = _parse(key)
    sig = I.signal(entry, sd, info)
    if sig is None:
        return None
    e, direction = sig
    if e > m or m - e > LATE_MINUTES or e >= I.EOD:
        return None
    if not info.matches(regime):
        return None
    live = I.live_state(sd, e)
    if (regime == "LIVE_TREND" and live != "T") or (regime == "LIVE_FLAT" and live != "F"):
        return None
    if structure in A.SELLING and info.vj:
        return None
    # NIFTY's open of the fill minute is only stored once that minute closes: until then the
    # last close (one second earlier) picks the strikes
    ref = float(sd.o[e]) if np.isfinite(sd.o[e]) else float(sd.c[e - 1])
    legs = I.legs_for(structure, direction, ref)
    prices = []
    for kind, strike, _ in legs:
        got = I._price_from(panel(kind, strike), e, min(m, e + A.PRICE_GRACE))
        if got is None:
            return None  # no price yet: look again next minute (never guessed)
        prices.append(got[1])
    kind, strike, side = legs[0]
    from app.live.engine import next_trade_no
    r = SignalTrade(
        strategy=STRATEGY, trade_date=sd.day, mode=f"P{rank + 1}", signal_time=_ts(sd.day, e),
        direction=direction, side="BUY" if side > 0 else "SELL", option_type=kind, strike=strike,
        expiry_date=expiry, groww_symbol=(panel.symbol(kind, strike) or "")[:64], lot_size=A.LOT,
        entry_time=_ts(sd.day, e), entry_price=prices[0], entry_fill=_fill(prices[0], side > 0),
        nifty_entry=ref, status="OPEN", stale_exit=False, created_at=now,
        exit_plan=(f"pick={key};legs=" + ",".join(f"{k}:{s:g}:{sd_}" for k, s, sd_ in legs)
                   + f";e={e}")[:300])
    r.trade_no = next_trade_no(session, sd.day)
    session.add(r)
    session.flush()
    notifier.send(entry_message(r, _words(p)))
    return f"opened #{r.trade_no} ({entry} {structure})"


def _maybe_close(session, r, sd, panel, m, now, plan, notifier) -> str | None:
    meta = _meta(r)
    key = meta.get("pick", "")
    entry, stop, exit_mode, te, structure, regime = _parse(key)
    e = int(meta["e"])
    x, why = I.exit_minute(sd, e, r.direction, stop, exit_mode, te)
    if x > m:
        return None
    p = I.price_trade(_legs(meta["legs"]), panel, e, x, sd.day, (1.0,))
    if p is None:
        return None  # no option price for the exit minute yet; next minute
    r.exit_time, r.exit_reason = _ts(sd.day, x), why
    r.nifty_exit = float(sd.o[x]) if np.isfinite(sd.o[x]) else None
    r.gross_pnl, r.net_pnl = round(p["gross"], 2), round(p[1.0], 2)
    r.charges = round(p["gross"] - p[1.0], 2)
    r.status, r.closed_at = "CLOSED", now
    session.flush()
    notifier.send(exit_message(r))
    msg = f"closed #{r.trade_no} net ₹{r.net_pnl:,.0f}"
    fix = self_fix(session, plan, key, now)
    if fix:
        notifier.send(f"{PAPER} · AD-1.1 agent · self-fix: {fix}")
        msg += "; self-fix"
    if drawdown(session) >= A.KILL_DD and not killed(session):
        q = note(session, now, "QUESTION", "kill switch", action="RESUME", plan_id=plan.id)
        q.text = (f"Q{q.id}: Kill switch: AD-1.1 PAPER drawdown reached ₹{A.KILL_DD:,.0f}. "
                  f"NO TRADE until you answer: ~/tradex/deploy/tradex.sh agent-approve {q.id} to "
                  f"resume (or agent-reject {q.id} to stay stopped)")
        note(session, now, "KILL", f"Kill switch on: drawdown ₹{drawdown(session):,.0f}.", plan_id=plan.id)
        notifier.send(f"{PAPER} · AD-1.1 agent · {q.text}")
        msg += "; KILL SWITCH"
    return msg


# ----------------------------------------------------------------------------- reports
def day_notes(session: Session, day: date) -> list[str]:
    """Lines for the 15:05 day report: today's decisions and any question waiting for RK."""
    lo = datetime.combine(day, time(0), tzinfo=IST)
    evs = list(session.scalars(select(AgentEvent).where(AgentEvent.at >= lo,
                                                        AgentEvent.at < lo + timedelta(days=1))
                               .order_by(AgentEvent.id)))
    plan = latest_plan(session, _month(day))
    lines = ["", "AD-1.1 agent:"]
    if plan is None:
        lines.append("No plan for this month yet.")
    else:
        lines.append(f"Plan #{plan.id} ({plan.status}): "
                     + ("; ".join(_words(p) for p in plan.picks.get("active", [])) or "NO TRADE"))
    lines += [f"{pd.Timestamp(_aware(e.at)).tz_convert(IST):%H:%M} {e.kind}: {e.text}" for e in evs
              if e.kind != "QUESTION"]
    lines += [f"WAITING FOR YOU: {q.text}" for q in open_questions(session)]
    return lines


def status_text(session: Session, today: date) -> str:
    month = _month(today)
    plan = latest_plan(session, month)
    out = [f"AD-1.1 self-fixing PAPER agent · {today:%d %b %Y}", ""]
    if plan is None:
        out.append(f"No plan for {month} yet (made automatically 08:00-09:10 on a trading day, or "
                   "run ~/tradex/deploy/tradex.sh agent-plan).")
    else:
        pk = plan.picks
        out.append(f"Plan #{plan.id} for {month}: {plan.status} ({plan.note or ''})")
        for title, rows in (("Active", pk.get("active", [])), ("Paused", pk.get("paused", [])),
                            ("Reserves", pk.get("reserves", []))):
            out.append(f"{title}:")
            out += [f"  - {_words(p)} (6 months: {p['train_n']} trades, ₹{p['train_net']:,.0f}, "
                    f"PF {p['train_pf']:.2f})" for p in rows] or ["  - none"]
    qs = open_questions(session)
    out += ["", "Questions waiting for you:"] + ([f"  {q.text}" for q in qs] or ["  none"])
    rows = [r for r in _rows(session, pd.Period(month, "M").start_time.date())]
    nets = [float(r.net_pnl) for r in rows if r.net_pnl is not None]
    out += ["", f"PAPER trades this month: {len(rows)} ({sum(r.status == 'OPEN' for r in rows)} open), "
            f"net ₹{sum(nets):,.0f}; drawdown since last resume ₹{drawdown(session):,.0f}"]
    evs = list(session.scalars(select(AgentEvent).order_by(AgentEvent.id.desc()).limit(15)))
    out += ["", "Last decisions:"] + [f"  {pd.Timestamp(_aware(e.at)).tz_convert(IST):%d %b %H:%M} "
                                       f"{e.kind}: {e.text}" for e in reversed(evs)]
    out.append("\nPaper trading only. No order is ever placed.")
    return "\n".join(out)
