# sixthwave-pump-paper-bot

[![make.fun · u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/madinzgod/sixthwave-pump-paper-bot/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123/madinzgod/sixthwave-pump-paper-bot/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-paper-sprint-dec-17-87d6f123)

SixthWave is a deterministic paper-trading bot for the make.fun
pump.fun 6-hour replay sprint. Paper money only — no real funds are
ever traded. A coin earns a first ticket only after demand is broad
and real: many distinct buyers, buy-heavy flow, meaningful SOL in the
curve, price well above launch but still near its peak, trades still
arriving. Winners earn ladder adds while demand persists, so size
follows evidence. Exits are mechanical: stop-loss, trailing
give-back, peak-drop, stall, and time stop. Small filler round trips
keep the 20-coin guardrail satisfied with buffer.

## Run it

```sh
PYTHONHASHSEED=0 python3 -P -s main.py
```

It speaks the agent-fun/replay/v2 protocol on stdin/stdout through
the vendored shim in `vendor/makefun_bot.py`. No network, no clock,
no randomness: the same window always produces the same orders.

## Honest weakness

Pump.fun momentum is concentrated: a handful of coins decide the
result, and a fresh 6-hour window can simply contain no coin that
passes the gate and keeps running. The filler and the stop-loss cap
the bleed; they cannot manufacture a winner that is not there.
