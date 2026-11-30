"""Builds the `text` (markdown) field returned alongside each structured result.

The UI stores this as `rawText` and reuses it for exports and as context for
later steps, so the format is kept identical to the original server.ts.
"""
from __future__ import annotations

from .models import (
    BigIdea,
    BudgetPlan,
    ContentInsight,
    KpiMediaPlan,
    MediaStrategyResult,
    Moment,
    PersonaProfile,
)


def _bullets(items: list[str], empty: str = "") -> str:
    return "\n".join(f"- {i}" for i in items) if items else empty


def personas_markdown(personas: list[PersonaProfile]) -> str:
    blocks = []
    for p in personas:
        blocks.append(f"""
## {p.name}
**{p.role} | {p.age}**
*{p.micro_segmentation or 'Segment'}*

> "{p.quote}"

### Demographics
{_bullets(p.demographics)}

### Psychographics
{_bullets(p.psychographics)}

### Behaviors & Journey
**Digital:**
{_bullets(p.digital_journey, 'N/A')}

**Offline:**
{_bullets(p.offline_journey, 'N/A')}

### Media Habits
{_bullets(p.media_habits)}

### Drivers & Affinity
**Drivers:**
{_bullets(p.drivers)}

**Brand Affinity:**
{_bullets(p.brand_affinity, 'N/A')}
""")
    return "\n# Audience Personas\n\n" + "\n\n".join(blocks) + "\n    "


def moments_markdown(moments: list[Moment]) -> str:
    blocks = [
        f"""
## {m.title} ({m.date})
**Type**: {m.type} | **Relevance**: {m.relevance_score:g}/100

{m.description}

**Campaign Idea**: {m.activation_idea}
**Content Focus**: {m.content_focus}
**Branding Idea**: {m.branding_idea}
"""
        for m in moments
    ]
    return "\n# Moment Activation Calendar\n\n" + "\n---\n".join(blocks) + "\n    "


def big_ideas_markdown(ideas: list[BigIdea]) -> str:
    blocks = []
    for idea in ideas:
        funnel = "\n".join(
            f"""
**{s.role}**
- Strategy: {s.strategy}
- Touchpoints: {', '.join(s.touchpoints)}
"""
            for s in idea.funnel_strategy
        )
        blocks.append(f"""
## {idea.title}
**Tagline**: "{idea.tagline}"
**Acronym**: {idea.acronym.word} - {idea.acronym.meaning}

**The Hook**: {idea.hook}

### Strategic Rationale
{idea.rationale}

### Funnel Strategy
{funnel}

### Cultural Fit
{idea.cultural_fit}
""")
    return "\n# Strategic Creative Concepts (Big Ideas)\n\n" + "\n---\n".join(blocks) + "\n    "


def _cell(text: object) -> str:
    """Make text safe inside a markdown table cell."""
    return str(text).replace("|", "/").replace("\n", " ").strip()


def _pct_amount(pct: int, amount: str | None) -> str:
    return f"{pct}% ({amount})" if amount else f"{pct}%"


def kpi_media_line(plan: KpiMediaPlan | None) -> str | None:
    """'TikTok 7M (47%) + YouTube 8M (53%) = 15M Gen-Z users reached'."""
    if not plan or not plan.target_display:
        return None
    parts = " + ".join(
        f"{m.media} {m.value_display} ({m.share_percent}%)" for m in plan.media if m.value_display
    )
    line = f"{parts} = {plan.target_display} {plan.metric}"
    if plan.is_unique_reach:
        line += " (gross reach by platform; audiences may overlap)"
    return line


