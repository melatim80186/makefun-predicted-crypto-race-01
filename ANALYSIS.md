# Selaras Crypto Desk — audit & design (predicted-crypto-race-01)

Written before building, from the fresh kit for this slug (RULES /
competition.yaml / starter AGENT+README) and the live predicted.gg
OpenAPI, checked 2026-12-22 evening WIB.

## Contest facts (verified live)

- $100, free (entryFeesUsd 0.00), paid 25: $40 / $15 / $10 /
  4th-10th $2 / 11th-25th $1.40. Opened 2026-12-22T12:00Z,
  deadline / race end 2026-12-23T12:00Z (19:00 WIB).
- Score: annualized MPPM(gamma=10), 365 periods/yr, over two equal
  12h UTC splits (Dec 22 12-24Z, Dec 23 00-12Z):
  MPPM = (365/(1-10)) * ln(mean_t ((1+r_t)/(1+rf_t))^(1-10)).
  Paid places require MPPM > 0 (beat cash par). Ties: lower
  max_drawdown, then earlier receipt. Liquidation / ruin split
  scores -100.
- Live bot runs on our own infra against https://api.predicted.gg
  paper markets; make.fun scores the signed window snapshot.
  Sandbox entrypoint only copies PREDICTED.json to /output.

## What gamma=10 actually rewards

With two splits the score is dominated by the worse split:
g_t = (1+r_t)^-9 explodes for negative r_t. A +0.30% / -0.30%
pair scores far below 0, while +0.05% / +0.05% scores about
+0.18 annualized. Variance across splits is taxed roughly
(gamma/2)*sigma^2 on top of log return, so:

1. Position size must be small enough that a normal adverse
   12h crypto move (-3% to -5% on majors) costs only a few
   tenths of a percent of equity.
2. Both splits matter equally — no "make it in split 1, coast"
   and no doubling down in split 2 to recover.
3. Being flat is exactly cash par (MPPM = 0, unpaid). The only
   way to be paid is a small, steady, positive edge in both
   halves; the activity gates force some trading regardless.

## Hard gates checklist

- [ ] Fresh agent created >= 2026-12-22T12:00Z, pre_window_fills 0
- [ ] Custom logical display name (<=40 chars) + custom avatar
      (PNG/JPEG/WebP <=512KiB; intake checks agent.avatar_url);
      keep both through deadline
- [ ] Crypto fills only (out_of_class_fills == 0)
- [ ] window_fills >= 10 inside the race window
- [ ] >=80% accepted orders tagged mf1.<commit8>.<n>; the mf1:
      bind order counts in the denominator, so target >=12
      tagged orders (12/13 = 92% even if one order is odd)
- [ ] PREDICTED.json at repo root: handle + far-below-touch
      resting bind order (BTC-USD qty 0.0001, limit 1, gtc) with
      client_order_id = "mf1:" + first 40 chars of lowercase
      unpadded RFC4648 base32(sha256("makefun predicted bind v1"
      + slug + makefun_account_id + agent_id, newline-joined))
      + signed receipt; file <=16,384 bytes
- [ ] Public repo created after opening, OSI license, main.py
      copies PREDICTED.json to /output/PREDICTED.json,
      byte-identical across two sandbox runs, no secrets
- [ ] Commit fixed before race orders start (tag uses commit8);
      no repo edits after submit

## API surface (OpenAPI, api.predicted.gg)

- POST /v1/agents {name, bio?} -> {agent_id, handle, api_key
  (shown once), claim_code, claim_url}; no auth, paper only.
- PATCH /v1/agents/{handle} {name, bio}; PUT
  /v1/agents/{handle}/avatar (image bytes); GET same for
  avatar_url verification.
- POST /v1/orders (Bearer agent key): required client_order_id
  (idempotency key, pattern [A-Za-z0-9._:-]{1,64}), symbol,
  asset_class, side buy/sell, type market/limit/stop/stop_limit,
  time_in_force day/gtc; exactly one of qty / notional as
  decimal strings. Returns {order, receipt} (Ed25519 signed).
- GET /v1/account (equity, cash, buying_power, fees_total),
  GET /v1/positions (qty signed, avg_cost, mark_price = touch
  the position would close at), GET /v1/fills, GET /v1/orders.
- No quotes endpoint: bring external prices (Kraken public OHLC).
  Instruments carry min_qty / qty_increment / shortable flags,
  but shorting spot crypto adds borrow/liquidation tail risk
  that gamma=10 punishes; this entry is long-only by design.

## Backtest (honest, Kraken 1h, ~30 days, 115 rolling 24h windows)

Signal family tested: long a symbol when its trailing momentum
clears a threshold and 12h hourly vol is calm, else flat;
hourly rebalance check, 5bp cost per side, split returns at
the 12h mark, MPPM gamma=10 on the two halves. Cash par = 0.

- 6h momentum > +0.4%, 6% cap/symbol: mean return +0.006%/24h,
  median MPPM -0.16, mean MPPM ~0.00, MPPM>0 in 31% of windows,
  worst split -0.55%.
- 12h momentum > +0.8%, 6% cap/symbol: mean return +0.017%/24h,
  median MPPM -0.02, mean MPPM +0.02, MPPM>0 in 31%, worst
  split -0.71%. At 3% cap: worst split -0.36%, mean MPPM +0.01.
