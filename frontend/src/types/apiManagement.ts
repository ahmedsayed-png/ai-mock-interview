export interface ProviderOverviewItem {
  provider: string;
  active_models: string[];
  health: string;
  available: boolean;
  healthy_keys: number;
  total_keys: number;
  configured_budget?: number | null;
  tokens_used: number;
  requests_count: number;
}

export interface ManagedKeyItem {
  key_id: string;
  masked_preview: string;
  provider: string;
  model: string;
  quota_group: string;
  enabled: boolean;
  health_status: string;
  requests_count: number;
  successful_requests: number;
  failed_requests: number;
  rate_limit_count: number;
  success_rate: number;
  prompt_tokens_used: number;
  completion_tokens_used: number;
  estimated_tokens_used: number;
  configured_token_budget?: number | null;
  estimated_tokens_remaining?: number | null;
  utilization_pct?: number | null;
  quota_source: string;
  avg_latency_ms: number;
  estimated_cost_usd: number;
  daily_usage_estimate: number;
  last_used_at?: string | null;
  cooldown_remaining_seconds: number;
  last_error?: string | null;
}

export interface RoutingTimelineItem {
  event_id: string;
  event_type: string;
  agent_name: string;
  key_id?: string | null;
  provider?: string | null;
  model?: string | null;
  quota_group?: string | null;
  status: string;
  action_name: string;
  decision_summary?: string | null;
  safe_output_summary?: string | null;
  duration_ms?: number | null;
  error_code?: string | null;
  created_at: string;
}

export interface ApiManagementOverview {
  providers: ProviderOverviewItem[];
  keys: ManagedKeyItem[];
  quota_groups: Array<{
    quota_group: string;
    provider: string;
    exhausted: boolean;
    cooldown_active: boolean;
    estimated_tokens_used: number;
    configured_token_budget?: number | null;
  }>;
  usage_analytics: {
    total_prompt_tokens: number;
    total_completion_tokens: number;
    total_tokens: number;
    estimated_cost_usd: number;
    failed_requests: number;
    failover_count: number;
    usage_by_agent: Record<string, { requests: number; tokens: number; failures: number }>;
    usage_by_provider: Record<string, { requests: number; tokens: number; cost_usd: number }>;
    usage_by_session: Record<string, { requests: number; tokens: number }>;
  };
  routing_activity: RoutingTimelineItem[];
  config: {
    warning_pct: number;
    critical_pct: number;
    stop_pct: number;
    max_retries: number;
    cooldown_seconds: number;
    provider_priority: string[];
    model_fallback_order: string[];
  };
}
