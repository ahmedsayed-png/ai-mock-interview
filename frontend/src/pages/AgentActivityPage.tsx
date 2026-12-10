import { useEffect, useMemo, useState } from 'react';
import { useNavigate, useParams } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  Activity,
  AlertTriangle,
  CheckCircle2,
  Clock,
  Cpu,
  GitBranch,
  RefreshCw,
  Search,
  ShieldAlert,
  Wrench,
  XCircle,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import { useAgentActivityStream } from '../hooks/useAgentActivityStream';
import { AgentActivityEvent } from '../types/agentActivity';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { Button } from '../components/ui/Button';
import { formatDate } from '../utils/formatters';

function statusBadgeVariant(status: string): 'default' | 'primary' | 'success' | 'warning' | 'danger' {
  if (status === 'completed' || status === 'active' || status === 'live') return 'success';
  if (status === 'running' || status === 'reconnecting' || status === 'waiting') return 'warning';
  if (status === 'failed' || status === 'error' || status === 'unauthorized') return 'danger';
  return 'default';
}

export function AgentActivityPage() {
  const { sessionId: routeSessionId } = useParams<{ sessionId?: string }>();
  const navigate = useNavigate();

  const [selectedSessionId, setSelectedSessionId] = useState<string>(routeSessionId || '');
  const [selectedEvent, setSelectedEvent] = useState<AgentActivityEvent | null>(null);

  // Filters
  const [agentFilter, setAgentFilter] = useState('');
  const [eventTypeFilter, setEventTypeFilter] = useState('');
  const [statusFilter, setStatusFilter] = useState('');
  const [toolFilter, setToolFilter] = useState('');
  const [searchQuery, setSearchQuery] = useState('');

  const { data: sessionsData, isLoading: loadingSessions } = useQuery({
    queryKey: ['agent-activity-sessions'],
    queryFn: () => interviewApi.listInterviews({ limit: 50 }),
    staleTime: 15_000,
  });

  const sessions = useMemo(() => sessionsData?.items || [], [sessionsData?.items]);

  useEffect(() => {
    if (routeSessionId) {
      setSelectedSessionId(routeSessionId);
      return;
    }
    if (!selectedSessionId && sessions.length > 0) {
      setSelectedSessionId(sessions[0].session_id);
    }
  }, [routeSessionId, sessions, selectedSessionId]);

  const {
    events,
    metrics,
    connectionState,
    errorMessage,
    isLoading: loadingEvents,
    retry,
  } = useAgentActivityStream(selectedSessionId || undefined);

  const uniqueAgents = useMemo(
    () => Array.from(new Set(events.map((e) => e.agent_name))).sort(),
    [events]
  );
  const uniqueEventTypes = useMemo(
    () => Array.from(new Set(events.map((e) => e.event_type))).sort(),
    [events]
  );
  const uniqueTools = useMemo(
    () => Array.from(new Set(events.map((e) => e.tool_name).filter(Boolean) as string[])).sort(),
    [events]
  );

  const filteredEvents = useMemo(() => {
    const q = searchQuery.trim().toLowerCase();
    return events.filter((ev) => {
      if (agentFilter && ev.agent_name !== agentFilter) return false;
      if (eventTypeFilter && ev.event_type !== eventTypeFilter) return false;
      if (statusFilter && ev.status !== statusFilter) return false;
      if (toolFilter && ev.tool_name !== toolFilter) return false;
      if (q) {
        const hay = [
          ev.agent_name,
          ev.node_name,
          ev.action_name,
          ev.decision_summary || '',
          ev.safe_input_summary || '',
          ev.safe_output_summary || '',
          ev.tool_name || '',
        ]
          .join(' ')
          .toLowerCase();
        if (!hay.includes(q)) return false;
      }
      return true;
    });
  }, [events, agentFilter, eventTypeFilter, statusFilter, toolFilter, searchQuery]);

  const activeSessionObj = sessions.find((s) => s.session_id === selectedSessionId);

  const childEvents = useMemo(() => {
    if (!selectedEvent) return [];
    return events.filter((e) => e.parent_event_id === selectedEvent.event_id);
  }, [events, selectedEvent]);

  const parentEvent = useMemo(() => {
    if (!selectedEvent?.parent_event_id) return null;
    return events.find((e) => e.event_id === selectedEvent.parent_event_id) || null;
  }, [events, selectedEvent]);

  return (
    <div className="space-y-6 animate-fade-in">
      {/* Header & Session Selector */}
      <div className="flex flex-col lg:flex-row lg:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <Activity className="w-6 h-6 text-brand-primary" />
            Agent Activity &amp; Execution Trace
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Real-time LangGraph multi-agent execution, conditional routing decisions, and tool invocations.
          </p>
        </div>

        <div className="flex flex-wrap items-center gap-2.5">
          <select
            data-testid="activity-session-select"
            value={selectedSessionId}
            onChange={(e) => {
              const sid = e.target.value;
              setSelectedSessionId(sid);
              setSelectedEvent(null);
              if (sid) navigate(`/agent-activity/${sid}`);
            }}
            disabled={loadingSessions}
            className="rounded-lg bg-brand-surface border border-brand-border px-3 py-2 text-sm text-white min-w-[260px]"
          >
            <option value="">
              {loadingSessions ? 'Loading sessions...' : 'Select an interview session...'}
            </option>
            {sessions.map((s) => (
              <option key={s.session_id} value={s.session_id}>
                {s.candidate_name} — {s.job_role} ({s.interview_status})
              </option>
            ))}
          </select>

          <Badge variant={statusBadgeVariant(connectionState)}>
            {connectionState === 'live' ? 'SSE Live' : connectionState}
          </Badge>

          <Button type="button" size="sm" variant="outline" onClick={retry} disabled={!selectedSessionId}>
            <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
            Reconnect
          </Button>
        </div>
      </div>

      {/* Empty / Error / Unauthorized States */}
      {!selectedSessionId && !loadingSessions ? (
        <Card className="p-8 text-center">
          <Activity className="w-10 h-10 text-slate-500 mx-auto mb-3" />
          <h2 className="text-lg font-semibold text-white">No Active Interview Session Selected</h2>
          <p className="text-sm text-slate-400 mt-1">
            Create or start an interview session to inspect live LangGraph execution traces.
          </p>
        </Card>
      ) : connectionState === 'unauthorized' ? (
        <Card className="p-6 border-red-500/40 bg-red-500/10">
          <div className="flex items-start gap-3">
            <ShieldAlert className="w-6 h-6 text-red-400 shrink-0" />
            <div>
              <h2 className="text-base font-semibold text-red-200">Access Denied</h2>
              <p className="text-sm text-red-300 mt-1">{errorMessage}</p>
            </div>
          </div>
        </Card>
      ) : connectionState === 'error' && errorMessage ? (
        <Card className="p-6 border-amber-500/40 bg-amber-500/10 flex items-center justify-between gap-4">
          <div className="flex items-start gap-3">
            <AlertTriangle className="w-5 h-5 text-amber-400 shrink-0 mt-0.5" />
            <div>
              <h2 className="text-sm font-semibold text-amber-200">Stream Connection Issue</h2>
              <p className="text-xs text-amber-300 mt-0.5">{errorMessage}</p>
            </div>
          </div>
          <Button type="button" size="sm" onClick={retry}>
            <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
            Retry
          </Button>
        </Card>
      ) : null}

      {selectedSessionId && connectionState !== 'unauthorized' && (
        <>
          {/* A. Live Execution Overview */}
          <div data-testid="activity-overview" className="grid grid-cols-2 md:grid-cols-4 xl:grid-cols-6 gap-3">
            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Session</p>
              <p className="text-sm font-semibold text-white truncate mt-1">
                {activeSessionObj ? `${activeSessionObj.candidate_name} · ${activeSessionObj.job_role}` : selectedSessionId.slice(0, 8)}
              </p>
              <Badge variant={statusBadgeVariant(metrics?.overall_status || 'idle')} className="mt-2">
                {metrics?.overall_status || 'idle'}
              </Badge>
            </Card>

            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Active Agent / Node</p>
              <p className="text-sm font-semibold text-brand-primary truncate mt-1">
                {metrics?.active_agent || 'Idle'}
              </p>
              <p className="text-xs text-slate-400 truncate mt-1">{metrics?.current_node || '—'}</p>
            </Card>

            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Executed Nodes</p>
              <p className="text-2xl font-bold text-white mt-1">{metrics?.executed_nodes ?? 0}</p>
              <p className="text-xs text-slate-400 mt-0.5">{metrics?.total_events ?? events.length} total events</p>
            </Card>

            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Tool Calls</p>
              <p className="text-2xl font-bold text-white mt-1">{metrics?.tool_calls_count ?? 0}</p>
              <p className="text-xs text-emerald-400 mt-0.5">{metrics?.tool_success_rate ?? 100}% success</p>
            </Card>

            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Success / Failed</p>
              <div className="flex items-center gap-3 mt-1">
                <span className="text-lg font-bold text-emerald-400 flex items-center gap-1">
                  <CheckCircle2 className="w-4 h-4" />
                  {metrics?.successful_operations ?? 0}
                </span>
                <span className="text-lg font-bold text-red-400 flex items-center gap-1">
                  <XCircle className="w-4 h-4" />
                  {metrics?.failed_operations ?? 0}
                </span>
              </div>
              <p className="text-xs text-slate-400 mt-1">
                Retries: {metrics?.retry_count ?? 0} · Fallbacks: {metrics?.fallback_count ?? 0}
              </p>
            </Card>

            <Card className="p-4">
              <p className="text-[11px] uppercase tracking-wider text-slate-400">Total Duration</p>
              <p className="text-2xl font-bold text-white mt-1">
                {metrics?.total_graph_duration_ms ? `${metrics.total_graph_duration_ms.toFixed(0)} ms` : '0 ms'}
              </p>
              <p className="text-xs text-slate-400 mt-0.5">
                Avg node: {metrics?.avg_node_duration_ms?.toFixed(1) ?? '0.0'} ms
              </p>
            </Card>
          </div>

          {/* D. Agent Statuses + Observability Metrics */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-4">
            <Card className="lg:col-span-7">
              <CardHeader>
                <CardTitle className="text-sm flex items-center gap-2">
                  <Cpu className="w-4 h-4 text-brand-primary" />
                  Agent Statuses (Backend-Driven)
                </CardTitle>
              </CardHeader>
              <div className="grid grid-cols-2 sm:grid-cols-3 md:grid-cols-5 gap-2">
                {Object.entries(metrics?.agent_statuses || {}).map(([agent, st]) => (
                  <div
                    key={agent}
                    className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border flex flex-col justify-between gap-1.5"
                  >
                    <span className="text-xs font-medium text-slate-200 truncate" title={agent}>
                      {agent}
                    </span>
                    <Badge variant={statusBadgeVariant(st)}>{st}</Badge>
                  </div>
                ))}
              </div>
            </Card>

            <Card className="lg:col-span-5">
              <CardHeader>
                <CardTitle className="text-sm flex items-center gap-2">
                  <Clock className="w-4 h-4 text-brand-secondary" />
                  Observability &amp; Slowest Nodes
                </CardTitle>
              </CardHeader>
              <div className="grid grid-cols-2 gap-3 text-xs">
                <div>
                  <p className="text-slate-400 font-semibold uppercase tracking-wider text-[11px] mb-1.5">
                    Most Used Agents
                  </p>
                  <div className="space-y-1">
                    {(metrics?.most_frequent_agents || []).length === 0 ? (
                      <p className="text-slate-500">No data yet</p>
                    ) : (
                      metrics?.most_frequent_agents.map((a) => (
                        <div key={a.agent_name} className="flex justify-between text-slate-300">
                          <span className="truncate">{a.agent_name}</span>
                          <span className="font-mono text-brand-primary">{a.count}</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
                <div>
                  <p className="text-slate-400 font-semibold uppercase tracking-wider text-[11px] mb-1.5">
                    Slowest Nodes
                  </p>
                  <div className="space-y-1">
                    {(metrics?.slowest_nodes || []).length === 0 ? (
                      <p className="text-slate-500">No data yet</p>
                    ) : (
                      metrics?.slowest_nodes.map((n) => (
                        <div key={n.node_name} className="flex justify-between text-slate-300">
                          <span className="truncate">{n.node_name}</span>
                          <span className="font-mono text-amber-300">{n.duration_ms.toFixed(0)}ms</span>
                        </div>
                      ))
                    )}
                  </div>
                </div>
              </div>
            </Card>
          </div>

          {/* E. Filters & Search */}
          <Card className="p-4">
            <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-5 gap-2.5">
              <div className="relative">
                <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2" />
                <input
                  type="text"
                  data-testid="activity-search-input"
                  placeholder="Search summaries, decisions..."
                  value={searchQuery}
                  onChange={(e) => setSearchQuery(e.target.value)}
                  className="w-full pl-9 pr-3 py-2 rounded-lg bg-brand-dark border border-brand-border text-xs text-white placeholder-slate-500"
                />
              </div>

              <select
                aria-label="Filter by agent"
                value={agentFilter}
                onChange={(e) => setAgentFilter(e.target.value)}
                className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
              >
                <option value="">All Agents</option>
                {uniqueAgents.map((a) => (
                  <option key={a} value={a}>{a}</option>
                ))}
              </select>

              <select
                aria-label="Filter by event type"
                value={eventTypeFilter}
                onChange={(e) => setEventTypeFilter(e.target.value)}
                className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
              >
                <option value="">All Event Types</option>
                {uniqueEventTypes.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>

              <select
                aria-label="Filter by status"
                value={statusFilter}
                onChange={(e) => setStatusFilter(e.target.value)}
                className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
              >
                <option value="">All Statuses</option>
                <option value="running">running</option>
                <option value="completed">completed</option>
                <option value="failed">failed</option>
              </select>

              <select
                aria-label="Filter by tool"
                value={toolFilter}
                onChange={(e) => setToolFilter(e.target.value)}
                className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
              >
                <option value="">All Tools</option>
                {uniqueTools.map((t) => (
                  <option key={t} value={t}>{t}</option>
                ))}
              </select>
            </div>
          </Card>

          {/* B. Chronological Timeline + C. Event Detail Drawer */}
          <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
            <Card className="lg:col-span-7 space-y-3">
              <CardHeader>
                <CardTitle className="text-base flex items-center justify-between">
                  <span className="flex items-center gap-2">
                    <GitBranch className="w-4 h-4 text-brand-primary" />
                    Execution Timeline ({filteredEvents.length})
                  </span>
                </CardTitle>
              </CardHeader>

              {loadingEvents ? (
                <p className="text-xs text-slate-400 py-4">Loading execution events...</p>
              ) : filteredEvents.length === 0 ? (
                <div className="py-8 text-center text-xs text-slate-400">
                  No execution events match the current session or filters.
                </div>
              ) : (
                <div data-testid="activity-timeline" className="space-y-2 max-h-[560px] overflow-y-auto pr-1">
                  {filteredEvents.map((ev) => (
                    <button
                      key={ev.event_id}
                      type="button"
                      onClick={() => setSelectedEvent(ev)}
                      className={`w-full text-left p-3 rounded-lg border transition-colors ${
                        selectedEvent?.event_id === ev.event_id
                          ? 'bg-brand-primary/15 border-brand-primary'
                          : 'bg-brand-dark/50 border-brand-border hover:border-slate-600'
                      }`}
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2 min-w-0">
                          <span className="text-sm font-semibold text-white truncate">{ev.agent_name}</span>
                          <Badge variant="primary">{ev.event_type}</Badge>
                          {ev.tool_name && (
                            <span className="inline-flex items-center gap-1 text-[11px] text-amber-300">
                              <Wrench className="w-3 h-3" />
                              {ev.tool_name}
                            </span>
                          )}
                        </div>
                        <div className="flex items-center gap-2 shrink-0">
                          {ev.duration_ms !== null && ev.duration_ms !== undefined && (
                            <span className="text-[11px] font-mono text-slate-400">
                              {ev.duration_ms.toFixed(1)} ms
                            </span>
                          )}
                          <Badge variant={statusBadgeVariant(ev.status)}>{ev.status}</Badge>
                        </div>
                      </div>

                      <p className="text-xs text-slate-300 mt-1">{ev.action_name}</p>
                      {ev.decision_summary && (
                        <p className="text-xs text-brand-primary/90 mt-1">{ev.decision_summary}</p>
                      )}
                      {ev.safe_output_summary && !ev.decision_summary && (
                        <p className="text-xs text-slate-400 mt-1 truncate">{ev.safe_output_summary}</p>
                      )}
                      <p className="text-[11px] text-slate-500 mt-1">
                        Node: <span className="font-mono">{ev.node_name}</span> · {formatDate(ev.created_at)}
                      </p>
                    </button>
                  ))}
                </div>
              )}
            </Card>

            {/* C. Event Details */}
            <Card data-testid="activity-event-detail" className="lg:col-span-5 space-y-3">
              <CardHeader>
                <CardTitle className="text-base">Event Details</CardTitle>
              </CardHeader>

              {!selectedEvent ? (
                <p className="text-xs text-slate-400 py-6 text-center">
                  Click any event in the timeline to inspect inputs, outputs, decision explanation, and parent/child relationships.
                </p>
              ) : (
                <div className="space-y-3 text-xs">
                  <div className="flex flex-wrap items-center gap-2">
                    <Badge variant="primary">{selectedEvent.event_type}</Badge>
                    <Badge variant={statusBadgeVariant(selectedEvent.status)}>{selectedEvent.status}</Badge>
                    {selectedEvent.duration_ms != null && (
                      <span className="font-mono text-slate-300">{selectedEvent.duration_ms.toFixed(2)} ms</span>
                    )}
                  </div>

                  <div className="grid grid-cols-2 gap-2 p-3 rounded-lg bg-brand-dark/60 border border-brand-border">
                    <div>
                      <span className="text-slate-400">Agent:</span>{' '}
                      <strong className="text-white">{selectedEvent.agent_name}</strong>
                    </div>
                    <div>
                      <span className="text-slate-400">Node:</span>{' '}
                      <strong className="text-white font-mono">{selectedEvent.node_name}</strong>
                    </div>
                    <div>
                      <span className="text-slate-400">Started:</span>{' '}
                      <span className="text-slate-200">{selectedEvent.started_at ? formatDate(selectedEvent.started_at) : '—'}</span>
                    </div>
                    <div>
                      <span className="text-slate-400">Completed:</span>{' '}
                      <span className="text-slate-200">{selectedEvent.completed_at ? formatDate(selectedEvent.completed_at) : '—'}</span>
                    </div>
                  </div>

                  {selectedEvent.decision_summary && (
                    <div className="p-3 rounded-lg bg-brand-primary/10 border border-brand-primary/30">
                      <p className="font-semibold text-brand-primary mb-1">Decision Explanation</p>
                      <p className="text-slate-200">{selectedEvent.decision_summary}</p>
                    </div>
                  )}

                  {selectedEvent.selected_route && (
                    <div className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border">
                      <span className="text-slate-400">Selected Route:</span>{' '}
                      <code className="text-emerald-300 font-mono">{selectedEvent.selected_route}</code>
                    </div>
                  )}

                  {selectedEvent.tool_name && (
                    <div className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border">
                      <span className="text-slate-400">Tool:</span>{' '}
                      <code className="text-amber-300 font-mono">{selectedEvent.tool_name}</code>
                    </div>
                  )}

                  {selectedEvent.safe_input_summary && (
                    <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                      <p className="text-slate-400 font-semibold mb-1">Safe Input Summary</p>
                      <p className="text-slate-200 break-words">{selectedEvent.safe_input_summary}</p>
                    </div>
                  )}

                  {selectedEvent.safe_output_summary && (
                    <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                      <p className="text-slate-400 font-semibold mb-1">Safe Output Summary</p>
                      <p className="text-slate-200 break-words">{selectedEvent.safe_output_summary}</p>
                    </div>
                  )}

                  {selectedEvent.error_code && (
                    <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300">
                      <p className="font-semibold">Error Code: {selectedEvent.error_code}</p>
                    </div>
                  )}

                  {(parentEvent || childEvents.length > 0) && (
                    <div className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border space-y-1.5">
                      <p className="text-slate-400 font-semibold">Trace Relationships</p>
                      {parentEvent && (
                        <p className="text-slate-300">
                          Parent: <span className="text-white font-medium">{parentEvent.agent_name}</span> ({parentEvent.action_name})
                        </p>
                      )}
                      {childEvents.length > 0 && (
                        <div>
                          <p className="text-slate-400">Child Events ({childEvents.length}):</p>
                          <ul className="list-disc list-inside text-slate-300 mt-0.5">
                            {childEvents.map((c) => (
                              <li key={c.event_id}>{c.agent_name} — {c.action_name}</li>
                            ))}
                          </ul>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              )}
            </Card>
          </div>
        </>
      )}
    </div>
  );
}
