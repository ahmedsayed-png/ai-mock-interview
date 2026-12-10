import { useQuery, useMutation, useQueryClient } from '@tanstack/react-query';
import { ShieldCheck, ShieldAlert, CheckCircle2, XCircle, Cpu, FileText } from 'lucide-react';
import { ApiError, apiRequest } from '../services/api';

function isAuthError(err: unknown): boolean {
  return err instanceof ApiError && (err.status === 401 || err.status === 403);
}

function getAuthErrorMessage(err: unknown): string {
  if (err instanceof ApiError && err.status === 401) {
    return 'Authentication required (HTTP 401). Provide a valid X-API-Key or Bearer token with HR_ADMIN permissions.';
  }
  return 'Access denied (HTTP 403). HR_ADMIN permissions (approvals, LLM metrics, audit logs) are required to view this data.';
}

interface ApprovalItem {
  id: string;
  session_id: string;
  action_type: string;
  target_doctype: string;
  payload?: Record<string, unknown>;
  status: string;
  requested_by: string;
  reviewed_by?: string;
  created_at: string;
}

interface LlmMetricsResponse {
  summary: {
    total_calls: number;
    total_tokens: number;
    total_estimated_cost_usd: number;
    average_latency_ms: number;
  };
}

interface AuditLogItem {
  id: string;
  event_type: string;
  actor: string;
  action: string;
  status: string;
  session_id?: string;
  created_at: string;
}

