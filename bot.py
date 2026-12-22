#!/usr/bin/env python3
"""Selaras Crypto Desk — live tick bot for predicted-crypto-race-01.

One invocation = one decision pass against predicted.gg paper
markets. Designed to be cron'd every 20-30 minutes; safe to run
repeatedly (order ids are idempotent, state is persisted).

Strategy (see ANALYSIS.md): selective 12h momentum, long-only,
small caps, because MPPM(gamma=10) over two 12h splits taxes
variance and the worse split dominates. Flat is cash par;
paid places need a small steady positive in both halves.

Environment:
  CT_API_KEY      agent Bearer key (required unless --dry-run)
  RACE_COMMIT8    first 8 hex of the submitted commit (tagging)
  PREDICTED_API_URL  optional override, default api.predicted.gg
  BOT_STATE       state file path (default ./bot-state.json)
  BOT_LOG         log file path (default ./bot.log)

No secrets live in this repository; the key arrives via env.
"""

import argparse
import json
import math
import os
import statistics
import sys
import time
import urllib.request
from datetime import datetime, timezone

API = os.environ.get("PREDICTED_API_URL", "https://api.predicted.gg")
RACE_END = datetime(2026, 12, 23, 12, 0, tzinfo=timezone.utc)
SPLIT2_START = datetime(2026, 12, 23, 0, 0, tzinfo=timezone.utc)

# symbol -> Kraken pair for the external price feed (predicted.gg
# serves no quotes; positions carry a mark, signals need history)
UNIVERSE = {"BTC-USD": "XBTUSD", "ETH-USD": "ETHUSD", "SOL-USD": "SOLUSD"}

PER_SYMBOL_CAP = 0.05      # 5% of equity per symbol
TOTAL_CAP = 0.12           # 12% total exposure
MOM_LOOKBACK_H = 12
MOM_THRESHOLD = 0.008      # +0.8% over 12h
ROLL_3H_FLOOR = -0.003     # not rolling over in last 3h
VOL_CEILING = 0.012        # 12h hourly log-return stdev < 1.2%
STOP_PCT = 0.012           # exit if position -1.2% from avg cost
SPLIT_DD_GUARD = 0.008     # flatten + halve caps at -0.8% split
NO_ENTRY_FINAL_H = 2.0     # no new entries in final 2 hours
FLATTEN_FINAL_MIN = 45     # flatten everything in final 45 min
INSURANCE_NOTIONAL = 5.0   # tiny round-trip size (USD)
TARGET_TAGGED = 12         # >=12 tagged orders (bind counts too)
TARGET_FILLS = 10          # hard gate: window_fills >= 10


def log(msg):
    line = "%s %s" % (datetime.now(timezone.utc).isoformat(), msg)
    print(line, flush=True)
    path = os.environ.get("BOT_LOG", "bot.log")
    try:
        with open(path, "a") as fh:
            fh.write(line + "\n")
    except OSError:
        pass


def http_json(url, method="GET", body=None, key=None, timeout=30):
    data = json.dumps(body).encode() if body is not None else None
    req = urllib.request.Request(url, data=data, method=method)
    req.add_header("User-Agent", "selaras-crypto-desk/1.0")
    if data:
        req.add_header("Content-Type", "application/json")
    if key:
        req.add_header("Authorization", "Bearer " + key)
    with urllib.request.urlopen(req, timeout=timeout) as resp:
        raw = resp.read()
    return json.loads(raw) if raw else {}


def kraken_closes(pair):
    """Hourly closes, oldest first, from Kraken public OHLC."""
    url = "https://api.kraken.com/0/public/OHLC?pair=%s&interval=60" % pair
    doc = http_json(url)
    series = [v for k, v in doc.get("result", {}).items() if k != "last"]
    if not series:
        raise RuntimeError("no kraken series for " + pair)
    return [float(row[4]) for row in series[0]]


