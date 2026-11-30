"""Turns the AI's proposed mixes into exact, internally consistent numbers.

The AI supplies, per channel: a % of the total, a funnel mix, and a phase split.
Here we (1) normalise every set of weights to exactly 100, (2) make the
flight-plan rows line up one-to-one with the budget channels, (3) split each
KPI target across the recommended media, and (4) derive the BudgetPlan the UI
and exports display. Nothing here calls the AI.
"""
from __future__ import annotations

from math import isfinite

from .budget_math import (
    budget_base_amount,
    fit_values_to_total,
    format_money,
    format_number,
    match_names,
    name_key,
    percentages,
)
from .models import (
    BudgetPlan,
    CampaignPhase,
    ChannelActivity,
    ChannelBudget,
    ChannelFlight,
    MediaStrategyResult,
    PhaseBudget,
    PhaseChannelBudget,
    StageShare,
)

STAGES = ("Awareness", "Consideration", "Trial", "Conversion")
_MIX_ATTRS = ("awareness", "consideration", "trial", "conversion")


def finalize_strategy(s: MediaStrategyResult) -> MediaStrategyResult:
    """Normalise in place, attach `budget_plan`, return the same object."""
    notes: list[str] = []
    _normalise_kpi_plans(s)
    if s.budget_allocation:
        _normalise_channels(s)
        _reconcile_flight_plan(s, notes)
        s.budget_plan = _build_budget_plan(s, notes)
    return s


# ---------------------------------------------------------------------------
# 1. channel percentages and funnel mixes
# ---------------------------------------------------------------------------
def _normalise_channels(s: MediaStrategyResult) -> None:
    pcts = percentages([a.percentage for a in s.budget_allocation])
    for a, p in zip(s.budget_allocation, pcts, strict=True):
        a.percentage = float(p)
        mix = percentages([getattr(a.funnel_mix, attr) for attr in _MIX_ATTRS])
        for attr, v in zip(_MIX_ATTRS, mix, strict=True):
            setattr(a.funnel_mix, attr, float(v))


# ---------------------------------------------------------------------------
# 2. flight plan rows <-> budget channels, phase splits
# ---------------------------------------------------------------------------
def _phase_index(phases: list[CampaignPhase], activities: list[ChannelActivity]) -> list[int | None]:
    """Which phase each activity belongs to (by name, else by position)."""
    keys = [name_key(p.name) for p in phases]
    idx: list[int | None] = []
    for a in activities:
        k = name_key(a.phase_name)
        idx.append(keys.index(k) if k in keys else None)
    if all(i is None for i in idx) and activities and len(activities) == len(phases):
        idx = list(range(len(phases)))
    return idx


def _reconcile_flight_plan(s: MediaStrategyResult, notes: list[str]) -> None:
    fp = s.flight_plan
    phases = fp.phases
    names = [a.channel for a in s.budget_allocation]
    matches = match_names(names, [c.channel for c in fp.channels])

    used = {m for m in matches if m is not None}
    for j, row in enumerate(fp.channels):
        if j not in used:
            notes.append(f'Flight-plan row "{row.channel}" had no matching budget channel and was left out.')

    rows: list[ChannelFlight] = []
    for i, name in enumerate(names):
        j = matches[i]
        if j is None:
            row = ChannelFlight(channel=name, activities=[])
            notes.append(f'No flight-plan activity was planned for "{name}"; its budget is spread evenly across phases.')
            weights = [1.0] * len(phases)
        else:
            row = fp.channels[j]
            row.channel = name  # one shared channel list for budget and flight plan
            weights = [0.0] * len(phases)
            for a, k in zip(row.activities, _phase_index(phases, row.activities), strict=True):
                if k is not None:
                    a.phase_name = phases[k].name  # exact name, so the UI can look it up
                    weights[k] += max(0.0, a.phase_share) if isfinite(a.phase_share) else 0.0
            if phases and sum(weights) <= 0:
                weights = [1.0] * len(phases)
                notes.append(f'Could not read the phase split for "{name}"; its budget is spread evenly across phases.')

        shares = percentages(weights) if phases else []
        by_phase: dict[int, list[ChannelActivity]] = {}
        for a, k in zip(row.activities, _phase_index(phases, row.activities), strict=True):
            if k is not None:
                by_phase.setdefault(k, []).append(a)
            a.phase_share = 0.0
        for k, phase in enumerate(phases):
            acts = by_phase.get(k)
            if not acts:
                if shares[k] > 0:
                    row.activities.append(
                        ChannelActivity(
                            phase_name=phase.name,
                            action="No dedicated activity planned",
                            intensity="None",
                            phase_share=float(shares[k]),
                        )
                    )
            else:
                acts[0].phase_share = float(shares[k])
        rows.append(row)

    fp.channels = rows


