import React from 'react';
import { Activity, FileText, Map as MapIcon, X } from 'lucide-react';
import {
  BenchmarkResult,
  ExecutionTelemetry,
  Itinerary,
  RouteWaypoint,
} from '../types/travel';
import { AIOSTelemetryTab } from './AIOSTelemetryTab';
import { InteractiveMapTab } from './InteractiveMapTab';
import { ItineraryDocumentTab } from './ItineraryDocumentTab';

export type WorkspaceTab = 'document' | 'map' | 'aios';

interface WorkspacePanelProps {
  open: boolean;
  activeTab: WorkspaceTab;
  onTabChange: (tab: WorkspaceTab) => void;
  onClose: () => void;
  itinerary: Itinerary | null;
  telemetry: ExecutionTelemetry | null;
  benchmark: BenchmarkResult | null;
  benchmarkRunning: boolean;
  onRunBenchmark: () => void;
  focusedWaypoint: RouteWaypoint | null;
}

export const WorkspacePanel: React.FC<WorkspacePanelProps> = ({
  open,
  activeTab,
  onTabChange,
  onClose,
  itinerary,
  telemetry,
  benchmark,
  benchmarkRunning,
  onRunBenchmark,
  focusedWaypoint,
}) => {
  if (!open) return null;

  const tabs: Array<{ id: WorkspaceTab; label: string; icon: React.FC<{ className?: string }> }> = [
    { id: 'document', label: '详细行程文档', icon: FileText },
    { id: 'map', label: '互动路线地图', icon: MapIcon },
    { id: 'aios', label: 'AIOS 黑板监控', icon: Activity },
  ];

  return (
    <section className="w-full lg:w-[50%] xl:w-[48%] shrink-0 border-l border-linen-200 bg-linen-50 flex flex-col h-full min-h-0">
      <div className="px-4 py-2.5 border-b border-linen-200 bg-white flex items-center justify-between gap-2 no-print">
        <div className="flex items-center gap-1">
          {tabs.map((tab) => {
            const Icon = tab.icon;
            const active = activeTab === tab.id;
            return (
              <button
                key={tab.id}
                onClick={() => onTabChange(tab.id)}
                className={`inline-flex items-center gap-1.5 px-3 py-1.5 rounded-lg text-[12.5px] font-medium transition-colors ${
                  active
                    ? 'bg-forest-700 text-white shadow-sm'
                    : 'text-stone-600 hover:bg-linen-100 hover:text-stone-900'
                }`}
              >
                <Icon className="w-3.5 h-3.5" />
                <span>{tab.label}</span>
              </button>
            );
          })}
        </div>

        <button
          onClick={onClose}
          title="关闭右侧面板"
          className="p-1.5 rounded-lg text-stone-400 hover:text-stone-700 hover:bg-linen-100"
        >
          <X className="w-4 h-4" />
        </button>
      </div>

      <div className="flex-1 min-h-0 overflow-hidden">
        {activeTab === 'document' &&
          (itinerary ? (
            <ItineraryDocumentTab itinerary={itinerary} />
          ) : (
            <div className="p-8 text-[13px] text-stone-500">
              行程生成完成后，将在此展示出版级每日详细行程表格、预算审计与 Markdown/PDF 导出面板。
            </div>
          ))}

        {activeTab === 'map' &&
          (itinerary ? (
            <InteractiveMapTab
              solvedPlan={itinerary.solved_plan}
              focusedWaypoint={focusedWaypoint}
            />
          ) : (
            <div className="p-8 text-[13px] text-stone-500">
              行程生成完成后，这里将按天展示 2-opt 优化路线折线与景点详情气泡。
            </div>
          ))}

        {activeTab === 'aios' && (
          <AIOSTelemetryTab
            telemetry={telemetry}
            benchmark={benchmark}
            benchmarkRunning={benchmarkRunning}
            onRunBenchmark={onRunBenchmark}
          />
        )}
      </div>
    </section>
  );
};
