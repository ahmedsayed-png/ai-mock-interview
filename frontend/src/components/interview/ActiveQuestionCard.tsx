import { HelpCircle, Sparkles } from 'lucide-react';
import { Card } from '../ui/Card';
import { Badge } from '../ui/Badge';
import { InterviewQuestion, PlannedQuestion } from '../../types/interview';

interface ActiveQuestionCardProps {
  question: InterviewQuestion | PlannedQuestion | null;
  currentIndex: number;
  totalQuestions: number;
  followUpCount?: number;
}

export function ActiveQuestionCard({
  question,
  currentIndex,
  totalQuestions,
  followUpCount = 0,
}: ActiveQuestionCardProps) {
  if (!question) {
    return (
      <Card className="p-6 text-center border-dashed border-brand-border">
        <p className="text-sm text-slate-400">Awaiting interview question...</p>
      </Card>
    );
  }

  const isFollowUp = followUpCount > 0;

  return (
    <Card className="p-5 border-brand-primary/30 bg-gradient-to-br from-brand-surface to-brand-surface-light shadow-lg relative overflow-hidden">
      {/* Decorative top-right accent */}
      <div className="absolute top-0 right-0 w-32 h-32 bg-brand-primary/5 rounded-full blur-2xl pointer-events-none" />

      {/* Header Badges */}
      <div className="flex flex-wrap items-center justify-between gap-2 mb-3">
        <div className="flex items-center gap-2">
          <Badge variant={isFollowUp ? 'warning' : 'primary'}>
            {isFollowUp ? `Follow-Up (${followUpCount})` : `Question ${currentIndex + 1} of ${totalQuestions}`}
          </Badge>

          {question.skill && (
            <span className="text-xs px-2.5 py-0.5 rounded-full bg-brand-surface border border-brand-border text-slate-300 font-medium">
              {question.skill}
            </span>
          )}

          {question.difficulty && (
            <span className="text-[11px] uppercase tracking-wider px-2 py-0.5 rounded text-slate-400 border border-brand-border capitalize">
              {question.difficulty}
            </span>
          )}
        </div>

        {question.question_type && (
          <span className="text-[11px] text-slate-400 font-medium uppercase tracking-wider">
            {question.question_type.replace('_', ' ')}
          </span>
        )}
      </div>

      {/* Main Question Text */}
      <h2 className="text-base sm:text-lg font-semibold text-white leading-relaxed tracking-tight">
        {question.question_text}
      </h2>

      {/* Helpful Hint Pill Reminder */}
      <div className="mt-4 pt-3 border-t border-brand-border/60 flex items-center justify-between text-xs text-slate-400">
        <div className="flex items-center gap-1.5">
          <HelpCircle className="w-3.5 h-3.5 text-brand-secondary" />
          <span>Need guidance? Click <strong>Request Hint</strong> below anytime.</span>
        </div>
        <span className="text-[11px] text-slate-500 flex items-center gap-1">
          <Sparkles className="w-3 h-3 text-brand-primary" /> Parallel Evaluated
        </span>
      </div>
    </Card>
  );
}
