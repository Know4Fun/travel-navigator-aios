import React, { useCallback, useEffect, useState } from 'react';
import {
  createSession,
  deleteSession,
  fetchHealth,
  fetchSessionDetail,
  listSessions,
  runBenchmark,
  streamPlan,
} from './api/client';
import { ChatStream } from './components/ChatStream';
import { Sidebar } from './components/Sidebar';
import { TopBar } from './components/TopBar';
import { WelcomeCanvas } from './components/WelcomeCanvas';
import { WorkspacePanel, WorkspaceTab } from './components/WorkspacePanel';
import {
  BenchmarkResult,
  ChatMessage,
  ExecutionMode,
  ExecutionTelemetry,
  HealthInfo,
  Itinerary,
  LiveEventEntry,
  PartitionSnapshot,
  RouteWaypoint,
  SessionSummary,
  TravelRequestPayload,
} from './types/travel';

function formatEventMessage(event: string, data: Record<string, unknown>): string {
  if (event === 'session_started') {
    return `AIOS 内核就绪 (${data.aios_runtime_mode}) · 模式: ${data.execution_mode}`;
  }
  if (event === 'agent_start') {
    return `调度智能体 ${data.agent_name} 启动...`;
  }
  if (event === 'tool_call') {
    return `${data.agent_name} 调用工具 ${data.tool_name} (${data.provider}${data.city ? ` · ${data.city}` : ''})`;
  }
  if (event === 'agent_done') {
    return `${data.agent_name} 完成写入共享黑板${data.note ? `：${data.note}` : ''}`;
  }
  if (event === 'solver_result') {
    const ledger = data.budget_ledger as { estimated_total_cny?: number; total_budget_cny?: number } | undefined;
    return `SymbolicPlanSolver 求解完成 · 预估 ¥${ledger?.estimated_total_cny ?? '-'} / 预算 ¥${ledger?.total_budget_cny ?? '-'}`;
  }
  if (event === 'conflict_ticket') {
    return `发现冲突工单 [${data.severity}] ${data.source_agent} → ${data.target_agent}：${data.reason}`;
  }
  if (event === 'critic_result') {
    return `ExperienceCritic 软约束审查评分：${data.score}/100`;
  }
  if (event === 'blackboard_update') {
    return '共享黑板分区版本已更新';
  }
  return `${event}`;
}

