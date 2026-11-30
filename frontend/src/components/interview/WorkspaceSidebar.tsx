import { useEffect, useState } from 'react';
import {
  Clock,
  Sparkles,
  Award,
  Layers,
  HelpCircle,
} from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { formatDuration, getScoreColor } from '../../utils/formatters';
import { EvaluationSummary } from '../../types/interview';

interface WorkspaceSidebarProps {
  currentIndex: number;
  totalQuestions: number;
  candidateName: string;
  jobRole: string;
  experienceLevel: string;
  followUpCount: number;
  latestEvaluation: EvaluationSummary | null;
  isCompleted: boolean;
}

export function WorkspaceSidebar({
  currentIndex,
  totalQuestions,
  candidateName,
  jobRole,
  experienceLevel,
  followUpCount,
  latestEvaluation,
  isCompleted,
}: WorkspaceSidebarProps) {
  const [elapsedSeconds, setElapsedSeconds] = useState(0);

  useEffect(() => {
    if (isCompleted) return;
    const interval = setInterval(() => {
      setElapsedSeconds((prev) => prev + 1);
    }, 1000);
    return () => clearInterval(interval);
  }, [isCompleted]);

  const progressPercentage = Math.min(
    100,
    Math.round(((currentIndex + (isCompleted ? 1 : 0)) / Math.max(1, totalQuestions)) * 100)
  );

  return (
    <div className="space-y-4">
      {/* Session Progress Card */}
      <Card className="p-4 space-y-4">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400">
            Interview Progress
          </span>
          <div className="flex items-center gap-1.5 text-xs font-medium text-slate-300">
            <Clock className="w-3.5 h-3.5 text-brand-primary" />
            <span>{formatDuration(elapsedSeconds)}</span>
          </div>
        </div>

        {/* Progress Bar */}
        <div>
          <div className="flex justify-between text-xs mb-1.5 font-medium">
            <span className="text-slate-200">
              Question {Math.min(currentIndex + 1, totalQuestions)} of {totalQuestions}
            </span>
            <span className="text-brand-primary">{progressPercentage}%</span>
          </div>
          <div className="w-full bg-brand-surface-light h-2 rounded-full overflow-hidden border border-brand-border/60">
            <div
              className="bg-gradient-to-r from-brand-primary to-brand-secondary h-full rounded-full transition-all duration-500 ease-out"
              style={{ width: `${progressPercentage}%` }}
            />
          </div>
        </div>

        {/* Metadata info */}
        <div className="pt-2 border-t border-brand-border/60 space-y-1.5 text-xs text-slate-400">
          <div className="flex justify-between">
            <span>Candidate:</span>
            <span className="text-slate-200 font-medium truncate max-w-[140px]">{candidateName}</span>
          </div>
          <div className="flex justify-between">
            <span>Role:</span>
            <span className="text-slate-200 font-medium truncate max-w-[140px]">{jobRole}</span>
          </div>
          <div className="flex justify-between">
            <span>Level:</span>
            <span className="text-slate-200 font-medium capitalize">{experienceLevel}</span>
          </div>
          {followUpCount > 0 && (
            <div className="flex justify-between items-center text-amber-400 font-medium pt-1">
              <span className="flex items-center gap-1">
                <HelpCircle className="w-3 h-3" /> Follow-Up:
              </span>
              <span>Iteration {followUpCount} / 2</span>
            </div>
          )}
        </div>
      </Card>

      {/* Real-Time Evaluation Scores (only populated when backend returns evaluation_summary) */}
      <Card className="p-4 space-y-3">
        <div className="flex items-center justify-between">
          <span className="text-xs font-semibold uppercase tracking-wider text-slate-400 flex items-center gap-1.5">
            <Sparkles className="w-3.5 h-3.5 text-brand-primary" />
            Live Evaluation Scores
          </span>
          <Badge variant={latestEvaluation ? 'success' : 'outline'}>
            {latestEvaluation ? 'Evaluated' : 'Pending'}
          </Badge>
        </div>

        {latestEvaluation ? (
          <div className="space-y-3 pt-1 animate-fade-in">
            {/* Average Score */}
            <div className="bg-brand-surface-light/60 p-3 rounded-xl border border-brand-border/80 flex items-center justify-between">
              <div>
                <span className="text-[11px] font-medium text-slate-400 uppercase tracking-wider block">
                  Question Average
                </span>
                <span className="text-xs text-slate-500">Combined parallel metric</span>
              </div>
              <div className="text-right">
                <span className={`text-xl font-bold ${getScoreColor(latestEvaluation.average_score)}`}>
                  {latestEvaluation.average_score !== undefined
                    ? latestEvaluation.average_score.toFixed(1)
                    : '--'}
                </span>
                <span className="text-xs text-slate-500"> / 10</span>
              </div>
            </div>

            {/* Split Metrics */}
            <div className="grid grid-cols-2 gap-2 text-xs">
              <div className="p-2.5 rounded-lg bg-brand-surface-light/40 border border-brand-border/60">
                <div className="flex items-center gap-1 text-[11px] text-slate-400 font-medium mb-1">
                  <Award className="w-3 h-3 text-indigo-400" />
                  <span>Technical</span>
                </div>
                <div className="font-bold text-sm text-slate-200">
                  {latestEvaluation.technical_score !== undefined
                    ? latestEvaluation.technical_score.toFixed(1)
                    : '--'}
                  <span className="text-[10px] text-slate-500"> / 10</span>
                </div>
              </div>

              <div className="p-2.5 rounded-lg bg-brand-surface-light/40 border border-brand-border/60">
                <div className="flex items-center gap-1 text-[11px] text-slate-400 font-medium mb-1">
                  <Layers className="w-3 h-3 text-teal-400" />
                  <span>Communication</span>
                </div>
                <div className="font-bold text-sm text-slate-200">
                  {latestEvaluation.communication_score !== undefined
                    ? latestEvaluation.communication_score.toFixed(1)
                    : '--'}
                  <span className="text-[10px] text-slate-500"> / 10</span>
                </div>
              </div>
            </div>

            {latestEvaluation.decision && (
              <div className="text-[11px] text-slate-400 bg-brand-dark/40 p-2 rounded border border-brand-border/40">
                <span className="font-semibold text-slate-300">Decision: </span>
                <span className="capitalize">{latestEvaluation.decision.replace(/_/g, ' ').toLowerCase()}</span>
              </div>
            )}
          </div>
        ) : (
          <div className="p-4 text-center text-xs text-slate-500 bg-brand-surface-light/20 rounded-lg border border-brand-border/40">
            <p>Evaluation scores will appear here after answering the active question.</p>
          </div>
        )}
      </Card>
    </div>
  );
}