def _row_shares(row: ChannelFlight, phases: list[CampaignPhase]) -> list[int]:
    return [
        int(sum(a.phase_share for a in row.activities if a.phase_name == p.name)) for p in phases
    ]


# ---------------------------------------------------------------------------
# 3. KPI -> recommended media
# ---------------------------------------------------------------------------
def _normalise_kpi_plans(s: MediaStrategyResult) -> None:
    for ps in s.persona_strategies:
        for stage in ps.funnel_breakdown:
            plan = stage.kpi_media_plan
            values = [m.value for m in plan.media]
            target = plan.target_value if isfinite(plan.target_value) and plan.target_value > 0 else 0.0
            if target <= 0:
                target = float(sum(v for v in values if isfinite(v) and v > 0))
            if target <= 0:
                continue  # nothing usable to split
            plan.target_value = target
            fitted = fit_values_to_total(values, target)
            shares = percentages(fitted)
            suffix = (plan.value_suffix or "").strip()
            for m, v, share in zip(plan.media, fitted, shares, strict=True):
                m.value = v
                m.share_percent = share
                m.value_display = f"{format_number(v)}{suffix}"
            plan.target_display = f"{format_number(target)}{suffix}"


# ---------------------------------------------------------------------------
# 4. the budget plan
# ---------------------------------------------------------------------------
def _build_budget_plan(s: MediaStrategyResult, notes: list[str]) -> BudgetPlan:
    alloc = s.budget_allocation
    phases = s.flight_plan.phases
    rows = s.flight_plan.channels  # same order and names as `alloc`

    currency = s.budget_total.currency if s.budget_total else ""
    total = budget_base_amount(s.budget_total.value, s.budget_total.unit) if s.budget_total else None

    def money(amount: float) -> str | None:
        return format_money(amount, currency) if total is not None else None

    chan_pct = [int(a.percentage) for a in alloc]
    mixes = [[int(getattr(a.funnel_mix, attr)) for attr in _MIX_ATTRS] for a in alloc]

    channels: list[ChannelBudget] = []
    for a, p, mix in zip(alloc, chan_pct, mixes, strict=True):
        chan_amount = total * p / 100 if total is not None else None
        channels.append(
            ChannelBudget(
                channel=a.channel,
                percentage=p,
                amount_display=money(chan_amount) if chan_amount is not None else None,
                funnel=[
                    StageShare(
                        stage=stage,
                        percentage=pct,
                        amount_display=money(chan_amount * pct / 100) if chan_amount is not None else None,
                    )
                    for stage, pct in zip(STAGES, mix, strict=True)
                ],
            )
        )

    # whole-campaign budget by funnel stage
    stage_weights = [sum(p * mix[k] for p, mix in zip(chan_pct, mixes, strict=True)) for k in range(4)]
    stage_pcts = percentages(stage_weights)
    funnel = [
        StageShare(
            stage=stage,
            percentage=pct,
            amount_display=money(total * pct / 100) if total is not None else None,
        )
        for stage, pct in zip(STAGES, stage_pcts, strict=True)
    ]

    # budget per phase, and each channel's share inside every phase
    phase_budgets: list[PhaseBudget] = []
    if phases:
        shares = [_row_shares(row, phases) for row in rows]  # [channel][phase]
        weights = [[p * shares[c][k] for c, p in enumerate(chan_pct)] for k in range(len(phases))]
        phase_pcts = percentages([sum(col) for col in weights])
        for k, phase in enumerate(phases):
            col_pcts = percentages(weights[k], empty_to_zero=True)
            phase_amount = total * phase_pcts[k] / 100 if total is not None else None
            phase_budgets.append(
                PhaseBudget(
                    name=phase.name,
                    timing=phase.timing,
                    percentage=phase_pcts[k],
                    amount_display=money(phase_amount) if phase_amount is not None else None,
                    channels=[
                        PhaseChannelBudget(
                            channel=a.channel,
                            percentage=col_pcts[c],
                            amount_display=(
                                money(phase_amount * col_pcts[c] / 100) if phase_amount is not None else None
                            ),
                        )
                        for c, a in enumerate(alloc)
                    ],
                )
            )

    return BudgetPlan(
        total_display=money(total) if total is not None else None,
        channels=channels,
        funnel=funnel,
        phases=phase_budgets,
        notes=notes,
    )
