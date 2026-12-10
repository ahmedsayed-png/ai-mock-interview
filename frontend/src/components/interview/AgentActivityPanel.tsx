import { useState } from 'react';
import { Link } from 'react-router-dom';
import { Activity, ChevronDown, ChevronUp, Cpu, ExternalLink, Wrench, GitBranch, RefreshCw } from 'lucide-react';
import { useAgentActivityStream } from '../../hooks/useAgentActivityStream';
import { Badge } from '../ui/Badge';
import { Button } from '../ui/Button';

interface AgentActivityPanelProps {
  sessionId: string;
}

export function AgentActivityPanel({ sessionId }: AgentActivityPanelProps) {
  const [expanded, setExpanded] = useState(false);
  const { events, metrics, connectionState, errorMessage, retry } = useAgentActivityStream(sessionId);

  const latestDecision = [...events]
    .reverse()
    .find((e) => e.decision_summary || e.event_type === 'DECISION_MADE' || e.event_type === 'ROUTE_SELECTED');
  const latestTool = [...events]
    .reverse()
    .find((e) => e.tool_name || e.event_type.startsWith('TOOL_CALL_'));
  const latestEvent = events[events.length - 1];

  return (
    <div
      data-testid="workspace-agent-activity-panel"
      className="bg-brand-surface/80 border border-brand-border rounded-xl overflow-hidden"
    >
      <button
        type="button"
        onClick={() => setExpanded((prev) => !prev)}
        className="w-full px-4 py-3 flex items-center justify-between text-left hover:bg-white/5 transition-colors"
      >
        <div className="flex items-center gap-2.5 min-w-0">
          <Activity className="w-4 h-4 text-brand-primary shrink-0" />
          <div className="min-w-0">
            <div className="flex items-center gap-2">
              <span className="text-xs font-semibold uppercase tracking-wider text-slate-200">
                Agent Activity
              </span>
              <Badge
                variant={
                  connectionState === 'live'
                    ? 'success'
                    : connectionState === 'error' || connectionState === 'unauthorized'
                    ? 'danger'
                    : 'default'
                }
              >
                {connectionState === 'live' ? 'Live' : connectionState}
              </Badge>
            </div>
            <p className="text-xs text-slate-400 truncate mt-0.5">
              {metrics?.active_agent
                ? `Active: ${metrics.active_agent} (${metrics.current_node})`
                : latestDecision?.decision_summary || latestEvent?.action_name || 'Waiting for agent execution...'}
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2 shrink-0">
          <span className="text-[11px] text-slate-400">{events.length} events</span>
          {expanded ? <ChevronUp className="w-4 h-4 text-slate-400" /> : <ChevronDown className="w-4 h-4 text-slate-400" />}
        </div>
      </button>

      {expanded && (
        <div className="px-4 pb-4 pt-2 border-t border-brand-border/70 space-y-3 text-xs">
          {errorMessage ? (
            <div className="p-2.5 rounded-lg bg-red-500/10 border border-red-500/30 text-red-300 flex items-center justify-between gap-2">
              <span>{errorMessage}</span>
              <Button type="button" size="sm" variant="ghost" onClick={retry}>
                <RefreshCw className="w-3.5 h-3.5 mr-1" />
                Retry
              </Button>
            </div>
          ) : (
            <>
              <div className="grid grid-cols-2 gap-2">
                <div className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border">
                  <div className="flex items-center gap-1.5 text-slate-400 mb-1">
                    <Cpu className="w-3.5 h-3.5 text-brand-primary" />
                    <span>Current Stage</span>
                  </div>
                  <p className="text-slate-100 font-medium truncate">
                    {metrics?.current_node || latestEvent?.node_name || 'Idle'}
                  </p>
                </div>
                <div className="p-2.5 rounded-lg bg-brand-dark/50 border border-brand-border">
                  <div className="flex items-center gap-1.5 text-slate-400 mb-1">
                    <Wrench className="w-3.5 h-3.5 text-brand-secondary" />
                    <span>Latest Tool</span>
                  </div>
                  <p className="text-slate-100 font-medium truncate">
                    {latestTool?.tool_name || 'None invoked'}
                  </p>
                </div>
              </div>

              {latestDecision?.decision_summary && (
                <div className="p-2.5 rounded-lg bg-brand-primary/10 border border-brand-primary/25 text-slate-200">
                  <div className="flex items-center gap-1.5 text-brand-primary font-semibold mb-0.5">
                    <GitBranch className="w-3.5 h-3.5" />
                    <span>Latest Decision</span>
                  </div>
                  <p>{latestDecision.decision_summary}</p>
                </div>
              )}

              <div className="space-y-1.5 max-h-40 overflow-y-auto pr-1">
                {events.slice(-6).reverse().map((ev) => (
                  <div
                    key={ev.event_id}
                    className="p-2 rounded bg-brand-dark/40 border border-brand-border/60 flex items-center justify-between gap-2"
                  >
                    <div className="min-w-0">
                      <p className="text-slate-200 font-medium truncate">
                        {ev.agent_name} · <span className="text-slate-400">{ev.action_name}</span>
                      </p>
                      {ev.decision_summary && (
                        <p className="text-[11px] text-slate-400 truncate">{ev.decision_summary}</p>
                      )}
                    </div>
                    <Badge
                      variant={
                        ev.status === 'failed' ? 'danger' : ev.status === 'running' ? 'warning' : 'success'
                      }
                    >
                      {ev.status}
                    </Badge>
                  </div>
                ))}
              </div>
            </>
          )}

          <div className="flex justify-end pt-1">
            <Link
              to={`/agent-activity/${sessionId}`}
              className="inline-flex items-center gap-1 text-brand-primary hover:underline font-medium"
            >
              Open Full Agent Activity Center
              <ExternalLink className="w-3 h-3" />
            </Link>
          </div>
        </div>
      )}
    </div>
  );
}
