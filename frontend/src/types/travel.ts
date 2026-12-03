export type ExecutionMode = 'concurrent' | 'serial';

export interface ProvenanceRecord {
  provider: string;
  source_title: string;
  source_url?: string | null;
  fetched_at: string;
  confidence: number;
}

export interface GeoPoint {
  lat: number;
  lng: number;
  address: string;
  city: string;
}

export interface ScheduleSlot {
  time_range: string;
  activity_type: string;
  title: string;
  details: string;
  cost_cny: number;
  notes: string;
  poi_name?: string | null;
  geo?: GeoPoint | null;
  provenance: ProvenanceRecord[];
}

export interface DayPlan {
  day_index: number;
  date_label: string;
  city: string;
  theme: string;
  weather: string;
  slots: ScheduleSlot[];
  route_distance_km: number;
}

export interface RouteWaypoint {
  day_index: number;
  order: number;
  name: string;
  category: 'origin' | 'stay' | 'attraction' | 'dining' | 'transit';
  city: string;
  lat: number;
  lng: number;
  time_range: string;
  cost_cny: number;
  provider: string;
}

export interface BudgetLedger {
  total_budget_cny: number;
  transport_cny: number;
  accommodation_cny: number;
  dining_cny: number;
  tickets_cny: number;
  local_transit_cny: number;
  reserve_cny: number;
  estimated_total_cny: number;
  remaining_cny: number;
  utilization_pct: number;
  health: 'ok' | 'warning' | 'overdraft';
  notes: string[];
}

export interface SolvedPlan {
  feasible: boolean;
  title_hint: string;
  city_sequence: Array<{ city: string; days: number }>;
  days: DayPlan[];
  waypoints: RouteWaypoint[];
  budget_ledger: BudgetLedger;
  hard_checks: Record<string, boolean>;
  solver_notes: string[];
}

export interface UnverifiedNotice {
  category: string;
  message: string;
  requires_human_confirmation: boolean;
}

export interface Itinerary {
  title: string;
  subtitle: string;
  executive_summary: string;
  city_route_summary: string;
  markdown_report: string;
  solved_plan: SolvedPlan;
  unverified_notices: UnverifiedNotice[];
  tips: string[];
  provenance_summary: ProvenanceRecord[];
  generated_at: string;
}

export interface PartitionSnapshot {
  name: string;
  version: number;
  state: 'empty' | 'fresh' | 'cached' | 'stale';
  updated_by?: string | null;
  updated_at?: string | null;
  item_count: number;
}

export interface AgentRunMetric {
  agent_name: string;
  layer: 'intent' | 'scout' | 'solver' | 'critic' | 'narrator';
  status: string;
  model_used: string;
  start_ms: number;
  end_ms: number;
  duration_ms: number;
  cache_hit: boolean;
  tool_calls: number;
  revision_round: number;
  note: string;
}

export interface ConflictTicket {
  ticket_id: string;
  source_agent: string;
  target_agent: string;
  target_category: string;
  severity: 'hard' | 'soft';
  reason: string;
  numeric_deficit_cny?: number | null;
  suggested_action: string;
  round_num: number;
  resolved: boolean;
}

export interface ExecutionTelemetry {
  run_id: string;
  execution_mode: ExecutionMode;
  aios_runtime_mode: string;
  total_duration_ms: number;
  negotiation_rounds: number;
  degraded: boolean;
  cache_hits: number;
  agent_metrics: AgentRunMetric[];
  partitions: PartitionSnapshot[];
  conflict_tickets: ConflictTicket[];
  bidirectional_pairs: string[];
}

export interface BenchmarkResult {
  prompt: string;
  provider_mode: string;
  serial_total_ms: number;
  concurrent_total_ms: number;
  speedup_ratio: number;
  time_reduction_pct: number;
  meets_competition_target: boolean;
}

export interface SessionSummary {
  id: string;
  title: string;
  destination: string;
  created_at: string;
  updated_at: string;
}

export interface ChatMessage {
  id?: number;
  role: 'user' | 'assistant';
  content: string;
  created_at?: string;
}

export interface TravelRequestPayload {
  prompt: string;
  destination?: string;
  origin?: string;
  days?: number;
  budget_cny?: number;
  travelers?: number;
  preferences?: string[];
  execution_mode: ExecutionMode;
  model_preset?: string;
}

export interface HealthInfo {
  status: string;
  aios_runtime_mode: string;
  llm_provider: string;
  coordinator_model: string;
  specialist_model: string;
  tools: string[];
  amap_configured: boolean;
  web_search_enabled: boolean;
}

export interface LiveEventEntry {
  id: string;
  event: string;
  message: string;
}
