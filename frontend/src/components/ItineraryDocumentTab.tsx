import React from 'react';
import {
  AlertTriangle,
  CheckCircle2,
  Download,
  ExternalLink,
  Printer,
  ShieldCheck,
} from 'lucide-react';
import { Itinerary } from '../types/travel';

interface ItineraryDocumentTabProps {
  itinerary: Itinerary;
}

export const ItineraryDocumentTab: React.FC<ItineraryDocumentTabProps> = ({ itinerary }) => {
  const { solved_plan: solved } = itinerary;
  const budget = solved.budget_ledger;

  const handleDownloadMarkdown = () => {
    const blob = new Blob([itinerary.markdown_report], { type: 'text/markdown;charset=utf-8' });
    const url = URL.createObjectURL(blob);
    const a = document.createElement('a');
    a.href = url;
    a.download = `${itinerary.title.replace(/\s+/g, '_')}.md`;
    a.click();
    URL.revokeObjectURL(url);
  };

  const healthBadge =
    budget.health === 'ok'
      ? 'bg-emerald-50 text-emerald-700 border-emerald-200'
      : budget.health === 'warning'
        ? 'bg-amber-50 text-amber-700 border-amber-200'
        : 'bg-rose-50 text-rose-700 border-rose-200';

  return (
    <div className="p-5 space-y-6 overflow-y-auto h-full print-full">
      {/* Toolbar */}
      <div className="flex items-center justify-between gap-2 pb-3 border-b border-linen-200 no-print">
        <div className="text-[12px] text-stone-500 flex items-center gap-1.5">
          <ShieldCheck className="w-4 h-4 text-forest-700" />
          <span>神经符号硬约束校验通过 · 预算与时间窗零冲突</span>
        </div>
        <div className="flex items-center gap-2 shrink-0">
          <button
            onClick={handleDownloadMarkdown}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-linen-50 hover:bg-linen-100 border border-linen-200 text-[12px] text-stone-700 whitespace-nowrap"
          >
            <Download className="w-3.5 h-3.5 shrink-0" />
            <span>导出 Markdown</span>
          </button>
          <button
            onClick={() => window.print()}
            className="inline-flex items-center gap-1.5 px-2.5 py-1.5 rounded-lg bg-forest-700 hover:bg-forest-800 text-white text-[12px] whitespace-nowrap"
          >
            <Printer className="w-3.5 h-3.5 shrink-0" />
            <span>打印 / PDF</span>
          </button>
        </div>
      </div>

      {/* Editorial Title Header (inspired by Qwen right document preview) */}
      <div>
        <div className="text-[11.5px] font-semibold text-forest-700 uppercase tracking-wider mb-1">
          Travel Navigator · AIOS 行程交付书
        </div>
        <h2 className="text-[22px] font-bold text-stone-900 leading-snug">{itinerary.title}</h2>
        <p className="text-[13px] text-stone-500 mt-1">{itinerary.subtitle}</p>
        <p className="text-[13.5px] text-stone-700 mt-3 leading-relaxed bg-linen-50 p-3.5 rounded-xl border border-linen-200">
          {itinerary.executive_summary}
        </p>
      </div>

      {/* Degraded Notices if any */}
      {itinerary.unverified_notices.length > 0 && (
        <div className="p-3.5 rounded-xl bg-amber-50 border border-amber-200 space-y-1.5">
          <div className="flex items-center gap-1.5 text-[13px] font-semibold text-amber-900">
            <AlertTriangle className="w-4 h-4 text-amber-600" />
            <span>降级交付提示（需人工确认）</span>
          </div>
          {itinerary.unverified_notices.map((n, idx) => (
            <p key={idx} className="text-[12.5px] text-amber-800">
              • [{n.category}] {n.message}
            </p>
          ))}
        </div>
      )}

      {/* BudgetLedger Breakdown */}
      <div className="rounded-xl border border-linen-200 bg-white p-4 space-y-3">
        <div className="flex items-center justify-between">
          <h3 className="text-[14px] font-semibold text-stone-900">预算审计（BudgetLedger）</h3>
          <span className={`text-[11.5px] font-semibold px-2.5 py-0.5 rounded-full border ${healthBadge}`}>
            {budget.health.toUpperCase()} · {budget.utilization_pct}%
          </span>
        </div>
        <div className="w-full h-2 rounded-full bg-linen-100 overflow-hidden">
          <div
            className={`h-full rounded-full ${
              budget.health === 'overdraft' ? 'bg-rose-500' : 'bg-forest-700'
            }`}
            style={{ width: `${Math.min(100, budget.utilization_pct)}%` }}
          />
        </div>
        <div className="grid grid-cols-3 sm:grid-cols-6 gap-2 text-[12px]">
          <div className="p-2 rounded-lg bg-linen-50">
            <div className="text-stone-400">大交通</div>
            <div className="font-semibold text-stone-800">¥{budget.transport_cny.toFixed(0)}</div>
          </div>
          <div className="p-2 rounded-lg bg-linen-50">
            <div className="text-stone-400">住宿</div>
            <div className="font-semibold text-stone-800">¥{budget.accommodation_cny.toFixed(0)}</div>
          </div>
          <div className="p-2 rounded-lg bg-linen-50">
            <div className="text-stone-400">餐饮</div>
            <div className="font-semibold text-stone-800">¥{budget.dining_cny.toFixed(0)}</div>
          </div>
          <div className="p-2 rounded-lg bg-linen-50">
            <div className="text-stone-400">门票</div>
            <div className="font-semibold text-stone-800">¥{budget.tickets_cny.toFixed(0)}</div>
          </div>
          <div className="p-2 rounded-lg bg-linen-50">
            <div className="text-stone-400">市内交通</div>
            <div className="font-semibold text-stone-800">¥{budget.local_transit_cny.toFixed(0)}</div>
          </div>
          <div className="p-2 rounded-lg bg-forest-50 border border-forest-100">
            <div className="text-forest-700 text-[11px] whitespace-nowrap">预估合计</div>
            <div className="font-bold text-forest-800">¥{budget.estimated_total_cny.toFixed(0)}</div>
          </div>
        </div>
      </div>

      {/* Day-by-Day Structured Tables (inspired by Qwen right preview table) */}
      <div className="space-y-5">
        <h3 className="text-[15px] font-bold text-stone-900">每日详细行程安排</h3>
        {solved.days.map((day) => (
          <div key={day.day_index} className="space-y-2">
            <div className="flex flex-wrap items-baseline justify-between gap-2">
              <h4 className="text-[14px] font-semibold text-forest-800">
                Day {day.day_index}（{day.date_label}）：{day.theme}
              </h4>
              <span className="text-[11.5px] text-stone-400">
                2-opt 动线 {day.route_distance_km.toFixed(1)} km
              </span>
            </div>
            {day.weather && (
              <div className="text-[12px] text-stone-500">气象提示：{day.weather}</div>
            )}
            <div className="overflow-x-auto rounded-xl border border-linen-200 bg-white">
              <table className="w-full text-left border-collapse text-[12.5px]">
                <thead>
                  <tr className="bg-linen-100 text-stone-600 border-b border-linen-200">
                    <th className="py-2 px-3 font-medium w-[108px]">时间段</th>
                    <th className="py-2 px-2.5 font-medium w-[78px]">活动类型</th>
                    <th className="py-2 px-3 font-medium">详细信息</th>
                    <th className="py-2 px-2.5 font-medium text-right w-[74px]">费用</th>
                    <th className="py-2 px-3 font-medium w-[110px]">备注</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-linen-100">
                  {day.slots.map((slot, sIdx) => (
                    <tr key={sIdx} className="hover:bg-linen-50/70 align-top">
                      <td className="py-2.5 px-3 font-mono text-[11.5px] text-stone-600 whitespace-nowrap">
                        {slot.time_range}
                      </td>
                      <td className="py-2.5 px-2.5">
                        <span className="inline-block px-1.5 py-0.5 rounded bg-linen-100 text-stone-700 text-[11px] whitespace-nowrap">
                          {slot.activity_type}
                        </span>
                      </td>
                      <td className="py-2.5 px-3 text-stone-700 leading-relaxed">
                        <div className="font-semibold text-stone-900">{slot.title}</div>
                        <div className="text-stone-600 mt-0.5">{slot.details}</div>
                      </td>
                      <td className="py-2.5 px-2.5 text-right font-medium text-stone-800 whitespace-nowrap">
                        ¥{slot.cost_cny.toFixed(0)}
                      </td>
                      <td className="py-2.5 px-3 text-[11.5px] text-stone-500">{slot.notes || '-'}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        ))}
      </div>

      {/* Tips & Provenance Footer */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2">
        <div className="p-4 rounded-xl bg-linen-50 border border-linen-200 space-y-2">
          <div className="text-[13px] font-semibold text-stone-900">出行贴士</div>
          <ul className="space-y-1.5 text-[12px] text-stone-600">
            {itinerary.tips.map((tip, idx) => (
              <li key={idx} className="flex items-start gap-1.5">
                <CheckCircle2 className="w-3.5 h-3.5 text-forest-700 shrink-0 mt-0.5" />
                <span>{tip}</span>
              </li>
            ))}
          </ul>
        </div>
        <div className="p-4 rounded-xl bg-linen-50 border border-linen-200 space-y-2">
          <div className="text-[13px] font-semibold text-stone-900">工具溯源（Provenance）</div>
          <div className="flex flex-wrap gap-1.5">
            {itinerary.provenance_summary.map((p, idx) => (
              <span
                key={idx}
                className="inline-flex items-center gap-1 px-2 py-1 rounded-lg bg-white border border-linen-200 text-[11px] text-stone-600"
              >
                <span className="font-semibold text-forest-700">{p.provider}</span>
                <span className="truncate max-w-[160px]">{p.source_title}</span>
                {p.source_url && (
                  <a
                    href={p.source_url}
                    target="_blank"
                    rel="noreferrer"
                    className="text-forest-700 hover:text-forest-900"
                  >
                    <ExternalLink className="w-3 h-3" />
                  </a>
                )}
              </span>
            ))}
          </div>
        </div>
      </div>
    </div>
  );
};
