"""Deterministic arithmetic for budgets and KPI splits.

The AI only proposes *mixes* (weights, or per-media values). Everything that
must add up exactly is computed here, because language models are unreliable at
arithmetic. All functions are pure so they are easy to test.
"""
from __future__ import annotations

import re
from collections.abc import Sequence
from difflib import SequenceMatcher
from math import floor, isfinite, log10

_EPS = 1e-9

UNIT_MULTIPLIER = {
    "ones": 1,
    "thousand": 1_000,
    "million": 1_000_000,
    "billion": 1_000_000_000,
    "trillion": 1_000_000_000_000,
}


def _clean(weights: Sequence[float]) -> list[float]:
    """Negative, NaN or infinite weights count as zero."""
    return [float(w) if isinstance(w, (int, float)) and isfinite(w) and w > 0 else 0.0 for w in weights]


def allocate(total: int, weights: Sequence[float], *, empty_to_zero: bool = False) -> list[int]:
    """Split the whole number `total` in proportion to `weights` using the
    largest-remainder method, so the result always sums to exactly `total`.

    If every weight is zero the total is split evenly, unless `empty_to_zero`
    (used when a column genuinely has no budget).
    """
    w = _clean(weights)
    n = len(w)
    if n == 0:
        return []
    s = sum(w)
    if s <= 0:
        if empty_to_zero:
            return [0] * n
        base, extra = divmod(total, n)
        return [base + (1 if i < extra else 0) for i in range(n)]

    exact = [x / s * total for x in w]
    parts = [floor(x + _EPS) for x in exact]
    remainder = total - sum(parts)
    order = sorted(range(n), key=lambda i: (-(exact[i] - parts[i]), i))
    for i in order[: max(0, remainder)]:
        parts[i] += 1
    # Defensive: only reachable through float noise.
    while sum(parts) > total:
        i = max(range(n), key=lambda j: parts[j])
        parts[i] -= 1
    return parts


def percentages(weights: Sequence[float], *, empty_to_zero: bool = False) -> list[int]:
    """Weights -> whole percentages that sum to exactly 100."""
    return allocate(100, weights, empty_to_zero=empty_to_zero)


def pick_step(total: float, min_units: int = 20) -> float:
    """A 'round' granularity for splitting `total`, with at least `min_units`
    pieces so the split is not too coarse (e.g. 15 -> 0.1, 100 -> 1)."""
    if total <= 0:
        return 1.0
    k = floor(log10(total) + _EPS)
    for exp in (k - 1, k - 2, k - 3, k - 4):
        step = 10.0**exp
        units = total / step
        if abs(units - round(units)) < 1e-6 and round(units) >= min_units:
            return step
    return 10.0 ** (k - 4)


def fit_values_to_total(values: Sequence[float], target: float) -> list[float]:
    """Make `values` add up to exactly `target`.

    Values that already add up are returned untouched (so the AI's round
    numbers such as 7 + 8 = 15 survive). Otherwise they are rescaled
    proportionally and rounded with the largest-remainder method.
    """
    v = _clean(values)
    if not v:
        return []
    if abs(sum(v) - target) < max(1e-9, abs(target) * 1e-9):
        return [round(x, 10) for x in v]
    step = pick_step(target)
    units = round(target / step)
    return [round(p * step, 10) for p in allocate(units, v)]


# ---------------------------------------------------------------------------
# Formatting
# ---------------------------------------------------------------------------
def format_number(x: float) -> str:
    """15.0 -> '15', 7.5 -> '7.5' (no float noise, no trailing zeros)."""
    return f"{round(x, 6):g}"


def format_money(amount: float, currency: str) -> str:
    """17_500_000_000, 'IDR' -> 'IDR 17.5B'; 2_500_000, '$' -> '$2.5M'."""
    suffix = ""
    num = amount
    for threshold, sfx in ((1e12, "T"), (1e9, "B"), (1e6, "M"), (1e3, "K")):
        if abs(amount) >= threshold:
            num, suffix = amount / threshold, sfx
            break
    text = f"{num:.2f}".rstrip("0").rstrip(".") + suffix
    cur = (currency or "").strip()
    if not cur:
        return text
    return f"{cur} {text}" if cur.isalpha() else f"{cur}{text}"


def budget_base_amount(value: float | None, unit: str | None) -> float | None:
    """('50', 'billion') -> 50_000_000_000; None if unusable."""
    if value is None or not isinstance(value, (int, float)) or not isfinite(value) or value <= 0:
        return None
    mult = UNIT_MULTIPLIER.get((unit or "").lower())
    return float(value) * mult if mult else None


# ---------------------------------------------------------------------------
# Name matching (flight-plan rows <-> budget channels)
# ---------------------------------------------------------------------------
def name_key(name: str) -> str:
    return re.sub(r"\s+", " ", (name or "").casefold()).strip()


_STOPWORDS = {"and", "the", "of", "for", "in", "on", "with", "media"}


def _tokens(name: str) -> set[str]:
    return {t for t in re.findall(r"[a-z0-9]+", name.casefold()) if t not in _STOPWORDS}


def name_similarity(a: str, b: str) -> float:
    """0..1. The better of character similarity and word overlap (how much of the
    shorter name's words appear in the other), so 'Programmatic DV360 & Triggers'
    still matches 'Programmatic & Retargeting (DV360 & Weather/Time Triggers)'."""
    ratio = SequenceMatcher(None, name_key(a), name_key(b)).ratio()
    ta, tb = _tokens(a), _tokens(b)
    overlap = len(ta & tb) / min(len(ta), len(tb)) if ta and tb else 0.0
    return max(ratio, overlap)


def match_names(targets: Sequence[str], candidates: Sequence[str]) -> list[int | None]:
    """For each name in `targets`, the index of its best partner in `candidates`
    (each candidate used at most once), or None.

    1. exact match ignoring case/spacing,
    2. closest remaining pairs by name similarity (characters and shared words),
    3. if the same number remain on both sides, pair them in order.
    """
    result: list[int | None] = [None] * len(targets)
    used: set[int] = set()

    t_keys = [name_key(t) for t in targets]
    c_keys = [name_key(c) for c in candidates]

    for i, tk in enumerate(t_keys):
        for j, ck in enumerate(c_keys):
            if j not in used and tk == ck:
                result[i] = j
                used.add(j)
                break

    scored = sorted(
        (
            (name_similarity(targets[i], candidates[j]), i, j)
            for i in range(len(targets))
            if result[i] is None
            for j in range(len(candidates))
            if j not in used
        ),
        key=lambda x: (-x[0], x[1], x[2]),
    )
    for ratio, i, j in scored:
        if ratio < 0.5:
            break
        if result[i] is None and j not in used:
            result[i] = j
            used.add(j)

    left_t = [i for i, r in enumerate(result) if r is None]
    left_c = [j for j in range(len(candidates)) if j not in used]
    if left_t and len(left_t) == len(left_c):
        for i, j in zip(left_t, left_c, strict=True):
            result[i] = j
    return result
