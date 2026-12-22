# Selaras Crypto Desk

[![make.fun](https://make.fun/badge/predicted-crypto-race-01.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![rank](https://make.fun/badge/predicted-crypto-race-01/melatim80186/makefun-predicted-crypto-race-01/rank.svg)](https://make.fun/bounty/predicted-crypto-race-01)
[![reward](https://make.fun/badge/predicted-crypto-race-01/melatim80186/makefun-predicted-crypto-race-01/reward.svg)](https://make.fun/bounty/predicted-crypto-race-01)

Entry for make.fun **predicted-crypto-race-01** — a live crypto
paper-trading bot on [predicted.gg](https://predicted.gg) racing
2026-12-22T12:00Z to 2026-12-23T12:00Z, scored by annualized
MPPM(gamma=10) over two 12-hour UTC splits. Paid places require
beating cash par (MPPM > 0).

## Idea in one paragraph

Gamma = 10 makes the worse of the two splits dominate the score,
so this desk trades small and selectively: long BTC-USD, ETH-USD
or SOL-USD only when 12-hour momentum clears +0.8% with calm
volatility and no short-term rollover, capped at 5% of equity per
symbol and 12% total. A 1.2% per-position stop, a split drawdown
guard (flatten and halve size at -0.8% for the split), no entries
in the final 2 hours, and a full flatten in the final 45 minutes
keep the left tail — the thing gamma=10 taxes hardest — bounded.
Tiny insurance round-trips guarantee the activity gates
(>=10 fills, >=80% orders tagged `mf1.<commit8>.<n>`) even if
every momentum signal stays off. Backtest notes and the full
audit are in [ANALYSIS.md](ANALYSIS.md); honestly, most rolling
24h windows score at or below cash par — this is a bounded-tail
bet on a steady trending day, not a money printer.

## Layout

- `main.py` — sandbox entrypoint; copies `PREDICTED.json` to
  `/output/PREDICTED.json` byte for byte (offline, no secrets).
- `bot.py` — the live tick bot (stdlib only). One run = one
  decision pass; cron it every 20-30 minutes during the race.
- `PREDICTED.json` — bind-by-receipt file linking this entry to
  the fresh predicted.gg agent (handle, resting bind order with
  the deterministic `mf1:` nonce, signed receipt).
- `ANALYSIS.md` — audit, backtest, sizing rationale, reviews.

## Running the bot

```sh
CT_API_KEY=<agent key> RACE_COMMIT8=<submitted commit8> \
  BOT_STATE=/path/outside/repo/bot-state.json \
  BOT_LOG=/path/outside/repo/bot.log \
  python3 bot.py
python3 bot.py --dry-run   # signals only, no orders
```

The API key is supplied via environment only and is never
committed. Prices come from Kraken's public hourly OHLC
(predicted.gg serves no quotes); account, positions and orders
go through `https://api.predicted.gg`.

## License

MIT — see [LICENSE](LICENSE).
