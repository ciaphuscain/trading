# Pre-registered analysis plan — first real-NSE tournament

Written and committed **2026-12-07, before any backtest on real NSE data was run**. The git commit
containing this file is the timestamp. Any deviation from this plan must be listed in
`EXPERIMENT_LOG.md` with its reason, and every run is recorded in the trial registry.

## Data
* Source: NSE cash-market bhavcopies 2015-01-01 → latest available, downloaded with `omega fetch-nse`
  (legacy and UDiFF layouts, weekends tried for special sessions). Series `EQ` only.
  Point-in-time and survivorship-free by construction (delisted symbols are in the daily files).
* Symbols: ISIN-continuous (renames bridged, reused tickers never merged).
* Corporate actions: derived from NSE's adjusted previous close (`derive_actions`): splits/bonuses/
  consolidations by tick-exact ratio; other adjustments as cash-equivalent distributions.
* Benchmark: approximate Nifty 50 TRI from NSE's daily index file (price + trailing dividend yield / 252),
  plus the in-sample buy-and-hold strategy.
* Validation: `omega validate`. Symbols with unresolved ERROR issues (e.g. an unexplained > 35% jump)
  are **excluded from the universe**, and the count is reported. Gaps and WARN issues are kept.

## Split (locked before looking)
* Research period: 2015-01-01 → 2024-11-30.
* **Locked holdout: 2024-12-01 → end of data** (~2 years). Opened at most once per family, only for a
  family that passes the gate on the research period, via `ResearchSplit.open_holdout` (registry-logged).

## Execution, costs and risk (all defaults in code at this commit)
* Capital ₹5,000; cash only; whole shares; next-open fills; slippage 5 bps + impact; 2% participation cap.
* Charges: `discount_zero_delivery` schedule (dated YAML; DP ₹13.50 + GST per scrip per sell day).
* Risk limits: `RiskLimits()` defaults; drawdown breaker with 21-session cooldown.
* Eligibility: 20-day median traded value ≥ ₹50 lakh, raw price ≥ ₹10 and affordable per slot.

## Candidates and search
* Strategies: M1, M2, R1, B1 with `DEFAULT_GRIDS` (68 configurations) + C1 cash + BH baselines
  = 74 trials charged to the Deflated Sharpe Ratio. No grid changes after seeing results.
* Walk-forward: 504-session train / 126-session test, selection by training-window Sharpe.

## Decision rule (unchanged from code, ADR 0005 + ADR 0008)
PROMOTE to paper trading only if ALL hold on the research period's walk-forward OOS record:
≥ 2 years OOS · DSR ≥ 0.95 · bootstrap 95% CI of Sharpe lower bound > 0 · PBO ≤ 0.5 ·
≥ 30 OOS position decisions · max drawdown ≤ 35% · net return > cash · net return > buy-and-hold.
Otherwise REJECT, and the recommendation is to hold cash or a passive Nifty 50 index fund.

A promoted family is then evaluated **once** on the holdout and paper-traded; it is never promoted to live.
