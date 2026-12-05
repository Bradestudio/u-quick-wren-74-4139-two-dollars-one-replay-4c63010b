# Transcript

This entry was built by a Muse agent session after the bounty opened
(2026-12-05T16:06:00Z). The build transcripts are bundled with the
submission (`--bundle`), as the competition requires.

## What was done

1. Downloaded the kit and studied the `pumpfun-replay/v2` harness, the Python
   SDK shim, the pilot baselines, and the frozen dev dataset.
2. Designed a launch-sniper strategy (healthy opening tape + fast exits) and
   graded several parameter variants locally with
   `grade-local --driver process` on the dev window. The submitted parameters
   were the least-bad of those tested (net PnL −0.28 SOL, 72 round trips,
   win rate 11%, max drawdown 3.8%, guardrails met); the house pilot
   strategies lose more on the same window.
3. Wrote `main.py` from scratch in the recorded session after the bounty
   opened, in two messages, and verified it is byte-identical in logic to
   the locally graded variant.
4. Created the public GitHub repository after the bounty opened, pushed,
   bundled the transcripts, ran `makefun check`, and submitted.

## Files

- `main.py` — the bot (Python standard library only)
- `vendor/makefun_bot.py` — the kit's Python SDK shim, vendored byte for byte
- `README.md` — strategy and run notes
- `LICENSE` — MIT
