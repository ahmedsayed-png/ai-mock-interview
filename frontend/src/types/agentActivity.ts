export type AgentActivityEventType =
  | 'GRAPH_STARTED'
  | 'NODE_STARTED'
  | 'NODE_COMPLETED'
  | 'AGENT_THINKING'
  | 'DECISION_MADE'
  | 'TOOL_CALL_STARTED'
  | 'TOOL_CALL_COMPLETED'
  | 'TOOL_CALL_FAILED'
  | 'ROUTE_SELECTED'
  | 'RETRY_STARTED'
  | 'FALLBACK_ACTIVATED'
  | 'MEMORY_CHECKED'
  | 'QUESTION_SELECTED'
  | 'QUESTION_GENERATED'
  | 'ANSWER_EVALUATED'
  | 'INTERVIEW_COMPLETED'
  | 'GRAPH_FAILED';

export interface AgentActivityEvent {
  event_id: string;
  session_id: string;
  trace_id: string;
  parent_event_id?: string | null;
  agent_name: string;
  node_name: string;
  event_type: AgentActivityEventType;
  action_name: string;
  status: 'running' | 'completed' | 'failed' | 'skipped' | 'waiting' | string;
  safe_input_summary?: string | null;
  safe_output_summary?: string | null;
  decision_summary?: string | null;
  selected_route?: string | null;
  tool_name?: string | null;
  started_at?: string | null;
  completed_at?: string | null;
  duration_ms?: number | null;
  error_code?: string | null;
  created_at: string;
}

export interface AgentActivityListResponse {
  session_id: string;
  items: AgentActivityEvent[];
  total: number;
  limit: number;
  offset: number;
}

export interface AgentActivityMetrics {
  session_id: string;
  total_events: number;
  executed_nodes: number;
  tool_calls_count: number;
  tool_success_count: number;
  tool_failure_count: number;
  tool_success_rate: number;
  tool_failure_rate: number;
  successful_operations: number;
  failed_operations: number;
  retry_count: number;
  fallback_count: number;
  avg_node_duration_ms: number;
  total_graph_duration_ms: number;
  active_agent?: string | null;
  current_node?: string | null;
  overall_status: string;
  agent_statuses: Record<string, string>;
  most_frequent_agents: Array<{ agent_name: string; count: number }>;
  slowest_nodes: Array<{ node_name: string; duration_ms: number }>;
}
