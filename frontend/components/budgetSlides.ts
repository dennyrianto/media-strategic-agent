import type PptxGenJS from 'pptxgenjs';
import { MediaStrategyResult } from '../types';

interface DeckColors {
  primary: string;
  accent: string;
  light: string;
}

const STAGES = ['Awareness', 'Consideration', 'Trial', 'Conversion'] as const;

/**
 * Adds, after the flight plan:
 *  1. Budget Allocation by Funnel  (each channel's split + whole campaign by funnel stage)
 *  2. Budget by Campaign Phase     (each phase's share, and every channel's share inside it)
 *  3. KPI & Recommended Media      (one slide per persona)
 * All numbers come from the server (budgetPlan / kpiMediaPlan), already adding up to 100%.
 * Strategies saved before these existed simply get no extra slides.
 */
export function addBudgetSlides(
  pres: PptxGenJS,
  strategy: MediaStrategyResult,
  colors: DeckColors,
  masterName = 'MASTER_SLIDE',
): void {
  const head = (text: string, align: 'left' | 'center' = 'left') => ({
    text,
    options: { bold: true, fill: { color: colors.primary }, color: 'FFFFFF', fontSize: 9, align, valign: 'middle' as const },
  });
  const label = (text: string) => ({ text, options: { bold: true, fontSize: 8, fill: { color: colors.light }, valign: 'middle' as const } });
  const cell = (text: string, bold = false) => ({ text, options: { fontSize: 8, bold, align: 'center' as const, valign: 'middle' as const } });
  const total = (text: string) => ({ text, options: { fontSize: 8, bold: true, align: 'center' as const, valign: 'middle' as const, fill: { color: colors.light } } });
  const title = (slide: PptxGenJS.Slide, text: string) =>
    slide.addText(text, { x: 0.5, y: 0.8, w: 9, fontSize: 24, bold: true, color: colors.primary });
  const withAmount = (pct: number, amount?: string) => (amount ? `${pct}%\n${amount}` : `${pct}%`);

  const plan = strategy.budgetPlan;

  if (plan?.channels?.length) {
    // --- 1. Budget by funnel ---------------------------------------------------
    const s1 = pres.addSlide({ masterName });
    title(s1, 'Budget Allocation by Funnel');
    if (plan.totalDisplay) {
      s1.addText(`Total budget: ${plan.totalDisplay}`, { x: 6.5, y: 0.85, w: 3, align: 'right', fontSize: 12, bold: true, color: colors.accent });
    }
    const rows: any[][] = [[head('Channel'), head('Share', 'center'), head('Amount', 'center'), ...STAGES.map(st => head(st, 'center'))]];
    plan.channels.forEach(ch => {
      rows.push([
        label(ch.channel),
        cell(`${ch.percentage}%`, true),
        cell(ch.amountDisplay ?? '-'),
        ...STAGES.map(st => {
          const f = ch.funnel.find(x => x.stage === st);
          return cell(f ? `${f.percentage}%` : '-');
        }),
      ]);
    });
    rows.push([
      total('Whole campaign'),
      total(`${plan.channels.reduce((n, c) => n + c.percentage, 0)}%`),
      total(plan.totalDisplay ?? '-'),
      ...STAGES.map(st => {
        const f = plan.funnel.find(x => x.stage === st);
        return total(f ? withAmount(f.percentage, f.amountDisplay) : '-');
      }),
    ]);
    s1.addTable(rows, { x: 0.5, y: 1.5, w: 9, colW: [2.7, 0.8, 1.0, 1.125, 1.125, 1.125, 1.125], border: { color: 'cbd5e1', pt: 0.5 } });
    s1.addText('Each channel row shows how that channel\'s own budget splits across the funnel (adds up to 100%).', {
      x: 0.5, y: 5.2, w: 9, fontSize: 8, italic: true, color: '6b7280',
    });

    // --- 2. Budget by phase -------------------------------------------------------
    if (plan.phases?.length) {
      const s2 = pres.addSlide({ masterName });
      title(s2, 'Budget by Campaign Phase');
      const phaseCols = plan.phases.length;
      const first = 2.2;
      const w = (9 - first) / phaseCols;
      const prow: any[][] = [[
        head('Channel'),
        ...plan.phases.map(p => head(`${p.name}\n${withAmount(p.percentage, p.amountDisplay).replace('\n', ' · ')} of budget`, 'center')),
      ]];
      plan.channels.forEach((ch, c) => {
        prow.push([
          label(ch.channel),
          ...plan.phases.map(p => cell(withAmount(p.channels[c]?.percentage ?? 0, p.channels[c]?.amountDisplay))),
        ]);
      });
      prow.push([total('Phase total'), ...plan.phases.map(p => total(`${p.channels.reduce((n, c) => n + c.percentage, 0)}%`))]);
      s2.addTable(prow, { x: 0.5, y: 1.5, w: 9, colW: [first, ...plan.phases.map(() => w)], border: { color: 'cbd5e1', pt: 0.5 } });
      s2.addText('Each phase column shows how that phase\'s budget is shared between channels (adds up to 100%).', {
        x: 0.5, y: 5.2, w: 9, fontSize: 8, italic: true, color: '6b7280',
      });
      if (plan.notes?.length) {
        s2.addText(plan.notes.join('  '), { x: 0.5, y: 4.6, w: 9, h: 0.5, fontSize: 7, color: '92400e', valign: 'bottom' });
      }
    }
  }

  // --- 3. KPI & recommended media, one slide per persona ---------------------------
  strategy.personaStrategies?.forEach(ps => {
    const stages = (ps.funnelBreakdown ?? []).filter(fb => fb.kpiMediaPlan?.media?.length);
    if (!stages.length) return;
    const slide = pres.addSlide({ masterName });
    title(slide, `KPIs & Recommended Media: ${ps.personaName}`);
    const rows: any[][] = [[head('Stage'), head('KPI'), head('Recommended media')]];
    stages.forEach(fb => {
      const p = fb.kpiMediaPlan!;
      const media = p.media
        .map(m => `${m.media} ${m.valueDisplay ?? m.value} (${m.sharePercent ?? ''}%)${m.qualityTarget ? ` - ${m.qualityTarget}` : ''}`)
        .join('\n');
      const foot = `= ${p.targetDisplay ?? p.targetValue} ${p.metric}${p.isUniqueReach ? ' (gross; audiences overlap)' : ''}`;
      rows.push([
        label(fb.stage),
        { text: fb.kpi, options: { fontSize: 8, valign: 'middle' as const } },
        { text: `${media}\n${foot}`, options: { fontSize: 8, valign: 'middle' as const } },
      ]);
    });
    slide.addTable(rows, { x: 0.5, y: 1.5, w: 9, colW: [1.1, 3.0, 4.9], border: { color: 'cbd5e1', pt: 0.5 } });
  });
}
