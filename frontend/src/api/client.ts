import {
  BenchmarkResult,
  HealthInfo,
  Itinerary,
  SessionSummary,
  TravelRequestPayload,
  ExecutionTelemetry,
} from '../types/travel';

export interface SSEHandlers {
  onEvent: (event: string, data: Record<string, unknown>) => void;
  onComplete: (itinerary: Itinerary, telemetry: ExecutionTelemetry) => void;
  onError: (message: string) => void;
}

export async function fetchHealth(): Promise<HealthInfo> {
  const res = await fetch('/api/v1/health');
  if (!res.ok) throw new Error('无法获取后端健康状态');
  return res.json();
}

export async function listSessions(q = ''): Promise<SessionSummary[]> {
  const res = await fetch(`/api/v1/sessions?q=${encodeURIComponent(q)}`);
  if (!res.ok) throw new Error('获取历史规划失败');
  const data = await res.json();
  return data.sessions ?? [];
}

export async function createSession(title = '新旅行规划'): Promise<SessionSummary> {
  const res = await fetch('/api/v1/sessions', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify({ title }),
  });
  if (!res.ok) throw new Error('创建会话失败');
  const data = await res.json();
  return data.session;
}

export async function fetchSessionDetail(sessionId: string) {
  const res = await fetch(`/api/v1/sessions/${sessionId}`);
  if (!res.ok) throw new Error('加载会话详情失败');
  const data = await res.json();
  return data.session;
}

export async function deleteSession(sessionId: string): Promise<void> {
  await fetch(`/api/v1/sessions/${sessionId}`, { method: 'DELETE' });
}

export async function runBenchmark(payload: TravelRequestPayload): Promise<BenchmarkResult> {
  const res = await fetch('/api/v1/benchmark', {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });
  if (!res.ok) throw new Error('串并行基准测试执行失败');
  const data = await res.json();
  return data.benchmark;
}

export async function streamPlan(
  sessionId: string,
  payload: TravelRequestPayload,
  handlers: SSEHandlers
): Promise<void> {
  const res = await fetch(`/api/v1/sessions/${sessionId}/plan/stream`, {
    method: 'POST',
    headers: { 'Content-Type': 'application/json' },
    body: JSON.stringify(payload),
  });

  if (!res.ok || !res.body) {
    const errText = await res.text();
    handlers.onError(errText || '规划流式请求失败');
    return;
  }

  const reader = res.body.getReader();
  const decoder = new TextDecoder('utf-8');
  let buffer = '';

  const dispatchChunk = (rawEvent: string) => {
    const lines = rawEvent.split('\n');
    let eventName = 'message';
    let dataLine = '';
    for (const line of lines) {
      if (line.startsWith('event:')) {
        eventName = line.slice(6).trim();
      } else if (line.startsWith('data:')) {
        dataLine += line.slice(5).trim();
      }
    }
    if (!dataLine) return;
    try {
      const parsed = JSON.parse(dataLine) as { data?: Record<string, unknown> };
      const body = parsed.data ?? {};
      handlers.onEvent(eventName, body);
      if (eventName === 'itinerary_ready') {
        handlers.onComplete(
          body.itinerary as unknown as Itinerary,
          body.telemetry as unknown as ExecutionTelemetry
        );
      } else if (eventName === 'error') {
        handlers.onError(String(body.message || '执行出现错误'));
      }
    } catch {
      // Ignore malformed chunk
    }
  };

  while (true) {
    const { done, value } = await reader.read();
    if (done) break;
    buffer += decoder.decode(value, { stream: true });
    const parts = buffer.split('\n\n');
    buffer = parts.pop() ?? '';
    for (const part of parts) {
      if (part.trim()) dispatchChunk(part);
    }
  }
  if (buffer.trim()) {
    dispatchChunk(buffer);
  }
}
