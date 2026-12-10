import { useState } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { useQuery, useMutation } from '@tanstack/react-query';
import {
  PlayCircle,
  Clock,
  HelpCircle,
  CheckCircle2,
  AlertTriangle,
  Mic,
  Video,
  Bot,
  ArrowLeft,
  Sparkles,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';

export function InterviewLobbyPage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: interview, isLoading, isError, error } = useQuery({
    queryKey: ['interview-detail', sessionId],
    queryFn: () => interviewApi.getInterview(sessionId!),
    enabled: !!sessionId,
  });

  const startMutation = useMutation({
    mutationFn: () => interviewApi.startInterview(sessionId!),
    onSuccess: () => {
      navigate(`/interviews/${sessionId}/workspace`);
    },
    onError: (err: unknown) => {
      setErrorMsg(err instanceof Error ? err.message : 'Failed to start interview session.');
    },
  });

  if (isLoading) {
    return (
      <div className="py-20 text-center">
        <div className="w-8 h-8 border-2 border-brand-primary border-t-transparent rounded-full animate-spin mx-auto mb-3" />
        <p className="text-sm text-slate-400">Loading interview details...</p>
      </div>
    );
  }

  if (isError || !interview) {
    return (
      <div className="max-w-md mx-auto py-16 text-center">
        <AlertTriangle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
        <h2 className="text-lg font-bold text-white">Interview Not Found</h2>
        <p className="text-xs text-slate-400 mt-1">
          {error instanceof Error ? error.message : 'Could not retrieve interview session.'}
        </p>
        <Link to="/">
          <Button variant="secondary" size="sm" className="mt-4">
            <ArrowLeft className="w-4 h-4 mr-1.5" />
            Back to Dashboard
          </Button>
        </Link>
      </div>
    );
  }

  const plan = interview.interview_plan;
  const targetSkills = plan?.target_skills || [];

  return (
    <div className="max-w-4xl mx-auto py-2 sm:py-6 space-y-6 animate-fade-in">
      {/* Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <Link
            to="/"
            className="inline-flex items-center text-xs text-slate-400 hover:text-slate-200 transition-colors mb-2"
          >
            <ArrowLeft className="w-3.5 h-3.5 mr-1" />
            Back to Dashboard
          </Link>
          <div className="flex items-center gap-3">
            <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
              Interview Lobby
            </h1>
            <Badge variant="primary">Preparation</Badge>
          </div>
          <p className="text-sm text-slate-400 mt-1">
            Review your interview setup and test your environment before entering the workspace.
          </p>
        </div>

        <Button
          size="lg"
          onClick={() => startMutation.mutate()}
          isLoading={startMutation.isPending}
          className="shadow-xl"
        >
          <PlayCircle className="w-5 h-5 mr-2" />
          Start Interview Now
        </Button>
      </div>

      {errorMsg && (
        <div className="p-4 rounded-xl bg-rose-500/10 border border-rose-500/20 text-rose-400 text-sm flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* Grid: Session Specs + Prep Guidelines */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-6">
        {/* Left 2 Cols: Session Details & Target Competencies */}
        <div className="md:col-span-2 space-y-6">
          <Card className="p-6">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300 mb-4 flex items-center gap-2">
              <Bot className="w-4 h-4 text-brand-primary" />
              Interview Parameters
            </h2>

            <div className="grid grid-cols-2 sm:grid-cols-3 gap-4">
              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Candidate</span>
                <span className="text-sm font-semibold text-white mt-0.5 block truncate">
                  {interview.candidate_name}
                </span>
              </div>

              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Target Role</span>
                <span className="text-sm font-semibold text-white mt-0.5 block truncate">
                  {interview.job_role}
                </span>
              </div>

              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Level</span>
                <span className="text-sm font-semibold text-white mt-0.5 block capitalize">
                  {interview.experience_level}
                </span>
              </div>

              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Type</span>
                <span className="text-sm font-semibold text-white mt-0.5 block capitalize">
                  {interview.interview_type}
                </span>
              </div>

              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Questions</span>
                <span className="text-sm font-semibold text-white mt-0.5 block">
                  {interview.number_of_questions} Total
                </span>
              </div>

              <div className="bg-brand-surface-light/60 p-3.5 rounded-lg border border-brand-border/60">
                <span className="text-[11px] text-slate-400 uppercase tracking-wider block">Est. Duration</span>
                <span className="text-sm font-semibold text-white mt-0.5 block flex items-center gap-1">
                  <Clock className="w-3.5 h-3.5 text-slate-400" />
                  ~{interview.interview_duration || interview.number_of_questions * 6} mins
                </span>
              </div>
            </div>

            {plan?.summary && (
              <div className="mt-5 pt-4 border-t border-brand-border/60">
                <p className="text-xs font-semibold text-slate-300 uppercase tracking-wider mb-1.5">
                  Plan Strategy Overview
                </p>
                <p className="text-xs text-slate-300 leading-relaxed bg-brand-dark/50 p-3.5 rounded-lg border border-brand-border/40">
                  {plan.summary}
                </p>
              </div>
            )}
          </Card>

          {targetSkills.length > 0 && (
            <Card className="p-6">
              <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300 mb-3 flex items-center gap-2">
                <Sparkles className="w-4 h-4 text-brand-secondary" />
                Target Skills & Topics
              </h2>
              <div className="flex flex-wrap gap-2">
                {targetSkills.map((skill, idx) => (
                  <span
                    key={idx}
                    className="px-3 py-1.5 rounded-lg text-xs font-medium bg-brand-surface-light border border-brand-border text-slate-200"
                  >
                    {skill}
                  </span>
                ))}
              </div>
            </Card>
          )}
        </div>

        {/* Right Col: Preparation Instructions */}
        <div className="space-y-6">
          <Card className="p-6 border-brand-border/80 bg-brand-surface/70">
            <h2 className="text-sm font-semibold uppercase tracking-wider text-slate-300 mb-4 flex items-center gap-2">
              <HelpCircle className="w-4 h-4 text-indigo-400" />
              Candidate Guidelines
            </h2>

            <ul className="space-y-3.5 text-xs text-slate-300">
              <li className="flex items-start gap-2.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  <strong>Answer Thoroughly:</strong> Explain your thought process, architecture trade-offs, and examples.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  <strong>Ask for Hints:</strong> If you are stuck, use the <code className="text-brand-primary">Request Hint</code> action button.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  <strong>Voice or Text:</strong> You can type or use browser speech-to-text to dictate your responses.
                </span>
              </li>
              <li className="flex items-start gap-2.5">
                <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0 mt-0.5" />
                <span>
                  <strong>Adaptive Follow-ups:</strong> If a key concept is missing, the AI may ask a targeted follow-up question.
                </span>
              </li>
            </ul>

            <div className="mt-6 pt-5 border-t border-brand-border/60">
              <h3 className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-3">
                Hardware Preview
              </h3>
              <div className="flex items-center justify-between text-xs text-slate-300 bg-brand-surface-light/40 p-3 rounded-lg border border-brand-border/40">
                <div className="flex items-center gap-2">
                  <Video className="w-4 h-4 text-slate-400" />
                  <span>Webcam Preview</span>
                </div>
                <span className="text-[11px] text-emerald-400 font-medium">Ready in Workspace</span>
              </div>
              <div className="flex items-center justify-between text-xs text-slate-300 bg-brand-surface-light/40 p-3 rounded-lg border border-brand-border/40 mt-2">
                <div className="flex items-center gap-2">
                  <Mic className="w-4 h-4 text-slate-400" />
                  <span>Microphone Input</span>
                </div>
                <span className="text-[11px] text-emerald-400 font-medium">Supported</span>
              </div>
            </div>

            <Button
              size="lg"
              className="w-full mt-6"
              onClick={() => startMutation.mutate()}
              isLoading={startMutation.isPending}
            >
              <PlayCircle className="w-4 h-4 mr-2" />
              Start Interview
            </Button>
          </Card>
        </div>
      </div>
    </div>
  );
}