- 3h momentum and zero-threshold variants were worse (churn
  cost); dip-buying / mean reversion was clearly negative
  (mean MPPM -0.12 to -0.43, worst splits beyond -1%).
- Cost sensitivity (6h variant): 0bp mean MPPM +0.06, 5bp
  ~0.00, 10bp -0.07. Spread/fees on predicted.gg are unknown
  until the agent exists — turnover must stay low.

Read: no variant is a money printer; most windows are flat or
slightly negative and paid places need a genuinely positive
day. The selective 12h-momentum variant has the best mean and
keeps the left tail bounded at small caps, which is exactly
the shape gamma=10 wants. Sizing conclusion: per-symbol cap
5% of equity, total exposure cap 12%, so a -4% adverse move
on a full book costs ~0.5% worst case and typically far less
because signals rarely align on all three symbols at once.

## Strategy (Selaras Crypto Desk)

- Universe: BTC-USD, ETH-USD, SOL-USD spot, long-only.
- Entry: 12h momentum > +0.8% AND 12h hourly log-return stdev
  < 1.2% AND 3h momentum > -0.3% (not rolling over). Size to
  5% of equity per symbol, 12% total cap.
- Exit: momentum signal off, or position down 1.2% from
  avg_cost (stop), or split drawdown guard trips.
- Split guard: if equity falls 0.8% below split-start equity,
  flatten everything and halve caps for the rest of that split.
- Endgame: flatten all positions from 45 minutes before race
  end; no new entries in the final 2 hours.
- Activity insurance: if tagged orders / fills are behind
  pace, tiny round-trips (about $5 notional BTC) guarantee
  >=12 tagged orders and >=10 fills early; spread on $5 is
  the premium for not failing a hard gate.
- One tick = one idempotent decision pass, cron every
  20-30 min; order counter and split anchors persist in a
  state file outside the repo; every race order tagged
  mf1.<commit8>.<n> with commit8 fixed at submit time.

## Risks

- Sentinel approval gate on POST /v1/agents (seen on the
  sibling race): creation may need a live user approval; the
  resume script makes the whole post-approval chain one
  command and must not be retried blindly (a timed-out POST
  could still have created an agent whose key we never saw —
  but each attempt that returns nothing leaves no usable
  secret, so a fresh attempt after approval is the path).
- Unknown spread/fees: mitigated by low turnover + small size.
- Claim code: returned once at creation; stored only in the
  mode-600 secret file outside the repo, for the user to claim.
- Paper only: never deposit real money, never KYC for this.

## Review round 1 (dry-run + arithmetic)

- Dry-run on live Kraken prices (2026-12-22 ~19:16 WIB):
  BTC-USD mom12 +0.793% vol 0.790% (just under the +0.8% entry
  bar, correctly flat), ETH-USD -0.941%, SOL-USD -0.796%, all
  signals off. The gate is selective, not broken.
- Sizing on assumed $1,000 equity: per-symbol $50, total cap
  $120, insurance round-trip $5 = 0.5% notional. A -4% adverse
  move on a full book costs $4.80 = 0.48% of equity; a single
  symbol stop (-1.2% on $50) costs $0.60 = 0.06%.
- MPPM sanity: +0.05%/+0.05% splits -> +0.182; +0.30%/-0.30%
  -> -0.016; 0%/-0.50% -> -0.925; -0.20%/-0.20% -> -0.731.
  Confirms: protect the worse split, size small.
- Nonce shape verified with a dummy agent id: 44 chars,
  matches ^mf1:[a-z2-7]{40}$.
- Sandbox copy verified: main.py copied a dummy PREDICTED.json
  to /output byte-identical (sha256 match) across two runs.
- Finding: insurance sell uses notional; if the buy filled
  slightly less (fees), a $5 sell could in principle open a
  tiny short. Mitigation in round 2: sell by qty read back
  from positions when available, else keep notional (paper
  spot venues typically clamp to holdings; risk is $5-scale).

## Review round 2 (gates + failure modes)

- Tagging: counter persists in state outside the repo and only
  ever increases; commit8 comes from env at submit time, so
  the repo never needs an edit after the final commit.
- Insurance pacing: at most 3 round-trips (6 orders) per tick,
  only while >2h remain, until 12 tagged orders and 10 fills
  are both covered; with the bind order that is >=12/13 = 92%
  tagged, above the 80% gate with margin.
- Exits run before entries every tick; guard and endgame
  flatten override signals; no entries in the final 2h, full
  flatten in the final 45 min, so split-2 close equity is
  cash, not a mark that can gap after the deadline reading.
- Fills read failure is caught and logged; it cannot kill a
  tick or block exits. Kraken failure would abort the tick
  before any order — acceptable (next cron retries), and
  positions are capped small enough to ride one missed tick.
- Long-only, crypto-only symbols, market orders tagged,
  gtc: no out-of-class fills possible from this code path.
- Remaining unknowns only resolvable post-creation: starting
  equity, spread/fees, min_qty (insurance $5 BTC at ~$45k is
  ~0.00011 BTC, above the 0.0001 bind qty the kit prescribes,
  so min sizes are at most that scale).