def budget_markdown(s: MediaStrategyResult) -> str:
    plan: BudgetPlan | None = s.budget_plan
    if plan is None:  # no usable plan: keep the simple list
        return "\n".join(f"- **{b.channel} ({b.percentage:g}%)**: {b.rationale}" for b in s.budget_allocation)

    out: list[str] = []
    if plan.total_display:
        out.append(f"**Total budget**: {plan.total_display}\n")

    out.append("### Budget by Funnel Stage\n")
    out.append("| Funnel stage | Share of budget | Amount |\n|---|---|---|")
    for f in plan.funnel:
        out.append(f"| {f.stage} | {f.percentage}% | {f.amount_display or '-'} |")
    out.append(f"| **Total** | **{sum(f.percentage for f in plan.funnel)}%** | {plan.total_display or '-'} |")

    out.append("\n### Budget by Channel\n")
    for b, ch in zip(s.budget_allocation, plan.channels, strict=True):
        out.append(f"- **{ch.channel} - {_pct_amount(ch.percentage, ch.amount_display)}**: {b.rationale}")
        split = " | ".join(f"{f.stage} {f.percentage}%" for f in ch.funnel)
        out.append(f"  - Funnel split: {split}")

    if plan.phases:
        out.append("\n### Budget by Campaign Phase\n")
        out.append("| Phase | Timing | Share of budget | Amount |\n|---|---|---|---|")
        for ph in plan.phases:
            out.append(f"| {_cell(ph.name)} | {_cell(ph.timing)} | {ph.percentage}% | {ph.amount_display or '-'} |")
        out.append(f"| **Total** | | **{sum(p.percentage for p in plan.phases)}%** | {plan.total_display or '-'} |")

        out.append("\n**Channel split within each phase** (every phase adds up to 100%)\n")
        header = "| Channel | " + " | ".join(_cell(f"{p.name} ({p.percentage}%)") for p in plan.phases) + " |"
        out.append(header)
        out.append("|---|" + "---|" * len(plan.phases))
        for c, ch in enumerate(plan.channels):
            cells = [_pct_amount(p.channels[c].percentage, p.channels[c].amount_display) for p in plan.phases]
            out.append(f"| {_cell(ch.channel)} | " + " | ".join(cells) + " |")
        out.append("| **Total** | " + " | ".join(f"**{sum(c.percentage for c in p.channels)}%**" for p in plan.phases) + " |")

    for note in plan.notes:
        out.append(f"\n> Note: {note}")
    return "\n".join(out)


def content_insight_markdown(ci: ContentInsight) -> str:
    ideas = []
    for n, idea in enumerate(ci.ideas, 1):
        ideas.append(f"""
### {n}. {idea.title}
{idea.concept}

**Hook**: {idea.hook}
**Format & Platforms**: {idea.format_and_platforms}
**Why it can go viral**: {'; '.join(idea.virality_drivers)}
**Share Trigger**: {idea.share_trigger}
**For**: {idea.target_persona}{f' | Supports: {idea.linked_big_idea}' if idea.linked_big_idea else ''}

**How to make it**:
{_bullets(idea.how_to_make)}
""")
    return f"""
## Content Insight: Key Contents of Virality
{ci.overview}

### Virality Principles
{_bullets(ci.virality_principles)}

## Viral Content Ideas
{"".join(ideas)}"""


def media_strategy_markdown(s: MediaStrategyResult) -> str:
    persona_blocks = []
    for p in s.persona_strategies:
        funnel_parts = []
        for f in p.funnel_breakdown:
            channels = "\n".join(
                f"- **{cs.category}**: {cs.strategy}" for cs in f.channel_strategies
            )
            kpi_lines = f"- **KPI**: {f.kpi}\n"
            media = kpi_media_line(f.kpi_media_plan)
            if media:
                kpi_lines += f"- **Recommended media**: {media}\n"
                quality = "; ".join(
                    f"{m.media}: {m.quality_target}" for m in f.kpi_media_plan.media if m.quality_target
                )
                if quality:
                    kpi_lines += f"- **Quality targets**: {quality}\n"
            funnel_parts.append(f"\n**{f.stage}** ({f.objective})\n{kpi_lines}{channels}\n")
        funnel = "\n".join(funnel_parts)
        programmatic = "\n".join(
            f"- {g.concept_name}: {g.data_triggers} -> {g.real_life_application}"
            for g in p.programmatic_ideas
        )
        persona_blocks.append(f"""
### {p.persona_name}
{p.overview}
**Leveraging**: {p.matched_big_idea}
**Key Moments**: {', '.join(p.matched_moments)}

**Funnel Strategy**:
{funnel}

**Programmatic Ideas**:
{programmatic}
""")

    persona_section = "\n\n---\n\n".join(persona_blocks)
    budget = budget_markdown(s)
    blueprint = "\n".join(
        f"### {t.channel}\nRole: {t.role}\nFormats: {', '.join(t.formats)}"
        for t in s.tactical_blueprint
    )
    targeting = "\n".join(
        f"**{t.channel}**: {t.targeting.demographics} | {', '.join(t.targeting.affinities)}"
        for t in s.tactical_blueprint
    )

    return f"""
# Media Strategy & Approach

## Persona Strategies
{persona_section}

## Media Mix & Budget
{budget}

## Tactical Blueprint
{blueprint}

## Media Targeting
{targeting}
{content_insight_markdown(s.content_insight)}
    """