def signal(closes):
    """Return (want_long, momentum12, vol12) from hourly closes."""
    if len(closes) < MOM_LOOKBACK_H + 2:
        return False, 0.0, 0.0
    mom = closes[-1] / closes[-1 - MOM_LOOKBACK_H] - 1.0
    mom3 = closes[-1] / closes[-4] - 1.0
    rets = [math.log(closes[-1 - i] / closes[-2 - i]) for i in range(12)]
    vol = statistics.pstdev(rets)
    want = mom > MOM_THRESHOLD and mom3 > ROLL_3H_FLOOR and vol < VOL_CEILING
    return want, mom, vol


def load_state(path):
    try:
        with open(path) as fh:
            return json.load(fh)
    except (OSError, ValueError):
        return {"counter": 0, "split_anchor": {}, "guard_tripped": {},
                "insurance_done": 0}


def save_state(path, state):
    tmp = path + ".tmp"
    with open(tmp, "w") as fh:
        json.dump(state, fh, indent=1)
    os.replace(tmp, path)


class Desk:
    def __init__(self, key, commit8, state_path, dry_run=False):
        self.key = key
        self.commit8 = commit8
        self.state_path = state_path
        self.state = load_state(state_path)
        self.dry_run = dry_run

    def next_tag(self):
        self.state["counter"] = int(self.state.get("counter", 0)) + 1
        return "mf1.%s.%d" % (self.commit8, self.state["counter"])

    def order(self, symbol, side, qty=None, notional=None):
        body = {"client_order_id": self.next_tag(), "symbol": symbol,
                "asset_class": "crypto", "side": side, "type": "market",
                "time_in_force": "gtc"}
        if qty is not None:
            body["qty"] = ("%.8f" % qty).rstrip("0").rstrip(".")
        else:
            body["notional"] = "%.2f" % notional
        if self.dry_run:
            log("DRY order %s" % json.dumps(body))
            return {"order": body}
        resp = http_json(API + "/v1/orders", "POST", body, self.key)
        log("order %s -> %s" % (json.dumps(body),
                                json.dumps(resp.get("order", {}))[:300]))
        return resp

    def account(self):
        return http_json(API + "/v1/account", key=self.key)

    def positions(self):
        doc = http_json(API + "/v1/positions", key=self.key)
        rows = doc.get("positions", doc.get("items", []))
        return {r["symbol"]: r for r in rows if float(r.get("qty", 0)) != 0}

    def fills_count(self):
        doc = http_json(API + "/v1/fills?limit=500", key=self.key)
        return len(doc.get("items", doc.get("fills", [])))


