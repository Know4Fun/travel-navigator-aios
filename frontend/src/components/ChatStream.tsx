import React, { useRef, useEffect, useState } from 'react';
import {
  AlertTriangle,
  ArrowUp,
  CheckCircle2,
  FileText,
  Loader2,
  Mic,
  MicOff,
  Sparkles,
} from 'lucide-react';
import { useSpeechInput } from '../hooks/useSpeechInput';
import {
  ChatMessage,
  ExecutionMode,
  ExecutionTelemetry,
  Itinerary,
  LiveEventEntry,
  RouteWaypoint,
  TravelRequestPayload,
} from '../types/travel';
import { RouteOverviewCard } from './RouteOverviewCard';

interface ChatStreamProps {
  messages: ChatMessage[];
  itinerary: Itinerary | null;
  telemetry: ExecutionTelemetry | null;
  isPlanning: boolean;
  liveEvents: LiveEventEntry[];
  executionMode: ExecutionMode;
  modelPreset: string;
  onSendFollowup: (payload: TravelRequestPayload) => void;
  onOpenWorkspaceTab: (tab: 'document' | 'map' | 'aios') => void;
  onFocusWaypoint: (wp: RouteWaypoint) => void;
}

export const ChatStream: React.FC<ChatStreamProps> = ({
  messages,
  itinerary,
  telemetry,
  isPlanning,
  liveEvents,
  executionMode,
  modelPreset,
  onSendFollowup,
  onOpenWorkspaceTab,
  onFocusWaypoint,
}) => {
  const [input, setInput] = useState('');
  const bottomRef = useRef<HTMLDivElement | null>(null);

  const { listening, toggleListening } = useSpeechInput((text) => {
    setInput(text);
  });

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, liveEvents, itinerary, isPlanning]);

  const handleSubmit = () => {
    const trimmed = input.trim();
    if (!trimmed || isPlanning) return;
    setInput('');
    onSendFollowup({
      prompt: trimmed,
      execution_mode: executionMode,
      model_preset: modelPreset === 'default' ? undefined : modelPreset,
    });
  };

  return (
    <div className="flex-1 flex flex-col min-h-0">
      <div className="flex-1 overflow-y-auto px-5 py-6 space-y-5">
        <div className="max-w-2xl mx-auto space-y-5">
          {messages.map((msg, idx) => {
            if (msg.role === 'user') {
              return (
                <div key={idx} className="flex justify-end">
                  <div className="max-w-[82%] px-4 py-3 rounded-2xl rounded-tr-sm bg-forest-700 text-white text-[13.5px] leading-relaxed shadow-sm">
                    {msg.content}
                  </div>
                </div>
              );
            }

            const isLatestAssistant = idx === messages.length - 1;
            return (
              <div key={idx} className="space-y-4">
                {/* Inline RouteOverviewCard (inspired by 问点点) */}
                {isLatestAssistant && itinerary && (
                  <RouteOverviewCard
                    itinerary={itinerary}
                    onExpandMap={() => onOpenWorkspaceTab('map')}
                    onOpenDocument={() => onOpenWorkspaceTab('document')}
                    onFocusWaypoint={onFocusWaypoint}
                  />
                )}

                {/* Concise Summary + Clickable Document Card (inspired by Qwen Chat) */}
                <div className="bg-white rounded-2xl border border-linen-200 p-4 space-y-3 shadow-sm">
                  <div className="flex items-center justify-between gap-2 text-[12px] text-stone-500">
                    <span className="inline-flex items-center gap-1.5 font-medium text-forest-700">
                      <Sparkles className="w-3.5 h-3.5" />
                      行程总览与 AIOS 执行摘要
                    </span>
                    {telemetry && (
                      <button
                        onClick={() => onOpenWorkspaceTab('aios')}
                        className="text-[11.5px] px-2 py-0.5 rounded-full bg-forest-50 text-forest-700 hover:bg-forest-100 transition-colors"
                      >
                        {telemetry.execution_mode === 'concurrent' ? '并发' : '串行'} ·{' '}
                        {(telemetry.total_duration_ms / 1000).toFixed(2)}s ·{' '}
                        {telemetry.cache_hits > 0 ? `缓存复用 ${telemetry.cache_hits} 分区` : `协商 ${telemetry.negotiation_rounds} 轮`}
                      </button>
                    )}
                  </div>

                  <p className="text-[13.5px] text-stone-700 leading-relaxed">{msg.content}</p>

                  {isLatestAssistant && itinerary && itinerary.unverified_notices.length > 0 && (
                    <div className="p-3 rounded-xl bg-amber-50 border border-amber-200 text-[12.5px] text-amber-900 space-y-1">
                      <div className="flex items-center gap-1.5 font-medium">
                        <AlertTriangle className="w-4 h-4 text-amber-600" />
                        <span>以下事项达到协商上限，已降级交付并请人工确认：</span>
                      </div>
                      {itinerary.unverified_notices.map((n, nIdx) => (
                        <div key={nIdx} className="pl-5 text-amber-800">
                          • [{n.category}] {n.message}
                        </div>
                      ))}
                    </div>
                  )}

                  {isLatestAssistant && itinerary && (
                    <button
                      onClick={() => onOpenWorkspaceTab('document')}
                      className="w-full flex items-center justify-between gap-3 p-3 rounded-xl bg-linen-50 hover:bg-linen-100 border border-linen-200 text-left transition-colors group"
                    >
                      <div className="flex items-center gap-3 min-w-0">
                        <div className="w-9 h-9 rounded-lg bg-forest-700 text-white flex items-center justify-center shrink-0">
                          <FileText className="w-4 h-4" />
                        </div>
                        <div className="min-w-0">
                          <div className="text-[13px] font-semibold text-stone-900 truncate group-hover:text-forest-800">
                            {itinerary.title}
                          </div>
                          <div className="text-[11.5px] text-stone-500">
                            {itinerary.solved_plan.days.length} 天详细日程表 · 预算 ¥
                            {itinerary.solved_plan.budget_ledger.estimated_total_cny.toFixed(0)} · 点击右侧展开预览
                          </div>
                        </div>
                      </div>
                      <span className="text-[12px] text-forest-700 font-medium shrink-0">打开文档</span>
                    </button>
                  )}
                </div>
              </div>
            );
          })}

          {/* Live AIOS Blackboard Execution Stream Ticker */}
          {isPlanning && (
            <div className="bg-white rounded-2xl border border-forest-100 shadow-sm p-4 space-y-2.5">
              <div className="flex items-center justify-between">
                <div className="flex items-center gap-2 text-[13px] font-semibold text-forest-800">
                  <Loader2 className="w-4 h-4 animate-spin text-forest-700" />
                  <span>AIOS 黑板多智能体正在协同规划...</span>
                </div>
                <button
                  onClick={() => onOpenWorkspaceTab('aios')}
                  className="text-[11.5px] text-forest-700 hover:underline"
                >
                  查看实时甘特图 →
                </button>
              </div>
              <div className="space-y-1 max-h-40 overflow-y-auto text-[12px] text-stone-600">
                {liveEvents.slice(-6).map((ev) => (
                  <div key={ev.id} className="flex items-center gap-1.5">
                    <CheckCircle2 className="w-3.5 h-3.5 text-emerald-600 shrink-0" />
                    <span className="truncate">{ev.message}</span>
                  </div>
                ))}
              </div>
            </div>
          )}

          <div ref={bottomRef} />
        </div>
      </div>

      {/* Bottom Follow-up Composer (supports multi-turn partial Blackboard cache reuse) */}
      <div className="px-5 pb-4 pt-2 border-t border-linen-200 bg-linen-50/90 no-print">
        <div className="max-w-2xl mx-auto">
          <div className="bg-white rounded-2xl border border-linen-200 shadow-sm px-3.5 py-2.5 flex items-center gap-2 focus-within:border-forest-700">
            <input
              value={input}
              onChange={(e) => setInput(e.target.value)}
              onKeyDown={(e) => {
                if (e.key === 'Enter' && !e.shiftKey) {
                  e.preventDefault();
                  handleSubmit();
                }
              }}
              placeholder="继续追问或局部调整，例如：把餐饮改为素食 / 总预算降到5500元（未受影响分区将命中缓存）..."
              className="flex-1 bg-transparent text-[13px] text-stone-800 placeholder:text-stone-400 focus:outline-none"
            />
            <button
              onClick={toggleListening}
              title={listening ? '停止语音' : '语音追问'}
              className={`p-1.5 rounded-full transition-colors ${
                listening ? 'bg-amber-100 text-amber-700' : 'text-stone-500 hover:bg-linen-100'
              }`}
            >
              {listening ? <MicOff className="w-4 h-4" /> : <Mic className="w-4 h-4" />}
            </button>
            <button
              onClick={handleSubmit}
              disabled={!input.trim() || isPlanning}
              className="w-8 h-8 rounded-full bg-forest-700 hover:bg-forest-800 disabled:bg-stone-300 text-white flex items-center justify-center transition-colors shrink-0"
            >
              <ArrowUp className="w-4 h-4" />
            </button>
          </div>
          <div className="text-center text-[11px] text-stone-400 mt-1.5">
            内容结合实时工具与 AIOS 神经符号约束求解生成，出行前请核对景区官方预约通知
          </div>
        </div>
      </div>
    </div>
  );
};