export const App: React.FC = () => {
  const [health, setHealth] = useState<HealthInfo | null>(null);
  const [sessions, setSessions] = useState<SessionSummary[]>([]);
  const [searchQuery, setSearchQuery] = useState('');
  const [activeSessionId, setActiveSessionId] = useState<string | null>(null);
  const [messages, setMessages] = useState<ChatMessage[]>([]);
  const [itinerary, setItinerary] = useState<Itinerary | null>(null);
  const [telemetry, setTelemetry] = useState<ExecutionTelemetry | null>(null);
  const [benchmark, setBenchmark] = useState<BenchmarkResult | null>(null);
  const [lastPrompt, setLastPrompt] = useState<string>('');

  const [sidebarCollapsed, setSidebarCollapsed] = useState(false);
  const [rightOpen, setRightOpen] = useState(false);
  const [workspaceTab, setWorkspaceTab] = useState<WorkspaceTab>('document');
  const [focusedWaypoint, setFocusedWaypoint] = useState<RouteWaypoint | null>(null);

  const [executionMode, setExecutionMode] = useState<ExecutionMode>('concurrent');
  const [modelPreset, setModelPreset] = useState<string>('default');
  const [isPlanning, setIsPlanning] = useState(false);
  const [benchmarkRunning, setBenchmarkRunning] = useState(false);
  const [liveEvents, setLiveEvents] = useState<LiveEventEntry[]>([]);
  const [errorBanner, setErrorBanner] = useState<string | null>(null);

  const refreshSessions = useCallback(async (q = '') => {
    try {
      const list = await listSessions(q);
      setSessions(list);
    } catch {
      // Ignore transient load error
    }
  }, []);

  useEffect(() => {
    fetchHealth().then(setHealth).catch(() => {});
    refreshSessions();
  }, [refreshSessions]);

  useEffect(() => {
    const timer = setTimeout(() => {
      refreshSessions(searchQuery);
    }, 180);
    return () => clearTimeout(timer);
  }, [searchQuery, refreshSessions]);

  const handleNewChat = () => {
    setActiveSessionId(null);
    setMessages([]);
    setItinerary(null);
    setTelemetry(null);
    setLiveEvents([]);
    setErrorBanner(null);
    setRightOpen(false);
  };

  const handleSelectSession = async (id: string) => {
    try {
      const detail = await fetchSessionDetail(id);
      setActiveSessionId(id);
      setMessages(detail.messages ?? []);
      setItinerary(detail.latest_itinerary ?? null);
      setTelemetry(detail.latest_telemetry ?? null);
      setErrorBanner(null);
      if (detail.latest_itinerary) {
        setRightOpen(true);
        setWorkspaceTab('document');
      }
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : '加载会话失败');
    }
  };

  const handleDeleteSession = async (id: string) => {
    await deleteSession(id);
    if (activeSessionId === id) {
      handleNewChat();
    }
    refreshSessions(searchQuery);
  };

  const submitPlanning = async (payload: TravelRequestPayload) => {
    setErrorBanner(null);
    setIsPlanning(true);
    setLiveEvents([]);
    setLastPrompt(payload.prompt);
    setMessages((prev) => [...prev, { role: 'user', content: payload.prompt }]);

    let sid = activeSessionId;
    try {
      if (!sid) {
        const created = await createSession(payload.prompt.slice(0, 22));
        sid = created.id;
        setActiveSessionId(sid);
      }

      await streamPlan(sid, payload, {
        onEvent: (evName, data) => {
          setLiveEvents((prev) => [
            ...prev,
            {
              id: `${Date.now()}-${Math.random()}`,
              event: evName,
              message: formatEventMessage(evName, data),
            },
          ]);
          if (evName === 'blackboard_update' && Array.isArray(data.partitions)) {
            setTelemetry((prev) => ({
              run_id: prev?.run_id ?? 'live',
              execution_mode: payload.execution_mode,
              aios_runtime_mode: health?.aios_runtime_mode ?? 'standalone',
              total_duration_ms: prev?.total_duration_ms ?? 0,
              negotiation_rounds: prev?.negotiation_rounds ?? 1,
              degraded: prev?.degraded ?? false,
              cache_hits: prev?.cache_hits ?? 0,
              agent_metrics: prev?.agent_metrics ?? [],
              partitions: data.partitions as PartitionSnapshot[],
              conflict_tickets: prev?.conflict_tickets ?? [],
              bidirectional_pairs: prev?.bidirectional_pairs ?? [],
            }));
          }
        },
        onComplete: (finalItinerary, finalTelemetry) => {
          setItinerary(finalItinerary);
          setTelemetry(finalTelemetry);
          setMessages((prev) => [
            ...prev,
            { role: 'assistant', content: finalItinerary.executive_summary },
          ]);
          setIsPlanning(false);
          setRightOpen(true);
          setWorkspaceTab('document');
          refreshSessions(searchQuery);
        },
        onError: (msg) => {
          setErrorBanner(msg);
          setIsPlanning(false);
        },
      });
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : '规划执行出错');
      setIsPlanning(false);
    }
  };

  const handleRunBenchmark = async () => {
    const prompt =
      lastPrompt ||
      '我们两个人想去大理玩5天，预算每人5000元，喜欢自然风光和拍照，不想去人太多的地方';
    setBenchmarkRunning(true);
    setRightOpen(true);
    setWorkspaceTab('aios');
    try {
      const res = await runBenchmark({
        prompt,
        execution_mode: executionMode,
        model_preset: modelPreset === 'default' ? undefined : modelPreset,
      });
      setBenchmark(res);
    } catch (err) {
      setErrorBanner(err instanceof Error ? err.message : '基准测试失败');
    } finally {
      setBenchmarkRunning(false);
    }
  };

  const handleOpenWorkspaceTab = (tab: WorkspaceTab) => {
    setRightOpen(true);
    setWorkspaceTab(tab);
  };

  const handleFocusWaypoint = (wp: RouteWaypoint) => {
    setFocusedWaypoint(wp);
    setRightOpen(true);
    setWorkspaceTab('map');
  };

  return (
    <div className="h-screen w-screen flex overflow-hidden bg-linen-50 text-stone-900">
      <Sidebar
        collapsed={sidebarCollapsed}
        sessions={sessions}
        activeSessionId={activeSessionId}
        searchQuery={searchQuery}
        onSearchChange={setSearchQuery}
        onNewChat={handleNewChat}
        onSelectSession={handleSelectSession}
        onDeleteSession={handleDeleteSession}
        onQuickTheme={(themePrompt) =>
          submitPlanning({
            prompt: themePrompt,
            execution_mode: executionMode,
            model_preset: modelPreset === 'default' ? undefined : modelPreset,
          })
        }
      />

      <div className="flex-1 flex flex-col min-w-0 h-full">
        <TopBar
          sidebarCollapsed={sidebarCollapsed}
          onToggleSidebar={() => setSidebarCollapsed((c) => !c)}
          rightOpen={rightOpen}
          onToggleRight={() => setRightOpen((o) => !o)}
          executionMode={executionMode}
          onModeChange={setExecutionMode}
          modelPreset={modelPreset}
          onPresetChange={setModelPreset}
          health={health}
          onOpenBenchmark={handleRunBenchmark}
          benchmarkRunning={benchmarkRunning}
        />

        {errorBanner && (
          <div className="px-4 py-2 bg-rose-50 border-b border-rose-200 text-rose-800 text-[12.5px] flex items-center justify-between">
            <span>{errorBanner}</span>
            <button onClick={() => setErrorBanner(null)} className="underline text-[12px]">
              关闭
            </button>
          </div>
        )}

        <div className="flex-1 flex min-h-0 overflow-hidden">
          <main className="flex-1 flex flex-col min-w-0 min-h-0">
            {messages.length === 0 && !isPlanning ? (
              <WelcomeCanvas
                executionMode={executionMode}
                modelPreset={modelPreset}
                onSubmit={submitPlanning}
              />
            ) : (
              <ChatStream
                messages={messages}
                itinerary={itinerary}
                telemetry={telemetry}
                isPlanning={isPlanning}
                liveEvents={liveEvents}
                executionMode={executionMode}
                modelPreset={modelPreset}
                onSendFollowup={submitPlanning}
                onOpenWorkspaceTab={handleOpenWorkspaceTab}
                onFocusWaypoint={handleFocusWaypoint}
              />
            )}
          </main>

          <WorkspacePanel
            open={rightOpen}
            activeTab={workspaceTab}
            onTabChange={setWorkspaceTab}
            onClose={() => setRightOpen(false)}
            itinerary={itinerary}
            telemetry={telemetry}
            benchmark={benchmark}
            benchmarkRunning={benchmarkRunning}
            onRunBenchmark={handleRunBenchmark}
            focusedWaypoint={focusedWaypoint}
          />
        </div>
      </div>
    </div>
  );
};

export default App;