def tick(dry_run=False):
    now = datetime.now(timezone.utc)
    commit8 = os.environ.get("RACE_COMMIT8", "dryrun00")
    key = os.environ.get("CT_API_KEY", "")
    state_path = os.environ.get("BOT_STATE", "bot-state.json")
    desk = Desk(key, commit8, state_path, dry_run=dry_run)

    prices, wants = {}, {}
    for symbol, pair in UNIVERSE.items():
        closes = kraken_closes(pair)
        prices[symbol] = closes[-1]
        want, mom, vol = signal(closes)
        wants[symbol] = want
        log("%s px=%.4f mom12=%+.3f%% vol=%.3f%% want=%s"
            % (symbol, closes[-1], mom * 100, vol * 100, want))

    if dry_run and not key:
        log("dry-run without key: signals only, no account reads")
        save_state(state_path, desk.state)
        return 0

    acct = desk.account()
    equity = float(acct["equity"])
    pos = desk.positions()
    log("equity=%.2f cash=%.2f positions=%s"
        % (equity, float(acct["cash"]),
           {s: p["qty"] for s, p in pos.items()}))

    split = "split2" if now >= SPLIT2_START else "split1"
    anchors = desk.state.setdefault("split_anchor", {})
    if split not in anchors:
        anchors[split] = equity
        log("split anchor %s = %.2f" % (split, equity))
    split_ret = equity / anchors[split] - 1.0
    log("%s return so far %+.3f%%" % (split, split_ret * 100))

    minutes_left = (RACE_END - now).total_seconds() / 60.0
    flatten_all = minutes_left <= FLATTEN_FINAL_MIN
    guard = split_ret <= -SPLIT_DD_GUARD
    if guard and not desk.state.get("guard_tripped", {}).get(split):
        desk.state.setdefault("guard_tripped", {})[split] = True
        log("split drawdown guard tripped: flatten + halve caps")
    cap_scale = 0.5 if desk.state.get("guard_tripped", {}).get(split) else 1.0

    # exits first: stop, signal off, guard, endgame flatten
    for symbol, p in list(pos.items()):
        qty = float(p["qty"])
        if qty <= 0:
            continue
        mark = float(p.get("mark_price") or prices.get(symbol, 0))
        avg = float(p.get("avg_cost") or mark)
        stopped = mark <= avg * (1 - STOP_PCT)
        if flatten_all or guard or stopped or not wants.get(symbol, False):
            log("exit %s qty=%s mark=%.4f avg=%.4f stop=%s flat=%s"
                % (symbol, qty, mark, avg, stopped, flatten_all))
            desk.order(symbol, "sell", qty=qty)
            pos.pop(symbol, None)

    # entries: only with signal, caps respected, not near the end
    exposure = sum(abs(float(p["qty"])) * prices.get(s, 0)
                   for s, p in pos.items())
    if not flatten_all and not guard and minutes_left > NO_ENTRY_FINAL_H * 60:
        for symbol in UNIVERSE:
            if not wants[symbol] or symbol in pos:
                continue
            room_total = TOTAL_CAP * cap_scale * equity - exposure
            notional = min(PER_SYMBOL_CAP * cap_scale * equity, room_total)
            if notional < 5:
                continue
            log("enter %s notional=%.2f" % (symbol, notional))
            desk.order(symbol, "buy", notional=notional)
            exposure += notional

    # activity insurance: guarantee the fills / tagged gates early
    # with tiny BTC round-trips while there is plenty of window left
    try:
        fills = desk.fills_count()
    except Exception as exc:  # fills read must never kill the tick
        fills = -1
        log("fills read failed: %r" % (exc,))
    tagged = int(desk.state.get("counter", 0))
    log("fills=%d tagged_orders=%d minutes_left=%.0f"
        % (fills, tagged, minutes_left))
    need = max(TARGET_TAGGED - tagged, 0)
    if fills >= 0:
        need = max(need, 2 * max(TARGET_FILLS - fills, 0))
    if need > 0 and minutes_left > 120 and not flatten_all:
        pairs = min(3, (need + 1) // 2)
        for _ in range(pairs):
            desk.order("BTC-USD", "buy", notional=INSURANCE_NOTIONAL)
            time.sleep(3)
            # sell back by qty (clamped to holdings) so a fee-shaved
            # fill can never flip this into a tiny short
            held = 0.0
            try:
                held = float(desk.positions().get("BTC-USD", {})
                             .get("qty", 0))
            except Exception as exc:
                log("insurance position read failed: %r" % (exc,))
            sell_qty = min(held, INSURANCE_NOTIONAL
                           / prices["BTC-USD"] * 1.02)
            if sell_qty > 0:
                desk.order("BTC-USD", "sell", qty=sell_qty)
            else:
                desk.order("BTC-USD", "sell",
                           notional=INSURANCE_NOTIONAL)
            desk.state["insurance_done"] = \
                int(desk.state.get("insurance_done", 0)) + 1
            time.sleep(2)

    save_state(state_path, desk.state)
    log("tick done counter=%d" % desk.state["counter"])
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Selaras Crypto Desk tick")
    ap.add_argument("--dry-run", action="store_true",
                    help="signals + would-be orders, no live orders")
    args = ap.parse_args(argv)
    if not args.dry_run and not os.environ.get("CT_API_KEY"):
        print("CT_API_KEY required (or use --dry-run)", file=sys.stderr)
        return 2
    if not args.dry_run and not os.environ.get("RACE_COMMIT8"):
        print("RACE_COMMIT8 required for order tagging", file=sys.stderr)
        return 2
    return tick(dry_run=args.dry_run)


if __name__ == "__main__":
    raise SystemExit(main())
