"""Central data-access guards (Step 1, 2026-12-07).

OOS LOCK: the splits named in settings [guard] locked (default: oos, forward) may be used ONLY to evaluate an already
chosen configuration. Any module that SEARCHES or FITS (optimiser, walk-forward optimisation windows, strategy
development, meta / regime model fitting) must call `assert_fit_range` first; it raises when the range touches a
locked split. Validation / evaluation code never calls it, so evaluation still works.
Every refusal is an exception (fail closed) - nothing silently clips the range."""

from datetime import datetime

import pandas as pd


class OOSLockError(PermissionError):
    pass


def _naive(t) -> datetime:
    t = pd.Timestamp(t)
    return (t.tz_convert("UTC").tz_localize(None) if t.tzinfo else t).to_pydatetime()


def locked_spans(settings) -> list:
    names = (settings.raw.get("guard") or {}).get("locked", ["oos", "forward"])
    sp = settings.splits
    return [(n, sp[n][0], sp[n][1]) for n in names if n in sp]


def lock_start(settings) -> datetime:
    spans = locked_spans(settings)
    return min(a for _, a, _ in spans) if spans else datetime.max


def assert_fit_range(settings, start, end, who: str) -> None:
    """Raise OOSLockError when [start, end) overlaps any locked split."""
    a, b = _naive(start), _naive(end)
    if a >= b:
        raise OOSLockError(f"{who}: empty or reversed range {a}..{b}")
    for name, la, lb in locked_spans(settings):
        if a < lb and b > la:
            raise OOSLockError(f"{who}: range {a:%Y-%m-%d}..{b:%Y-%m-%d} touches the LOCKED '{name}' split "
                               f"({la:%Y-%m-%d}..{lb:%Y-%m-%d}) - fitting on locked data is forbidden")