export function GovernancePage() {
  const queryClient = useQueryClient();

  const approvalsQuery = useQuery({
    queryKey: ['approvals'],
    queryFn: () => apiRequest<{ items: ApprovalItem[] }>('/api/v1/approvals'),
    retry: (failureCount, err) => !isAuthError(err) && failureCount < 1,
  });

  const metricsQuery = useQuery({
    queryKey: ['llm-metrics'],
    queryFn: () => apiRequest<LlmMetricsResponse>('/api/v1/metrics/llm'),
    retry: (failureCount, err) => !isAuthError(err) && failureCount < 1,
  });

  const auditQuery = useQuery({
    queryKey: ['audit-logs'],
    queryFn: () => apiRequest<{ items: AuditLogItem[] }>('/api/v1/audit-logs?limit=20'),
    retry: (failureCount, err) => !isAuthError(err) && failureCount < 1,
  });

  const decideMutation = useMutation({
    mutationFn: ({ id, approve }: { id: string; approve: boolean }) =>
      apiRequest(`/api/v1/approvals/${id}/decide`, {
        method: 'POST',
        body: JSON.stringify({ approve }),
      }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['approvals'] });
      queryClient.invalidateQueries({ queryKey: ['audit-logs'] });
    },
  });

  const approvals = approvalsQuery.data?.items ?? [];
  const summary = metricsQuery.data?.summary;
  const audits = auditQuery.data?.items ?? [];

  const authError =
    (approvalsQuery.isError && isAuthError(approvalsQuery.error) && approvalsQuery.error) ||
    (metricsQuery.isError && isAuthError(metricsQuery.error) && metricsQuery.error) ||
    (auditQuery.isError && isAuthError(auditQuery.error) && auditQuery.error) ||
    null;

  return (
    <div className="space-y-8">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2">
          <ShieldCheck className="w-6 h-6 text-brand-primary" />
          Governance, Approvals & AI Observability
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Human-in-the-loop ERPNext recruitment approvals, LLM token/cost telemetry, and unified audit logs.
        </p>
      </div>

      {authError && (
        <div
          role="alert"
          className="rounded-xl bg-amber-500/10 border border-amber-500/30 p-4 flex items-start gap-3 text-sm text-amber-200"
        >
          <ShieldAlert className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
          <div>
            <p className="font-semibold text-amber-300">Restricted Governance Area</p>
            <p className="text-xs text-amber-200/90 mt-1">{getAuthErrorMessage(authError)}</p>
          </div>
        </div>
      )}

      {/* LLM Metrics Summary */}
      {metricsQuery.isError ? (
        <div className="rounded-xl bg-brand-surface border border-brand-border p-4 text-xs text-slate-400">
          {isAuthError(metricsQuery.error)
            ? 'LLM metrics unavailable: HR_ADMIN or SYSTEM_SERVICE permissions (metrics:read) required.'
            : `Failed to load LLM metrics: ${metricsQuery.error instanceof Error ? metricsQuery.error.message : 'Unknown error'}`}
        </div>
      ) : (
        <div className="grid grid-cols-1 sm:grid-cols-4 gap-4">
          <div className="p-4 rounded-xl bg-brand-surface border border-brand-border">
            <div className="flex items-center gap-2 text-xs text-slate-400"><Cpu className="w-4 h-4" /> Total LLM Calls</div>
            <div className="text-2xl font-bold text-white mt-1">{summary?.total_calls ?? 0}</div>
          </div>
          <div className="p-4 rounded-xl bg-brand-surface border border-brand-border">
            <div className="text-xs text-slate-400">Total Tokens</div>
            <div className="text-2xl font-bold text-white mt-1">{summary?.total_tokens ?? 0}</div>
          </div>
          <div className="p-4 rounded-xl bg-brand-surface border border-brand-border">
            <div className="text-xs text-slate-400">Estimated Cost (USD)</div>
            <div className="text-2xl font-bold text-emerald-400 mt-1">${(summary?.total_estimated_cost_usd ?? 0).toFixed(4)}</div>
          </div>
          <div className="p-4 rounded-xl bg-brand-surface border border-brand-border">
            <div className="text-xs text-slate-400">Avg Latency</div>
            <div className="text-2xl font-bold text-white mt-1">{summary?.average_latency_ms ?? 0} ms</div>
          </div>
        </div>
      )}

      {/* Pending Human Approvals */}
      <div className="rounded-xl bg-brand-surface border border-brand-border p-5 space-y-4">
        <h2 className="text-lg font-semibold text-white">ERPNext Recruitment Approvals</h2>
        {approvalsQuery.isError ? (
          <p className="text-sm text-amber-300">
            {isAuthError(approvalsQuery.error)
              ? 'Access denied: HR_ADMIN permissions (approval:decide) are required to view approval requests.'
              : `Failed to load approval requests: ${approvalsQuery.error instanceof Error ? approvalsQuery.error.message : 'Unknown error'}`}
          </p>
        ) : approvalsQuery.isLoading ? (
          <p className="text-sm text-slate-400">Loading approval requests...</p>
        ) : approvals.length === 0 ? (
          <p className="text-sm text-slate-400">No approval requests recorded yet.</p>
        ) : (
          <div className="space-y-3">
            {approvals.map((req) => (
              <div key={req.id} className="p-4 rounded-lg bg-brand-dark/60 border border-brand-border flex flex-col sm:flex-row sm:items-center justify-between gap-3">
                <div>
                  <div className="text-sm font-medium text-white">
                    {req.action_type} <span className="text-slate-400">({req.target_doctype})</span>
                  </div>
                  <div className="text-xs text-slate-400 mt-0.5">
                    Session: {req.session_id} • Status: <span className="uppercase font-semibold text-slate-200">{req.status}</span>
                  </div>
                </div>
                {req.status === 'pending' && (
                  <div className="flex items-center gap-2">
                    <button
                      onClick={() => decideMutation.mutate({ id: req.id, approve: true })}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-emerald-600 hover:bg-emerald-500 text-white text-xs font-medium"
                    >
                      <CheckCircle2 className="w-3.5 h-3.5" /> Approve
                    </button>
                    <button
                      onClick={() => decideMutation.mutate({ id: req.id, approve: false })}
                      className="inline-flex items-center gap-1 px-3 py-1.5 rounded-lg bg-rose-600 hover:bg-rose-500 text-white text-xs font-medium"
                    >
                      <XCircle className="w-3.5 h-3.5" /> Reject
                    </button>
                  </div>
                )}
              </div>
            ))}
          </div>
        )}
      </div>

      {/* Recent Audit Logs */}
      <div className="rounded-xl bg-brand-surface border border-brand-border p-5 space-y-3">
        <h2 className="text-lg font-semibold text-white flex items-center gap-2">
          <FileText className="w-4 h-4 text-brand-primary" /> Recent Audit Logs
        </h2>
        {auditQuery.isError ? (
          <p className="text-sm text-amber-300">
            {isAuthError(auditQuery.error)
              ? 'Access denied: HR_ADMIN or SYSTEM_SERVICE permissions (audit:read) are required to view audit logs.'
              : `Failed to load audit logs: ${auditQuery.error instanceof Error ? auditQuery.error.message : 'Unknown error'}`}
          </p>
        ) : auditQuery.isLoading ? (
          <p className="text-sm text-slate-400">Loading audit logs...</p>
        ) : audits.length === 0 ? (
          <p className="text-sm text-slate-400">No audit events recorded yet.</p>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-xs text-slate-300">
              <thead className="text-slate-400 border-b border-brand-border">
                <tr>
                  <th className="py-2 pr-4">Event</th>
                  <th className="py-2 pr-4">Action</th>
                  <th className="py-2 pr-4">Actor</th>
                  <th className="py-2 pr-4">Status</th>
                  <th className="py-2">Session</th>
                </tr>
              </thead>
              <tbody>
                {audits.map((a) => (
                  <tr key={a.id} className="border-b border-brand-border/40">
                    <td className="py-2 pr-4 font-mono">{a.event_type}</td>
                    <td className="py-2 pr-4">{a.action}</td>
                    <td className="py-2 pr-4">{a.actor}</td>
                    <td className="py-2 pr-4">{a.status}</td>
                    <td className="py-2 font-mono text-slate-400">{a.session_id || '-'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </div>
    </div>
  );
}
