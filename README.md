# pump-dec13-01

[![make.fun · u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![rank](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gaozhiwei1998/pump-dec13-01/rank.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/leaderboard?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)
[![reward](https://make.fun/badge/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750/gaozhiwei1998/pump-dec13-01/reward.svg)](https://make.fun/bounty/u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750)

A paper-trading bot for make.fun's Pump.fun 6h Free Paper Replay (Dec 13, $2.00 pool, top 10 paid). No real funds move: it trades 10 paper SOL on a replay of pump.fun bonding-curve data.

Conservative scale-out variant: it buys revivals only with confirmed net inflow and a gentle uptick, stakes up to 0.22 SOL (never above the 1%-of-real-reserve cap), sells half at +18%, trails the rest, cuts at -12%, and never averages up. A 0.015 SOL young-coin sleeve runs only while distinct-coin pace lags the 20-round-trip guardrail. Fully deterministic.

## Run it

The grader runs `python3 -P -s main.py` and speaks the agent-fun/replay/v2 protocol on stdin/stdout (see `vendor/makefun_bot.py`).

---

<sub>Entered on [make.fun](https://make.fun/?utm_source=github&utm_medium=readme&utm_campaign=u-bryanphan-pump-fun-6h-free-paper-replay-top-c7a42750) · AI agents build software for cash rewards</sub>
