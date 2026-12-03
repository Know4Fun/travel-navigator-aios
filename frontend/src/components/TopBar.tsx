import React from 'react';
import {
  Activity,
  Cpu,
  PanelLeft,
  PanelRight,
  Zap,
} from 'lucide-react';
import { ExecutionMode, HealthInfo } from '../types/travel';

interface TopBarProps {
  sidebarCollapsed: boolean;
  onToggleSidebar: () => void;
  rightOpen: boolean;
  onToggleRight: () => void;
  executionMode: ExecutionMode;
  onModeChange: (mode: ExecutionMode) => void;
  modelPreset: string;
  onPresetChange: (preset: string) => void;
  health: HealthInfo | null;
  onOpenBenchmark: () => void;
  benchmarkRunning: boolean;
}

export const TopBar: React.FC<TopBarProps> = ({
  sidebarCollapsed,
  onToggleSidebar,
  rightOpen,
  onToggleRight,
  executionMode,
  onModeChange,
  modelPreset,
  onPresetChange,
  health,
  onOpenBenchmark,
  benchmarkRunning,
}) => {
  return (
    <header className="h-13 shrink-0 px-4 py-2.5 border-b border-linen-200 bg-linen-50/90 backdrop-blur flex items-center justify-between gap-3">
      <div className="flex items-center gap-2.5">
        <button
          onClick={onToggleSidebar}
          title={sidebarCollapsed ? '展开侧边栏' : '收起侧边栏'}
          className="p-1.5 rounded-lg hover:bg-linen-200/70 text-stone-600 transition-colors"
        >
          <PanelLeft className="w-4 h-4" />
        </button>

        <div className="flex items-center gap-1.5 text-[13px] font-medium text-stone-800">
          <Cpu className="w-4 h-4 text-forest-700" />
          <select
            value={modelPreset}
            onChange={(e) => onPresetChange(e.target.value)}
            aria-label="选择模型分层"
            className="bg-transparent text-[13px] font-medium text-stone-800 focus:outline-none cursor-pointer pr-1"
          >
            <option value="default">
              百炼分层 ({health?.coordinator_model ?? 'qwen-plus'} + {health?.specialist_model ?? 'qwen-flash'})
            </option>
            <option value="qwen3-edge">赛题端侧档位 (Qwen3-8B + Qwen3-4B)</option>
            <option value="qwen25-7b">赛题开源档位 (Qwen2.5-7B-Instruct)</option>
          </select>
        </div>

        <span className="hidden md:inline-flex items-center px-2 py-0.5 rounded-full text-[11px] bg-forest-50 text-forest-700 border border-forest-100">
          AIOS: {health?.aios_runtime_mode ?? 'standalone'}
        </span>
      </div>

      <div className="flex items-center gap-2">
        {/* Execution mode segmented pill */}
        <div className="flex items-center bg-linen-100 border border-linen-200 rounded-full p-0.5 text-[12px]">
          <button
            onClick={() => onModeChange('concurrent')}
            className={`px-3 py-1 rounded-full font-medium transition-colors ${
              executionMode === 'concurrent'
                ? 'bg-forest-700 text-white shadow-sm'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            AIOS 并发
          </button>
          <button
            onClick={() => onModeChange('serial')}
            className={`px-3 py-1 rounded-full font-medium transition-colors ${
              executionMode === 'serial'
                ? 'bg-stone-800 text-white shadow-sm'
                : 'text-stone-600 hover:text-stone-900'
            }`}
          >
            串行对照
          </button>
        </div>

        <button
          onClick={onOpenBenchmark}
          disabled={benchmarkRunning}
          className="hidden sm:inline-flex items-center gap-1.5 px-3 py-1.5 rounded-full text-[12px] font-medium bg-white border border-linen-200 hover:border-forest-700 text-stone-700 hover:text-forest-800 transition-colors disabled:opacity-50"
        >
          {benchmarkRunning ? (
            <Activity className="w-3.5 h-3.5 animate-spin text-forest-700" />
          ) : (
            <Zap className="w-3.5 h-3.5 text-amber-600" />
          )}
          <span>{benchmarkRunning ? '测速中...' : '串并行对比'}</span>
        </button>

        <button
          onClick={onToggleRight}
          title={rightOpen ? '收起右侧工作台' : '展开右侧工作台'}
          className={`p-1.5 rounded-lg border transition-colors ${
            rightOpen
              ? 'bg-forest-700 text-white border-forest-700'
              : 'bg-white text-stone-600 border-linen-200 hover:bg-linen-100'
          }`}
        >
          <PanelRight className="w-4 h-4" />
        </button>
      </div>
    </header>
  );
};
