"""Parse NSE corporate-action exports into OMEGA's ``actions.csv`` format.

Input: the CSV downloadable from NSE's corporate-actions page (columns as recalled:
SYMBOL, COMPANY NAME, SERIES, PURPOSE, FACE VALUE, EX-DATE, RECORD DATE, ...). The
column names and PURPOSE phrasings are UNVERIFIED (ASSUMPTIONS A-D8): every row that is
not understood is returned in ``unparsed`` rather than guessed, and rights issues,
demergers and schemes of arrangement are deliberately not modelled (reported instead).

Output kinds: ``split`` (value = share multiplier; bonus a:b -> (a+b)/b; face-value split
from F1 to F2 -> F1/F2; consolidation gives a multiplier < 1) and ``dividend`` (INR per
share; multiple dividends in one PURPOSE are summed).
"""

from __future__ import annotations

import re
from pathlib import Path

import pandas as pd

_NUM = r"(\d+(?:\.\d+)?)"
_DIV = re.compile(r"dividend\s*-?\s*(?:rs|re|inr)\.?\s*" + _NUM + r"\s*/?-?\s*per\s*(?:equity\s*)?share", re.I)
_BONUS = re.compile(r"bonus\s*(?:issue)?\s*-?\s*" + _NUM + r"\s*:\s*" + _NUM, re.I)
_FV = re.compile(r"from\s*(?:rs|re|inr)\.?\s*" + _NUM + r"\s*/?-?.*?to\s*(?:rs|re|inr)\.?\s*" + _NUM, re.I)
_UNSUPPORTED = re.compile(r"rights|demerger|scheme of arrangement|amalgamation|buy\s*back|capital reduction", re.I)


def parse_purpose(purpose: str) -> tuple[list[tuple[str, float]], str | None]:
    """Return ([(kind, value), ...], problem) for one PURPOSE string."""
    p = " ".join(str(purpose).split())
    out: list[tuple[str, float]] = []
    divs = [float(x) for x in _DIV.findall(p)]
    if divs:
        out.append(("dividend", round(sum(divs), 4)))
    if m := _BONUS.search(p):
        a, b = float(m.group(1)), float(m.group(2))
        if a > 0 and b > 0:
            out.append(("split", (a + b) / b))
    if re.search(r"split|sub-?division|consolidation", p, re.I):
        m = _FV.search(p)
        if m and float(m.group(2)) > 0:
            out.append(("split", float(m.group(1)) / float(m.group(2))))
        else:
            return out, f"split without parseable face values: {p!r}"
    if _UNSUPPORTED.search(p):
        return out, f"unsupported action (not modelled): {p!r}"
    if not out and not re.search(r"annual general meeting|agm|egm|interest|redemption", p, re.I):
        return out, f"not understood: {p!r}"
    return out, None


