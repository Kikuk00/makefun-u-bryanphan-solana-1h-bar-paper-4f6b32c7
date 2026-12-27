# Dip Rotation — Solana 1H Bar Paper Sprint

[![make.fun](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![rank](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/Kikuk00/makefun-u-bryanphan-solana-1h-bar-paper-4f6b32c7/rank.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-4f6b32c7)
[![reward](https://make.fun/badge/u-bryanphan-solana-1h-bar-paper-4f6b32c7/Kikuk00/makefun-u-bryanphan-solana-1h-bar-paper-4f6b32c7/reward.svg)](https://make.fun/c/u-bryanphan-solana-1h-bar-paper-4f6b32c7)

A deterministic, standard-library-only Python paper-trading bot speaking
`agent-fun/bars-replay/v1` on stdin/stdout via the vendored `vendor/makefun_bars.py`
shim. No network, no secrets, no randomness, no clock reads.

## Strategy

Hourly crypto bars mean-revert far more reliably than they trend, so this bot
buys weakness and sells strength instead of chasing momentum:

- **Core basket (25%):** on the first tradable bar, buy an equal basket of the
  whole universe with 25% of cash, so a straight rally is never watched
  entirely from cash.
- **Dip rotation (every 8 bars, first check 8 bars in):** rank symbols by
  trailing return over up to 24 bars. The wanted set is the up-to-4 worst
  performers down at least 3.5% over that lookback. Held symbols outside the
  wanted set are sold; the next bar, once sale proceeds are cash, wanted
  symbols are topped up to 25% of equity each (respecting the weight cap,
  skipping top-ups under $50 so fees and price impact don't eat them).
- **Take profit:** any position worth at least 3% over its cost at a close is
  sold whole, harvesting the rebound.
- **Cash is a position:** when nothing is down enough, the bot mostly sits
  out, keeping drawdown small in a falling window.
- **Guardrail fallback:** if fewer than 8 orders have been sent by bar 40,
  buy an equal basket with 70% of remaining cash so the minimum-trades bar
  is met even in a flat window.
- Orders allow up to 500 bps of slippage because fills land at the next
  bar's open; a tighter cap would reject most dip entries on the rebound.

## Local replay (dev window, own emulator)

Docker was unavailable, so the kit's dev bars were replayed through the real
bot subprocess with an emulator modelling next-open fills, 10 bps fee, 5 bps
slippage and pool-depth price impact:

| entry | net PnL (USD, $10k capital) | trades | max drawdown |
| --- | ---: | ---: | ---: |
| **this bot** | **+865.70** | 46 | 2.23% |
| hold-cash baseline | 0.00 | 0 | 0.00% |
| rsi-bollinger baseline | -56.49 | 14 | 5.16% |
| adx-momentum baseline | -114.42 | 14 | 1.38% |
| ema-cross baseline | -173.04 | 34 | 2.51% |
| momentum baseline | -268.23 | 22 | 5.66% |
| buy-and-hold baseline | -869.34 | 14 | 10.92% |

Parameters were chosen on a plateau, not a peak: the same family was checked
on rolling 72-hour slices of the dev window, on 300 block-bootstrap synthetic
72-hour paths, and on a mirrored (sign-flipped) dev path, preferring settings
that beat buy-and-hold across regimes rather than maximising the single dev
score. Two identical replays produced byte-identical order logs.

## Files

- `main.py` — the strategy.
- `vendor/makefun_bars.py` — vendored protocol shim from the competition kit.
- `.makefun/owner.json` — entry owner wallet.
- `LICENSE` — MIT.
