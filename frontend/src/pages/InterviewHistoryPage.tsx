import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import {
  ArrowLeft,
  Bot,
  User,
  CheckCircle2,
  FileText,
  AlertTriangle,
  HelpCircle,
  FastForward,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { formatDate } from '../utils/formatters';

export function InterviewHistoryPage() {
  const { sessionId } = useParams<{ sessionId: string }>();

  const { data: history, isLoading, isError, error } = useQuery({
    queryKey: ['interview-history', sessionId],
    queryFn: () => interviewApi.getHistory(sessionId!),
    enabled: !!sessionId,
  });

  if (isLoading) {
    return (
      <div className="py-24 text-center">
        <div className="w-8 h-8 border-2 border-brand-primary border-t-transparent rounded-full animate-spin mx-auto mb-3" />
        <p className="text-sm text-slate-400">Loading conversation history...</p>
      </div>
    );
  }

  if (isError || !history) {
    return (
      <div className="max-w-md mx-auto py-16 text-center">
        <AlertTriangle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
        <h2 className="text-lg font-bold text-white">History Not Found</h2>
        <p className="text-xs text-slate-400 mt-1">{error instanceof Error ? error.message : 'Could not load history.'}</p>
        <Link to="/">
          <Button variant="secondary" size="sm" className="mt-4">
            <ArrowLeft className="w-4 h-4 mr-1.5" />
            Back to Dashboard
          </Button>
        </Link>
      </div>
    );
  }

  const turns = history.conversation_history || [];

  return (
    <div className="max-w-4xl mx-auto py-2 sm:py-6 space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-brand-border/60">
        <div>
          <Link
            to="/"
            className="inline-flex items-center text-xs text-slate-400 hover:text-slate-200 transition-colors mb-2"
          >
            <ArrowLeft className="w-3.5 h-3.5 mr-1" />
            Back to Dashboard
          </Link>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            Interview Transcript History
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Candidate: <span className="text-slate-200 font-semibold">{history.candidate_name}</span> • Role:{' '}
            <span className="text-slate-200">{history.job_role}</span>
          </p>
        </div>

        <div className="flex items-center gap-2">
          <Link to={`/interviews/${sessionId}/report`}>
            <Button size="sm" variant="secondary">
              <FileText className="w-4 h-4 mr-1.5 text-brand-secondary" />
              Evaluation Report
            </Button>
          </Link>
        </div>
      </div>

      {/* Overview Stats */}
      <div className="grid grid-cols-2 sm:grid-cols-4 gap-3">
        <Card className="p-3.5">
          <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Status</span>
          <span className="text-sm font-bold text-white capitalize mt-0.5 block">
            {history.interview_status.replace('_', ' ')}
          </span>
        </Card>

        <Card className="p-3.5">
          <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Completed</span>
          <span className="text-sm font-bold text-emerald-400 mt-0.5 block">
            {history.completed_questions_count} questions
          </span>
        </Card>

        <Card className="p-3.5">
          <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Skipped</span>
          <span className="text-sm font-bold text-slate-300 mt-0.5 block">
            {history.skipped_questions_count} questions
          </span>
        </Card>

        <Card className="p-3.5">
          <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Total Turns</span>
          <span className="text-sm font-bold text-brand-primary mt-0.5 block">
            {turns.length} entries
          </span>
        </Card>
      </div>

      {/* Transcript Timeline */}
      <Card className="p-6 space-y-5">
        <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300 pb-3 border-b border-brand-border/60">
          Chronological Turn-by-Turn Transcript
        </h2>

        {turns.length === 0 ? (
          <p className="text-xs text-slate-400 text-center py-8">No conversation recorded yet for this session.</p>
        ) : (
          <div className="space-y-4">
            {turns.map((turn, idx) => {
              const isInterviewer = turn.role === 'interviewer';
              const isCandidate = turn.role === 'candidate';

              return (
                <div
                  key={idx}
                  className={`p-4 rounded-xl border transition-all ${
                    isCandidate
                      ? 'bg-brand-surface-light/70 border-brand-border/80 ml-4 sm:ml-8'
                      : 'bg-brand-surface border-brand-border/60 mr-4 sm:mr-8'
                  }`}
                >
                  <div className="flex items-center justify-between gap-2 mb-2">
                    <div className="flex items-center gap-2">
                      <div
                        className={`w-6 h-6 rounded-md flex items-center justify-center text-white text-xs ${
                          isCandidate ? 'bg-teal-600' : 'bg-brand-primary'
                        }`}
                      >
                        {isCandidate ? <User className="w-3.5 h-3.5" /> : <Bot className="w-3.5 h-3.5" />}
                      </div>
                      <span className="text-xs font-semibold text-slate-200">
                        {isCandidate ? history.candidate_name : 'AI Interviewer'}
                      </span>
                      {turn.type && (
                        <Badge
                          variant={
                            turn.type === 'hint'
                              ? 'warning'
                              : turn.type === 'follow_up'
                              ? 'primary'
                              : 'default'
                          }
                          className="text-[10px] px-1.5 py-0"
                        >
                          {turn.type.replace('_', ' ')}
                        </Badge>
                      )}
                    </div>

                    {turn.timestamp && (
                      <span className="text-[11px] text-slate-500">{formatDate(turn.timestamp)}</span>
                    )}
                  </div>

                  <p className="text-xs sm:text-sm text-slate-300 leading-relaxed whitespace-pre-wrap">
                    {turn.content}
                  </p>

                  {(turn.score !== undefined ||
                    turn.technical_score !== undefined ||
                    turn.communication_score !== undefined) && (
                    <div className="mt-3 pt-2.5 border-t border-brand-border/40 flex flex-wrap gap-4 text-xs">
                      {turn.score !== undefined && (
                        <div>
                          <span className="text-slate-400">Score: </span>
                          <span className="font-bold text-emerald-400">{turn.score.toFixed(1)} / 10</span>
                        </div>
                      )}
                      {turn.technical_score !== undefined && (
                        <div>
                          <span className="text-slate-400">Tech: </span>
                          <span className="font-semibold text-indigo-400">
                            {turn.technical_score.toFixed(1)}
                          </span>
                        </div>
                      )}
                      {turn.communication_score !== undefined && (
                        <div>
                          <span className="text-slate-400">Comm: </span>
                          <span className="font-semibold text-teal-400">
                            {turn.communication_score.toFixed(1)}
                          </span>
                        </div>
                      )}
                    </div>
                  )}
                </div>
              );
            })}
          </div>
        )}
      </Card>
    </div>
  );
}