def parse_nse_actions(path: str | Path, series: tuple[str, ...] = ("EQ",)) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Returns (actions[symbol, ex_date, kind, value], unparsed[symbol, ex_date, purpose, problem])."""
    df = pd.read_csv(path)
    df.columns = [c.strip().upper() for c in df.columns]
    need = {"SYMBOL", "PURPOSE", "EX-DATE"}
    if not need <= set(df.columns):
        raise ValueError(f"unrecognised corporate-action layout in {path}: {list(df.columns)}")
    if "SERIES" in df.columns:
        df = df[df["SERIES"].astype(str).str.strip().isin(series)]
    rows, bad = [], []
    for r in df.itertuples(index=False):
        sym = str(getattr(r, "SYMBOL")).strip().upper()
        ex = pd.to_datetime(str(r[list(df.columns).index("EX-DATE")]), errors="coerce", dayfirst=True)
        purpose = r[list(df.columns).index("PURPOSE")]
        if pd.isna(ex):
            bad.append({"symbol": sym, "ex_date": None, "purpose": purpose, "problem": "invalid ex-date"})
            continue
        acts, problem = parse_purpose(purpose)
        rows.extend({"symbol": sym, "ex_date": ex.normalize(), "kind": k, "value": v} for k, v in acts)
        if problem:
            bad.append({"symbol": sym, "ex_date": ex.normalize(), "purpose": purpose, "problem": problem})
    actions = pd.DataFrame(rows, columns=["symbol", "ex_date", "kind", "value"])
    if len(actions):
        # Two rows for the same split (e.g. duplicated announcements) must not double-adjust.
        actions = actions.drop_duplicates().sort_values(["ex_date", "symbol"]).reset_index(drop=True)
    return actions, pd.DataFrame(bad, columns=["symbol", "ex_date", "purpose", "problem"])


# ------------------------------------------------------------------ derived from bhavcopy
def _simple_ratio(r: float, max_den: int = 10, max_num: int = 50, tol: float = 0.02) -> float | None:
    """p/q close to r (within tol) with small integers, else None. 5.0 for a 10->2 face-value split."""
    best = None
    for q in range(1, max_den + 1):
        p = round(r * q)
        if 1 <= p <= max_num and p != q and abs(p / q / r - 1) <= tol:
            if best is None or q < best[1]:
                best = (p, q)
    return None if best is None else best[0] / best[1]


def derive_actions(bars: pd.DataFrame, *, split_min: float = 1.25, eps: float = 0.011) -> tuple[pd.DataFrame, pd.DataFrame]:
    """Infer corporate actions from NSE's adjusted previous close (``prev_close`` in bhavcopies).

    On an ex-date NSE sets prev_close = last close adjusted for the action, so
    r = last_close / prev_close reveals it:
      * r >= split_min and close to a simple ratio p/q  -> split, multiplier p/q (bonus 1:1 -> 2, FV 10->2 -> 5)
      * r <= 1/split_min and close to 1/(simple ratio)  -> consolidation (multiplier < 1)
      * otherwise last_close - prev_close > 0           -> cash-equivalent distribution, recorded as a
        'dividend' of that amount: exact for dividends, an approximation for demergers/rights (the holder
        is credited the value the exchange removed from the price instead of receiving new shares).
    Only consecutive sessions of the same symbol are compared (a gap means prev_close refers to a bar we
    do not have). Returns (actions, report) where report lists every inferred row with its evidence.
    """
    need = {"date", "symbol", "close", "prev_close"}
    if not need <= set(bars.columns):
        raise ValueError(f"bars need columns {sorted(need)}")
    b = bars[list(need)].dropna().sort_values(["symbol", "date"]).copy()
    cal = pd.Index(sorted(b["date"].unique()))
    b["k"] = cal.get_indexer(b["date"])
    b["last_close"] = b.groupby("symbol")["close"].shift(1)
    b["last_k"] = b.groupby("symbol")["k"].shift(1)
    b["last_date"] = b.groupby("symbol")["date"].shift(1)
    # consecutive sessions only, and never across a hole in the downloaded history
    b = b[(b["last_k"] == b["k"] - 1) & ((b["date"] - b["last_date"]).dt.days <= 5) & (b["prev_close"] > 0) & ((b["last_close"] - b["prev_close"]).abs() > eps)]
    rows, report = [], []
    for r in b.itertuples(index=False):
        ratio = r.last_close / r.prev_close
        kind, value, note = None, None, ""
        # A true split/bonus makes prev_close = last_close / m up to price-tick rounding, so the match must
        # be that tight; a demerger (e.g. ratio 2.478) is NOT a 5:2 split even though it is 1% away.
        tick_ok = lambda m: abs(r.last_close / m - r.prev_close) <= max(0.06, 0.002 * r.prev_close)  # noqa: E731
        if ratio >= split_min and (m := _simple_ratio(ratio)) and tick_ok(m):
            kind, value = "split", m
        elif ratio <= 1 / split_min and (m := _simple_ratio(1 / ratio)) and tick_ok(1 / m):
            kind, value = "split", 1 / m
        elif r.last_close > r.prev_close:
            kind, value = "dividend", round(r.last_close - r.prev_close, 4)
            note = "cash-equivalent (dividend; approximate if demerger/rights)" if ratio > 1.05 else "dividend"
        else:
            note = "prev_close above last close without a clean ratio: not modelled"
        report.append({"symbol": r.symbol, "ex_date": r.date, "last_close": r.last_close,
                       "prev_close": r.prev_close, "ratio": ratio, "kind": kind, "value": value, "note": note})
        if kind:
            rows.append({"symbol": r.symbol, "ex_date": r.date, "kind": kind, "value": value})
    acts = pd.DataFrame(rows, columns=["symbol", "ex_date", "kind", "value"])
    return acts.sort_values(["ex_date", "symbol"]).reset_index(drop=True), pd.DataFrame(report)
