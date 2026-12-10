import { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import {
  Activity,
  Cpu,
  KeyRound,
  RefreshCw,
  Server,
  Settings2,
  ShieldAlert,
  TrendingUp,
} from 'lucide-react';
import { ApiError } from '../services/api';
import { apiManagementApi } from '../services/apiManagementApi';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { formatDate } from '../utils/formatters';

function healthBadgeVariant(status: string): 'default' | 'primary' | 'success' | 'warning' | 'danger' {
  if (status === 'healthy') return 'success';
  if (status === 'degraded' || status === 'cooldown') return 'warning';
  if (status === 'exhausted' || status === 'disabled' || status === 'unavailable') return 'danger';
  return 'default';
}

export function ApiManagementPage() {
  const queryClient = useQueryClient();
  const [warningPct, setWarningPct] = useState(80);
  const [criticalPct, setCriticalPct] = useState(90);
  const [stopPct, setStopPct] = useState(95);
  const [maxRetries, setMaxRetries] = useState(3);
  const [providerPriority, setProviderPriority] = useState('gemini,openai');
  const [modelFallbackOrder, setModelFallbackOrder] = useState('');
  const [configSavedMsg, setConfigSavedMsg] = useState<string | null>(null);

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['api-management-overview'],
    queryFn: () => apiManagementApi.getOverview(),
    refetchInterval: 10_000,
    retry: (count, err) => !(err instanceof ApiError && (err.status === 401 || err.status === 403)) && count < 1,
  });

  useEffect(() => {
    if (!data?.config) return;
    setWarningPct(data.config.warning_pct);
    setCriticalPct(data.config.critical_pct);
    setStopPct(data.config.stop_pct);
    setMaxRetries(data.config.max_retries);
    setProviderPriority(data.config.provider_priority.join(','));
    setModelFallbackOrder(data.config.model_fallback_order.join(','));
  }, [data?.config]);

  const toggleKeyMutation = useMutation({
    mutationFn: ({ keyId, enabled }: { keyId: string; enabled: boolean }) =>
      apiManagementApi.updateKey(keyId, { enabled }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['api-management-overview'] });
    },
  });

  const saveConfigMutation = useMutation({
    mutationFn: () =>
      apiManagementApi.updateConfig({
        warning_pct: warningPct,
        critical_pct: criticalPct,
        stop_pct: stopPct,
        max_retries: maxRetries,
        provider_priority: providerPriority.split(',').map((s) => s.trim()).filter(Boolean),
        model_fallback_order: modelFallbackOrder.split(',').map((s) => s.trim()).filter(Boolean),
      }),
    onSuccess: () => {
      setConfigSavedMsg('Router configuration updated.');
      queryClient.invalidateQueries({ queryKey: ['api-management-overview'] });
    },
  });

  const isAuthDenied = isError && error instanceof ApiError && (error.status === 401 || error.status === 403);

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <KeyRound className="w-6 h-6 text-brand-primary" />
            API Management &amp; Token Budget Router
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Multi-API-key health, shared quota groups, provider failover, and token budget governance.
          </p>
        </div>

        <Button type="button" size="sm" variant="outline" onClick={() => refetch()}>
          <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
          Refresh
        </Button>
      </div>

      {isAuthDenied ? (
        <Card className="p-6 border-red-500/40 bg-red-500/10">
          <div className="flex items-start gap-3">
            <ShieldAlert className="w-6 h-6 text-red-400 shrink-0" />
            <div>
              <h2 className="text-base font-semibold text-red-200">HR Admin Access Required (HTTP 403)</h2>
              <p className="text-sm text-red-300 mt-1">
                API key routing controls and token budget dashboards require <code className="font-mono">HR_ADMIN</code> permissions (<code className="font-mono">governance:read</code>).
              </p>
            </div>
          </div>
        </Card>
      ) : isLoading ? (
        <Card className="p-8 text-center text-sm text-slate-400">Loading API router health &amp; usage...</Card>
      ) : isError || !data ? (
        <Card className="p-6 border-red-500/40 bg-red-500/10 text-sm text-red-300">
          Failed to load API Management data: {error instanceof Error ? error.message : 'Unknown error'}
        </Card>
      ) : (
        <>
          {/* 1. Provider Overview */}
          <div data-testid="api-provider-overview" className="grid grid-cols-1 md:grid-cols-3 gap-4">
            {data.providers.map((p) => (
              <Card key={p.provider} className="p-4 space-y-2">
                <div className="flex items-center justify-between">
                  <span className="text-sm font-bold text-white uppercase flex items-center gap-2">
                    <Server className="w-4 h-4 text-brand-primary" />
                    {p.provider}
                  </span>
                  <Badge variant={healthBadgeVariant(p.health)}>{p.health}</Badge>
                </div>
                <p className="text-xs text-slate-400">
                  Models: <span className="text-slate-200">{p.active_models.join(', ')}</span>
                </p>
                <div className="grid grid-cols-3 gap-2 pt-1 text-xs">
                  <div>
                    <p className="text-slate-400">Healthy Keys</p>
                    <p className="font-semibold text-white">{p.healthy_keys}/{p.total_keys}</p>
                  </div>
                  <div>
                    <p className="text-slate-400">Requests</p>
                    <p className="font-semibold text-white">{p.requests_count}</p>
                  </div>
                  <div>
                    <p className="text-slate-400">Tokens</p>
                    <p className="font-semibold text-white">{p.tokens_used.toLocaleString()}</p>
                  </div>
                </div>
                <p className="text-[11px] text-slate-500">
                  Budget: {p.configured_budget ? `${p.configured_budget.toLocaleString()} tokens` : 'Unknown (Provider-managed)'}
                </p>
              </Card>
            ))}
          </div>

          {/* 2. Usage Analytics */}
          <Card data-testid="api-usage-analytics">
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <TrendingUp className="w-4 h-4 text-brand-primary" />
                Usage Analytics
              </CardTitle>
            </CardHeader>
            <div className="grid grid-cols-2 sm:grid-cols-3 lg:grid-cols-6 gap-3 text-xs">
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Prompt Tokens</p>
                <p className="text-lg font-bold text-white mt-1">{data.usage_analytics.total_prompt_tokens.toLocaleString()}</p>
              </div>
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Completion Tokens</p>
                <p className="text-lg font-bold text-white mt-1">{data.usage_analytics.total_completion_tokens.toLocaleString()}</p>
              </div>
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Total Tokens</p>
                <p className="text-lg font-bold text-brand-primary mt-1">{data.usage_analytics.total_tokens.toLocaleString()}</p>
              </div>
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Estimated Cost</p>
                <p className="text-lg font-bold text-emerald-400 mt-1">${data.usage_analytics.estimated_cost_usd.toFixed(4)}</p>
              </div>
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Failed Requests</p>
                <p className="text-lg font-bold text-red-400 mt-1">{data.usage_analytics.failed_requests}</p>
              </div>
              <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                <p className="text-slate-400">Failovers</p>
                <p className="text-lg font-bold text-amber-300 mt-1">{data.usage_analytics.failover_count}</p>
              </div>
            </div>
          </Card>

          {/* 3. API Key Health Table */}
          <Card data-testid="api-key-health">
            <CardHeader>
              <CardTitle className="text-base flex items-center gap-2">
                <Cpu className="w-4 h-4 text-brand-secondary" />
                Managed API Keys (Secrets Masked)
              </CardTitle>
            </CardHeader>
            <div className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-brand-border text-slate-400 uppercase">
                  <tr>
                    <th className="py-2 pr-3">Key ID</th>
                    <th className="py-2 pr-3">Provider / Model</th>
                    <th className="py-2 pr-3">Quota Group</th>
                    <th className="py-2 pr-3">Status</th>
                    <th className="py-2 pr-3">Requests / Success</th>
                    <th className="py-2 pr-3">Tokens (Remaining)</th>
                    <th className="py-2 pr-3">Cooldown</th>
                    <th className="py-2">Action</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-brand-border/50">
                  {data.keys.map((k) => (
                    <tr key={k.key_id} className="text-slate-200">
                      <td className="py-2.5 pr-3 font-mono">
                        {k.key_id} <span className="text-slate-500">({k.masked_preview})</span>
                      </td>
                      <td className="py-2.5 pr-3">
                        <span className="uppercase font-semibold">{k.provider}</span> · {k.model}
                      </td>
                      <td className="py-2.5 pr-3 font-mono text-slate-300">{k.quota_group}</td>
                      <td className="py-2.5 pr-3">
                        <Badge variant={healthBadgeVariant(k.health_status)}>{k.health_status}</Badge>
                      </td>
                      <td className="py-2.5 pr-3">
                        {k.requests_count} ({k.success_rate}%)
                      </td>
                      <td className="py-2.5 pr-3">
                        {k.estimated_tokens_used.toLocaleString()}{' '}
                        <span className="text-slate-400">
                          ({k.estimated_tokens_remaining != null ? k.estimated_tokens_remaining.toLocaleString() : 'Unknown'})
                        </span>
                      </td>
                      <td className="py-2.5 pr-3">
                        {k.cooldown_remaining_seconds > 0 ? `${k.cooldown_remaining_seconds}s` : 'Ready'}
                      </td>
                      <td className="py-2.5">
                        <Button
                          type="button"
                          size="sm"
                          variant={k.enabled ? 'outline' : 'primary'}
                          disabled={toggleKeyMutation.isPending}
                          onClick={() => toggleKeyMutation.mutate({ keyId: k.key_id, enabled: !k.enabled })}
                        >
                          {k.enabled ? 'Disable' : 'Enable'}
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </Card>

          {/* 4. Admin Controls & Routing Activity Timeline */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="lg:col-span-5 space-y-3">
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <Settings2 className="w-4 h-4 text-brand-primary" />
                  Router &amp; Budget Controls
                </CardTitle>
              </CardHeader>

              <div className="grid grid-cols-2 gap-3 text-xs">
                <label className="space-y-1">
                  <span className="text-slate-400">Warning %</span>
                  <input
                    type="number"
                    value={warningPct}
                    onChange={(e) => setWarningPct(Number(e.target.value))}
                    className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400">Critical %</span>
                  <input
                    type="number"
                    value={criticalPct}
                    onChange={(e) => setCriticalPct(Number(e.target.value))}
                    className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400">Stop Routing %</span>
                  <input
                    type="number"
                    value={stopPct}
                    onChange={(e) => setStopPct(Number(e.target.value))}
                    className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                  />
                </label>
                <label className="space-y-1">
                  <span className="text-slate-400">Max Retries</span>
                  <input
                    type="number"
                    value={maxRetries}
                    onChange={(e) => setMaxRetries(Number(e.target.value))}
                    className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                  />
                </label>
              </div>

              <label className="block space-y-1 text-xs">
                <span className="text-slate-400">Provider Priority (comma-separated)</span>
                <input
                  type="text"
                  value={providerPriority}
                  onChange={(e) => setProviderPriority(e.target.value)}
                  className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                />
              </label>

              <label className="block space-y-1 text-xs">
                <span className="text-slate-400">Model Fallback Order</span>
                <input
                  type="text"
                  value={modelFallbackOrder}
                  onChange={(e) => setModelFallbackOrder(e.target.value)}
                  className="w-full rounded bg-brand-dark border border-brand-border px-2.5 py-1.5 text-white"
                />
              </label>

              {configSavedMsg && <p className="text-xs text-emerald-400">{configSavedMsg}</p>}

              <Button
                type="button"
                size="sm"
                onClick={() => saveConfigMutation.mutate()}
                isLoading={saveConfigMutation.isPending}
              >
                Save Router Configuration
              </Button>
            </Card>

            <Card className="lg:col-span-7 space-y-3">
              <CardHeader>
                <CardTitle className="text-base flex items-center gap-2">
                  <Activity className="w-4 h-4 text-brand-primary" />
                  Live Routing Activity ({data.routing_activity.length})
                </CardTitle>
              </CardHeader>

              <div data-testid="api-routing-timeline" className="space-y-2 max-h-80 overflow-y-auto pr-1 text-xs">
                {data.routing_activity.length === 0 ? (
                  <p className="text-slate-400 py-6 text-center">No routing events recorded yet.</p>
                ) : (
                  data.routing_activity.map((ev) => (
                    <div
                      key={ev.event_id}
                      className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border space-y-1"
                    >
                      <div className="flex items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <Badge variant="primary">{ev.event_type}</Badge>
                          <span className="font-semibold text-white">{ev.agent_name}</span>
                          {ev.key_id && <span className="font-mono text-slate-400">{ev.key_id}</span>}
                        </div>
                        <Badge variant={healthBadgeVariant(ev.status === 'completed' ? 'healthy' : ev.status === 'failed' ? 'disabled' : 'degraded')}>
                          {ev.status}
                        </Badge>
                      </div>
                      {ev.decision_summary && <p className="text-slate-300">{ev.decision_summary}</p>}
                      {ev.safe_output_summary && <p className="text-slate-400">{ev.safe_output_summary}</p>}
                      <p className="text-[11px] text-slate-500">{formatDate(ev.created_at)}</p>
                    </div>
                  ))
                )}
              </div>
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
