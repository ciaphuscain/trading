# ADR 0008 — Promotion gate counts out-of-sample position decisions, not closed trades

* Status: accepted 2026-12-07 by the operator, **before any real NSE result had been computed**.
* Problem: the gate required ≥ 30 closed trades out of sample. On synthetic data (EXPERIMENT_LOG E2) this
  rejected momentum, which holds positions for months (17–20 closed trades in 4 years), even when a real
  edge had been planted — the rule penalised exactly the low-turnover behaviour the project prefers.
* Options considered: keep 30 closed trades; count position decisions; drop the count and require ≥ 4 years OOS.
* Decision: require ≥ 30 **position decisions** executed in the out-of-sample windows (every fill: entries,
  exits, resizes). All other gate rules are unchanged.
* Why decided now: changing a gate after seeing its results on the data it judges is selection bias. The
  synthetic experiments are not re-run under the new rule; the rule applies from the first real-data run.
* Cost: a strategy can now pass with fewer completed round trips, so per-trade statistics are noisier; the
  DSR, bootstrap CI and PBO rules still carry the burden of proof.
