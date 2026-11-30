import React from 'react';
import { BudgetPlan, ChannelBudget, FunnelStageName, KpiMediaPlan, StageShare } from '../types';

/**
 * Budget-by-funnel, budget-by-phase and KPI "recommended media" pieces for step 6.
 * All numbers come from the server (budgetPlan / kpiMediaPlan), already adding up
 * to exactly 100%, so nothing here does arithmetic. Every piece renders nothing
 * when its data is missing (strategies saved before these existed).
 */

// Same colours the funnel badges already use in step 6.
const STAGE_BAR: Record<FunnelStageName, string> = {
  Awareness: 'bg-blue-500',
  Consideration: 'bg-purple-500',
  Trial: 'bg-amber-500',
  Conversion: 'bg-emerald-500',
};
const STAGE_TEXT: Record<FunnelStageName, string> = {
  Awareness: 'text-blue-700',
  Consideration: 'text-purple-700',
  Trial: 'text-amber-700',
  Conversion: 'text-emerald-700',
};

const StackedBar: React.FC<{ stages: StageShare[]; height?: string }> = ({ stages, height = 'h-2' }) => (
  <div className={`flex ${height} rounded-full overflow-hidden bg-slate-100`}>
    {stages.filter(s => s.percentage > 0).map(s => (
      <div key={s.stage} className={STAGE_BAR[s.stage]} style={{ width: `${s.percentage}%` }} title={`${s.stage} ${s.percentage}%`} />
    ))}
  </div>
);

/** Top of the Budget Allocation card: the whole budget by funnel stage. */
export const FunnelBudgetSummary: React.FC<{ plan?: BudgetPlan }> = ({ plan }) => {
  if (!plan?.funnel?.length) return null;
  return (
    <div className="mb-6 pb-6 border-b border-slate-100" data-testid="funnel-budget-summary">
      <div className="flex items-baseline justify-between mb-2">
        <div className="text-[11px] font-bold uppercase tracking-wider text-slate-500">Budget by funnel stage</div>
        {plan.totalDisplay && <div className="text-xs text-slate-500">Total <span className="font-bold text-slate-800">{plan.totalDisplay}</span></div>}
      </div>
      <StackedBar stages={plan.funnel} height="h-3" />
      <div className="grid grid-cols-2 md:grid-cols-4 gap-3 mt-3">
        {plan.funnel.map(f => (
          <div key={f.stage} className="rounded-lg border border-slate-100 bg-slate-50 px-3 py-2">
            <div className="flex items-center gap-1.5 text-[11px] font-bold uppercase tracking-wide text-slate-500">
              <span className={`w-2 h-2 rounded-full ${STAGE_BAR[f.stage]}`} />{f.stage}
            </div>
            <div className={`text-lg font-bold ${STAGE_TEXT[f.stage]}`}>{f.percentage}%</div>
            {f.amountDisplay && <div className="text-xs text-slate-500">{f.amountDisplay}</div>}
          </div>
        ))}
      </div>
    </div>
  );
};

/** Under each channel in the Budget Allocation card: its amount and funnel split. */
export const ChannelFunnelSplit: React.FC<{ channel?: ChannelBudget }> = ({ channel }) => {
  if (!channel?.funnel?.length) return null;
  return (
    <div className="mt-2" data-testid="channel-funnel-split">
      <StackedBar stages={channel.funnel} height="h-1.5" />
      <div className="flex flex-wrap items-center gap-x-3 gap-y-0.5 mt-1 text-[11px] text-slate-500">
        {channel.amountDisplay && <span className="font-bold text-slate-700">{channel.amountDisplay}</span>}
        {channel.funnel.filter(f => f.percentage > 0).map(f => (
          <span key={f.stage} className="flex items-center gap-1">
            <span className={`w-1.5 h-1.5 rounded-full ${STAGE_BAR[f.stage]}`} />{f.stage} {f.percentage}%
          </span>
        ))}
      </div>
    </div>
  );
};

/** Flight-plan column header: this phase's share of the total budget. */
export const PhaseHeaderBudget: React.FC<{ plan?: BudgetPlan; phaseIndex: number }> = ({ plan, phaseIndex }) => {
  const phase = plan?.phases?.[phaseIndex];
  if (!phase) return null;
  return (
    <div className="mt-2 inline-flex items-center gap-1 px-2 py-0.5 rounded bg-indigo-50 text-indigo-700 text-[11px] font-bold normal-case tracking-normal">
      {phase.percentage}% of budget{phase.amountDisplay ? ` · ${phase.amountDisplay}` : ''}
    </div>
  );
};

