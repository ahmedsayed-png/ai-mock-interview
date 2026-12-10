import { useCallback, useEffect, useRef, useState } from 'react';
import { ApiError } from '../services/api';
import { agentActivityApi } from '../services/agentActivityApi';
import { AgentActivityEvent, AgentActivityMetrics } from '../types/agentActivity';

export type StreamConnectionState = 'idle' | 'connecting' | 'live' | 'reconnecting' | 'error' | 'unauthorized';

export function useAgentActivityStream(sessionId: string | undefined) {
  const [events, setEvents] = useState<AgentActivityEvent[]>([]);
  const [metrics, setMetrics] = useState<AgentActivityMetrics | null>(null);
  const [connectionState, setConnectionState] = useState<StreamConnectionState>('idle');
  const [errorMessage, setErrorMessage] = useState<string | null>(null);
  const [isLoading, setIsLoading] = useState<boolean>(false);

  const seenIdsRef = useRef<Set<string>>(new Set());
  const lastEventIdRef = useRef<string | undefined>(undefined);
  const eventSourceRef = useRef<EventSource | null>(null);
  const reconnectTimerRef = useRef<number | null>(null);

  const mergeEvents = useCallback((incoming: AgentActivityEvent[]) => {
    if (!incoming.length) return;
    setEvents((prev) => {
      const next = [...prev];
      let changed = false;
      for (const ev of incoming) {
        if (!seenIdsRef.current.has(ev.event_id)) {
          seenIdsRef.current.add(ev.event_id);
          lastEventIdRef.current = ev.event_id;
          next.push(ev);
          changed = true;
        }
      }
      if (!changed) return prev;
      next.sort((a, b) => new Date(a.created_at).getTime() - new Date(b.created_at).getTime());
      return next;
    });
  }, []);

  const refreshMetrics = useCallback(async (sid: string) => {
    try {
      const m = await agentActivityApi.getSessionMetrics(sid);
      setMetrics(m);
    } catch {
      // Metrics refresh failure should never break live event display
    }
  }, []);

  const connect = useCallback(
    async (sid: string) => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }

      setIsLoading(true);
      setConnectionState('connecting');
      setErrorMessage(null);

      try {
        const [hist, m] = await Promise.all([
          agentActivityApi.listSessionEvents(sid, { limit: 300 }),
          agentActivityApi.getSessionMetrics(sid),
        ]);
        mergeEvents(hist.items);
        setMetrics(m);
      } catch (err) {
        setIsLoading(false);
        if (err instanceof ApiError && (err.status === 401 || err.status === 403)) {
          setConnectionState('unauthorized');
          setErrorMessage('You do not have permission to view execution traces for this session.');
          return;
        }
        setConnectionState('error');
        setErrorMessage(err instanceof Error ? err.message : 'Failed to load execution trace.');
        return;
      }

      setIsLoading(false);

      const url = agentActivityApi.buildStreamUrl(sid, lastEventIdRef.current);
      const es = new EventSource(url);
      eventSourceRef.current = es;

      es.onopen = () => {
        setConnectionState('live');
        setErrorMessage(null);
      };

      es.addEventListener('agent_activity', (evt: MessageEvent) => {
        try {
          const parsed = JSON.parse(evt.data) as AgentActivityEvent;
          mergeEvents([parsed]);
          void refreshMetrics(sid);
        } catch {
          // Ignore malformed frame
        }
      });

      es.onerror = () => {
        es.close();
        eventSourceRef.current = null;
        setConnectionState('reconnecting');
        reconnectTimerRef.current = window.setTimeout(() => {
          void connect(sid);
        }, 4000);
      };
    },
    [mergeEvents, refreshMetrics]
  );

  useEffect(() => {
    seenIdsRef.current.clear();
    lastEventIdRef.current = undefined;
    setEvents([]);
    setMetrics(null);

    if (!sessionId) {
      setConnectionState('idle');
      setErrorMessage(null);
      return;
    }

    void connect(sessionId);

    return () => {
      if (eventSourceRef.current) {
        eventSourceRef.current.close();
        eventSourceRef.current = null;
      }
      if (reconnectTimerRef.current !== null) {
        window.clearTimeout(reconnectTimerRef.current);
        reconnectTimerRef.current = null;
      }
    };
  }, [sessionId, connect]);

  const retry = useCallback(() => {
    if (sessionId) {
      void connect(sessionId);
    }
  }, [sessionId, connect]);

  return {
    events,
    metrics,
    connectionState,
    errorMessage,
    isLoading,
    retry,
  };
}
