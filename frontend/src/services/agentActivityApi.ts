import { apiRequest } from './api';
import { AgentActivityEvent, AgentActivityListResponse, AgentActivityMetrics } from '../types/agentActivity';

const API_BASE_URL = (import.meta.env.VITE_API_BASE_URL || 'http://localhost:8001').replace(/\/$/, '');

export const agentActivityApi = {
  async listSessionEvents(
    sessionId: string,
    params?: {
      agent_name?: string;
      event_type?: string;
      status?: string;
      tool_name?: string;
      q?: string;
      limit?: number;
      offset?: number;
    }
  ): Promise<AgentActivityListResponse> {
    const query = new URLSearchParams();
    if (params?.agent_name) query.set('agent_name', params.agent_name);
    if (params?.event_type) query.set('event_type', params.event_type);
    if (params?.status) query.set('status', params.status);
    if (params?.tool_name) query.set('tool_name', params.tool_name);
    if (params?.q) query.set('q', params.q);
    if (params?.limit !== undefined) query.set('limit', String(params.limit));
    if (params?.offset !== undefined) query.set('offset', String(params.offset));
    const qs = query.toString() ? `?${query.toString()}` : '';
    return apiRequest<AgentActivityListResponse>(
      `/api/v1/agent-activity/sessions/${sessionId}/events${qs}`,
      { method: 'GET' }
    );
  },

  async getSessionMetrics(sessionId: string): Promise<AgentActivityMetrics> {
    return apiRequest<AgentActivityMetrics>(
      `/api/v1/agent-activity/sessions/${sessionId}/metrics`,
      { method: 'GET' }
    );
  },

  async getTraceEvents(
    sessionId: string,
    traceId: string
  ): Promise<{ session_id: string; trace_id: string; items: AgentActivityEvent[]; total: number }> {
    return apiRequest(
      `/api/v1/agent-activity/sessions/${sessionId}/traces/${traceId}`,
      { method: 'GET' }
    );
  },

  buildStreamUrl(sessionId: string, sinceEventId?: string): string {
    const qs = sinceEventId ? `?since_event_id=${encodeURIComponent(sinceEventId)}` : '';
    return `${API_BASE_URL}/api/v1/agent-activity/sessions/${sessionId}/stream${qs}`;
  },
};
