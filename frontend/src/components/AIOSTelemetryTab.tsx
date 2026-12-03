import React from 'react';
import {
  Activity,
  CheckCircle2,
  Cpu,
  Database,
  GitBranch,
  MessageSquareWarning,
  Zap,
} from 'lucide-react';
import { BenchmarkResult, ExecutionTelemetry } from '../types/travel';

interface AIOSTelemetryTabProps {
  telemetry: ExecutionTelemetry | null;
  benchmark: BenchmarkResult | null;
  benchmarkRunning: boolean;
  onRunBenchmark: () => void;
}

const STATE_BADGE: Record<string, string> = {
  fresh: 'bg-emerald-50 text-emerald-700 border-emerald-200',
  cached: 'bg-sky-50 text-sky-700 border-sky-200',
  stale: 'bg-amber-50 text-amber-700 border-amber-200',
  empty: 'bg-stone-100 text-stone-400 border-stone-200',
};

export const AIOSTelemetryTab: React.FC<AIOSTelemetryTabProps> = ({
  telemetry,
  benchmark,
  benchmarkRunning,
  onRunBenchmark,
}) => {
  if (!telemetry && !benchmark) {
    return (
      <div className="p-6 text-[13px] text-stone-500">
        发送一次规划请求后，这里将实时展示 AIOS 共享黑板分区状态、4 个并发 Scout 甘特图、ConflictTicket 协商闭环与串并行提速数据。
      </div>
    );
  }

  const maxEndMs = Math.max(1, ...(telemetry?.agent_metrics.map((m) => m.end_ms) ?? [1]));

  return (
    <div className="p-5 space-y-5 overflow-y-auto h-full">
      {/* Summary KPI Strip */}
      {telemetry && (
        <div className="grid grid-cols-2 sm:grid-cols-4 gap-2.5 text-[12px]">
          <div className="p-3 rounded-xl bg-white border border-linen-200">
            <div className="text-stone-400">调度模式</div>
            <div className="text-[15px] font-bold text-forest-800 mt-0.5">
              {telemetry.execution_mode === 'concurrent' ? 'AIOS 并发' : '串行对照'}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-white border border-linen-200">
            <div className="text-stone-400">端到端耗时</div>
            <div className="text-[15px] font-bold text-stone-900 mt-0.5">
              {(telemetry.total_duration_ms / 1000).toFixed(2)} s
            </div>
          </div>
          <div className="p-3 rounded-xl bg-white border border-linen-200">
            <div className="text-stone-400">黑板协商轮次</div>
            <div className="text-[15px] font-bold text-stone-900 mt-0.5">
              {telemetry.negotiation_rounds} 轮 {telemetry.degraded ? '（降级交付）' : ''}
            </div>
          </div>
          <div className="p-3 rounded-xl bg-white border border-linen-200">
            <div className="text-stone-400">分区缓存命中</div>
            <div className="text-[15px] font-bold text-sky-700 mt-0.5">
              {telemetry.cache_hits} 分区 Cached
            </div>
          </div>
        </div>
      )}

      {/* Serial vs Concurrent Speedup Card */}
      <div className="p-4 rounded-xl bg-white border border-linen-200 space-y-3">
        <div className="flex items-center justify-between gap-2">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-stone-900">
            <Zap className="w-4 h-4 text-amber-600" />
            <span>赛题核心指标：并发 vs 串行执行效率对比</span>
          </div>
          <button
            onClick={onRunBenchmark}
            disabled={benchmarkRunning}
            className="inline-flex items-center gap-1.5 px-3 py-1 rounded-lg bg-forest-700 hover:bg-forest-800 disabled:opacity-50 text-white text-[12px]"
          >
            {benchmarkRunning && <Activity className="w-3.5 h-3.5 animate-spin" />}
            <span>{benchmarkRunning ? '基准测试中...' : '一键实测对比'}</span>
          </button>
        </div>

        {benchmark ? (
          <div className="grid grid-cols-3 gap-2.5 text-[12px]">
            <div className="p-2.5 rounded-lg bg-linen-50">
              <div className="text-stone-400">串行总耗时</div>
              <div className="text-[14px] font-bold text-stone-800">
                {(benchmark.serial_total_ms / 1000).toFixed(2)} s
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-forest-50">
              <div className="text-forest-700">AIOS 并发总耗时</div>
              <div className="text-[14px] font-bold text-forest-800">
                {(benchmark.concurrent_total_ms / 1000).toFixed(2)} s
              </div>
            </div>
            <div className="p-2.5 rounded-lg bg-emerald-50 border border-emerald-200">
              <div className="text-emerald-700">耗时缩减 / 倍率</div>
              <div className="text-[14px] font-bold text-emerald-800">
                ↓{benchmark.time_reduction_pct}% ({benchmark.speedup_ratio}x)
              </div>
            </div>
          </div>
        ) : (
          <p className="text-[12px] text-stone-500">
            点击“一键实测对比”，系统将在相同约束与模型下先后以 `serial` 和 `concurrent` 模式调度并计算耗时缩减百分比（赛题要求 ≥ 20%）。
          </p>
        )}
      </div>

      {/* Blackboard Partition Matrix */}
      {telemetry && (
        <div className="p-4 rounded-xl bg-white border border-linen-200 space-y-2.5">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-stone-900">
            <Database className="w-4 h-4 text-forest-700" />
            <span>AIOS MemoryManager 共享黑板分区状态</span>
          </div>
          <div className="grid grid-cols-2 sm:grid-cols-3 gap-2 text-[12px]">
            {telemetry.partitions.map((p) => (
              <div key={p.name} className="p-2.5 rounded-lg border border-linen-200 bg-linen-50/70 space-y-1">
                <div className="flex items-center justify-between gap-1">
                  <span className="font-mono font-semibold text-stone-800">{p.name}</span>
                  <span className={`px-1.5 py-0.5 rounded text-[10.5px] border ${STATE_BADGE[p.state] ?? ''}`}>
                    {p.state === 'cached' ? 'Cached' : p.state}
                  </span>
                </div>
                <div className="text-[11px] text-stone-500">
                  v{p.version} · {p.item_count} 条 · {p.updated_by ?? '-'}
                </div>
              </div>
            ))}
          </div>
        </div>
      )}

      {/* Agent Execution Gantt Chart */}
      {telemetry && (
        <div className="p-4 rounded-xl bg-white border border-linen-200 space-y-3">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-stone-900">
            <Cpu className="w-4 h-4 text-forest-700" />
            <span>AIOS AgentScheduler 调度时间轴（Gantt）</span>
          </div>
          <div className="space-y-2">
            {telemetry.agent_metrics.map((m, idx) => {
              const leftPct = Math.min(95, (m.start_ms / maxEndMs) * 100);
              const widthPct = m.cache_hit ? 4 : Math.max(3, (m.duration_ms / maxEndMs) * 100);
              const barColor = m.cache_hit
                ? 'bg-sky-500'
                : m.layer === 'scout'
                  ? 'bg-forest-700'
                  : m.layer === 'solver'
                    ? 'bg-amber-600'
                    : 'bg-stone-700';
              return (
                <div key={`${m.agent_name}-${idx}`} className="text-[11.5px] space-y-1">
                  <div className="flex items-center justify-between">
                    <span className="font-medium text-stone-800">
                      {m.agent_name}
                      {m.revision_round > 0 ? ` (R${m.revision_round})` : ''}
                    </span>
                    <span className="text-stone-400">
                      {m.cache_hit ? 'Cached 0ms' : `${m.duration_ms.toFixed(0)} ms`} · {m.model_used}
                    </span>
                  </div>
                  <div className="w-full h-2.5 rounded-full bg-linen-100 relative overflow-hidden">
                    <div
                      className={`h-full rounded-full ${barColor}`}
                      style={{ marginLeft: `${leftPct}%`, width: `${widthPct}%` }}
                    />
                  </div>
                </div>
              );
            })}
          </div>
        </div>
      )}

      {/* Bidirectional Pairs & ConflictTickets */}
      {telemetry && (
        <div className="p-4 rounded-xl bg-white border border-linen-200 space-y-3">
          <div className="flex items-center gap-2 text-[13.5px] font-semibold text-stone-900">
            <GitBranch className="w-4 h-4 text-forest-700" />
            <span>双向协作关系与 ConflictTicket 协商记录</span>
          </div>
          <div className="flex flex-wrap gap-1.5">
            {telemetry.bidirectional_pairs.map((pair) => (
              <span
                key={pair}
                className="inline-flex items-center gap-1 px-2.5 py-1 rounded-full bg-forest-50 text-forest-800 border border-forest-100 text-[11.5px]"
              >
                <CheckCircle2 className="w-3 h-3" />
                <span>{pair}</span>
              </span>
            ))}
          </div>

          {telemetry.conflict_tickets.length === 0 ? (
            <div className="text-[12px] text-stone-500">
              本轮规划一次满足全部硬/软约束，未触发打回重采样工单。
            </div>
          ) : (
            <div className="space-y-2">
              {telemetry.conflict_tickets.map((t) => (
                <div
                  key={t.ticket_id}
                  className="p-2.5 rounded-lg bg-amber-50/70 border border-amber-200 text-[12px] space-y-0.5"
                >
                  <div className="flex items-center justify-between font-medium text-amber-900">
                    <span className="inline-flex items-center gap-1">
                      <MessageSquareWarning className="w-3.5 h-3.5" />
                      {t.source_agent} → {t.target_agent} ({t.severity})
                    </span>
                    <span className="text-[11px]">
                      Round {t.round_num} · {t.resolved ? '已闭环' : '未解决'}
                    </span>
                  </div>
                  <div className="text-stone-700">{t.reason}</div>
                  <div className="text-stone-500">处理动作：{t.suggested_action}</div>
                </div>
              ))}
            </div>
          )}
        </div>
      )}
    </div>
  );
};