/** Flight-plan first column: this channel's total share. */
export const ChannelRowBudget: React.FC<{ plan?: BudgetPlan; channelIndex: number }> = ({ plan, channelIndex }) => {
  const ch = plan?.channels?.[channelIndex];
  if (!ch) return null;
  return (
    <div className="mt-1 text-[11px] font-normal text-slate-500">
      {ch.percentage}% of total{ch.amountDisplay ? ` · ${ch.amountDisplay}` : ''}
    </div>
  );
};

/** Percentage badge inside a flight-plan cell: this channel's share of THIS phase. */
export const PhaseCellPercent: React.FC<{ plan?: BudgetPlan; phaseIndex: number; channelIndex: number }> = ({ plan, phaseIndex, channelIndex }) => {
  const cell = plan?.phases?.[phaseIndex]?.channels?.[channelIndex];
  if (!cell) return null;
  return <span className="ml-auto pl-2 font-bold">{cell.percentage}%</span>;
};

/** Amount line inside a flight-plan cell. */
export const PhaseCellAmount: React.FC<{ plan?: BudgetPlan; phaseIndex: number; channelIndex: number }> = ({ plan, phaseIndex, channelIndex }) => {
  const cell = plan?.phases?.[phaseIndex]?.channels?.[channelIndex];
  if (!cell?.amountDisplay) return null;
  return <div className="mt-1 text-[10px] opacity-70">{cell.amountDisplay} of this phase</div>;
};

/** Last row of the flight-plan table: every phase column adds up to 100%. */
export const PhaseTotalsRow: React.FC<{ plan?: BudgetPlan }> = ({ plan }) => {
  if (!plan?.phases?.length) return null;
  return (
    <tr className="bg-slate-50 border-t-2 border-slate-200" data-testid="phase-totals-row">
      <td className="px-4 py-3 font-bold text-slate-700 border-r border-slate-100">Phase total</td>
      {plan.phases.map((p, i) => (
        <td key={i} className="px-4 py-3 border-l border-slate-100 text-xs">
          <span className="font-bold text-slate-800">{p.channels.reduce((sum, c) => sum + c.percentage, 0)}%</span>
          {p.amountDisplay && <span className="text-slate-500"> · {p.amountDisplay}</span>}
        </td>
      ))}
    </tr>
  );
};

/** Short notes explaining anything the server had to fill in (e.g. a channel with no flight activity). */
export const BudgetNotes: React.FC<{ plan?: BudgetPlan }> = ({ plan }) => {
  if (!plan?.notes?.length) return null;
  return (
    <div className="px-6 py-3 border-t border-slate-100 bg-amber-50/60 text-xs text-amber-800 space-y-1" data-testid="budget-notes">
      {plan.notes.map((n, i) => <div key={i}>{n}</div>)}
    </div>
  );
};

/** Under a funnel stage's KPI: the recommended media and each one's part of the target. */
export const KpiMediaPlanView: React.FC<{ plan?: KpiMediaPlan }> = ({ plan }) => {
  if (!plan?.media?.length || !plan.targetDisplay) return null;
  return (
    <div className="mt-3" data-testid="kpi-media-plan">
      <div className="text-[10px] font-bold uppercase tracking-wider text-slate-400 mb-1.5">Recommended media</div>
      <div className="flex flex-wrap items-stretch gap-2">
        {plan.media.map((m, i) => (
          <div key={i} className="px-3 py-1.5 bg-white border border-slate-200 rounded-lg shadow-sm">
            <div className="text-xs font-bold text-slate-800">
              {m.media} <span className="text-indigo-600">{m.valueDisplay}</span>
              <span className="ml-1 font-normal text-slate-400">{m.sharePercent}%</span>
            </div>
            {m.qualityTarget && <div className="text-[10px] text-slate-500 mt-0.5">{m.qualityTarget}</div>}
          </div>
        ))}
        <div className="self-center text-xs font-bold text-slate-700">= {plan.targetDisplay} {plan.metric}</div>
      </div>
      {plan.isUniqueReach && (
        <div className="text-[10px] text-slate-400 mt-1.5">
          Gross reach by platform: audiences overlap, so unique reach will be lower than the total.
        </div>
      )}
    </div>
  );
};
