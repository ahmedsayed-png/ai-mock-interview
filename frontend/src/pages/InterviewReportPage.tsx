import { useEffect } from 'react';
import { useParams, Link } from 'react-router-dom';
import { useQuery } from '@tanstack/react-query';
import confetti from 'canvas-confetti';
import {
  ArrowLeft,
  CheckCircle2,
  AlertTriangle,
  BookOpen,
  Sparkles,
  HelpCircle,
  FileText,
  ListOrdered,
  Calendar,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import { Button } from '../components/ui/Button';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { ScoreRing } from '../components/ui/ScoreRing';
import { formatDate } from '../utils/formatters';

export function InterviewReportPage() {
  const { sessionId } = useParams<{ sessionId: string }>();

  // Fetch report
  const { data: report, isLoading, isError, error } = useQuery({
    queryKey: ['interview-report', sessionId],
    queryFn: () => interviewApi.getReport(sessionId!),
    enabled: !!sessionId,
    retry: 1,
  });

  // Fetch session details for candidate info
  const { data: interview } = useQuery({
    queryKey: ['interview-detail', sessionId],
    queryFn: () => interviewApi.getInterview(sessionId!),
    enabled: !!sessionId,
  });

  // Confetti effect on mount
  useEffect(() => {
    if (report && (report.overall_score || 0) >= 6) {
      try {
        confetti({
          particleCount: 70,
          spread: 60,
          origin: { y: 0.6 },
          colors: ['#6366F1', '#14B8A6', '#10B981'],
        });
      } catch (e) {
        // Safe fallback
      }
    }
  }, [report]);

  if (isLoading) {
    return (
      <div className="py-24 text-center">
        <div className="w-8 h-8 border-2 border-brand-primary border-t-transparent rounded-full animate-spin mx-auto mb-3" />
        <p className="text-sm text-slate-400">Compiling comprehensive evaluation report...</p>
      </div>
    );
  }

  if (isError || !report) {
    return (
      <div className="max-w-lg mx-auto py-16 text-center animate-fade-in">
        <div className="w-12 h-12 rounded-xl bg-amber-500/10 border border-amber-500/20 text-amber-400 flex items-center justify-center mx-auto mb-4">
          <HelpCircle className="w-6 h-6" />
        </div>
        <h2 className="text-xl font-bold text-white">Evaluation Report Not Available</h2>
        <p className="text-xs text-slate-400 mt-2 leading-relaxed">
          {error instanceof Error
            ? error.message
            : 'The report has not yet been generated for this session. Complete or end the interview to generate the evaluation.'}
        </p>

        <div className="mt-6 flex flex-wrap justify-center gap-3">
          <Link to="/">
            <Button variant="outline" size="sm">
              <ArrowLeft className="w-4 h-4 mr-1.5" />
              Back to Dashboard
            </Button>
          </Link>
          <Link to={`/interviews/${sessionId}/workspace`}>
            <Button variant="primary" size="sm">
              Go to Workspace
            </Button>
          </Link>
        </div>
      </div>
    );
  }

  const overall = report.overall_score || 0;
  const technical = report.technical_score || 0;
  const communication = report.communication_score || 0;

  return (
    <div className="max-w-5xl mx-auto py-2 sm:py-6 space-y-8 animate-fade-in">
      {/* Top Header */}
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4 pb-4 border-b border-brand-border/60">
        <div>
          <Link
            to="/"
            className="inline-flex items-center text-xs text-slate-400 hover:text-slate-200 transition-colors mb-2"
          >
            <ArrowLeft className="w-3.5 h-3.5 mr-1" />
            Back to Dashboard
          </Link>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight flex items-center gap-2.5">
            <Sparkles className="w-7 h-7 text-brand-secondary" />
            <span>Interview Evaluation Report</span>
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Candidate:{' '}
            <span className="text-slate-200 font-semibold">
              {interview?.candidate_name || 'Candidate'}
            </span>{' '}
            • Role: <span className="text-slate-200">{interview?.job_role || 'Engineer'}</span> (
            <span className="capitalize">{interview?.experience_level || 'Mid'}</span>)
          </p>
        </div>

        <div className="flex items-center gap-2.5">
          <Link to={`/interviews/${sessionId}/history`}>
            <Button variant="secondary" size="sm">
              <ListOrdered className="w-4 h-4 mr-1.5" />
              View Full Transcript
            </Button>
          </Link>
        </div>
      </div>

      {/* Main Scorecards Row */}
      <div className="grid grid-cols-1 md:grid-cols-3 gap-5">
        {/* Overall Score */}
        <Card className="p-6 text-center border-brand-primary/30 bg-gradient-to-b from-brand-surface to-brand-surface-light relative overflow-hidden">
          <div className="absolute top-0 right-0 w-24 h-24 bg-brand-primary/10 rounded-full blur-xl pointer-events-none" />
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">
            Overall Composite Rating
          </p>
          <ScoreRing score={overall} size={110} strokeWidth={9} />
          <p className="text-xs text-slate-300 mt-4 max-w-[200px] mx-auto">
            {overall >= 7.5
              ? 'Strong hire recommendation with solid technical understanding and communication.'
              : overall >= 6.0
              ? 'Promising candidate with proficient fundamentals; some growth areas identified.'
              : 'Requires further preparation and development in key domain concepts.'}
          </p>
        </Card>

        {/* Technical Score */}
        <Card className="p-6 text-center border-brand-border">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">
            Technical Proficiency
          </p>
          <ScoreRing score={technical} size={110} strokeWidth={9} />
          <p className="text-xs text-slate-400 mt-4 max-w-[200px] mx-auto">
            Measures correctness, architectural depth, code quality, and edge case coverage.
          </p>
        </Card>

        {/* Communication Score */}
        <Card className="p-6 text-center border-brand-border">
          <p className="text-xs font-semibold text-slate-400 uppercase tracking-wider mb-4">
            Communication & Clarity
          </p>
          <ScoreRing score={communication} size={110} strokeWidth={9} />
          <p className="text-xs text-slate-400 mt-4 max-w-[200px] mx-auto">
            Measures structure, logical articulation, concise explanations, and clarity.
          </p>
        </Card>
      </div>

      {/* Summary Narrative Card */}
      {report.full_report && (
        <Card className="p-6">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <FileText className="w-4 h-4 text-brand-primary" />
              Executive Assessment Summary
            </CardTitle>
          </CardHeader>
          <p className="text-sm text-slate-300 leading-relaxed whitespace-pre-wrap bg-brand-dark/40 p-4 rounded-xl border border-brand-border/60">
            {report.full_report}
          </p>
        </Card>
      )}

      {/* Strengths & Weaknesses Grid */}
      <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
        {/* Key Strengths */}
        <Card className="p-6 border-emerald-500/20">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2 text-emerald-400">
              <CheckCircle2 className="w-5 h-5 text-emerald-400" />
              Key Strengths & Competencies
            </CardTitle>
          </CardHeader>
          {report.strengths?.length > 0 ? (
            <ul className="space-y-3">
              {report.strengths.map((item, idx) => (
                <li key={idx} className="flex items-start gap-2.5 text-xs text-slate-300 leading-relaxed">
                  <span className="w-1.5 h-1.5 rounded-full bg-emerald-400 mt-1.5 shrink-0" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500">No specific strengths recorded.</p>
          )}
        </Card>

        {/* Areas for Growth / Weaknesses */}
        <Card className="p-6 border-amber-500/20">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2 text-amber-400">
              <AlertTriangle className="w-5 h-5 text-amber-400" />
              Areas for Growth & Missing Concepts
            </CardTitle>
          </CardHeader>
          {report.weaknesses?.length > 0 ? (
            <ul className="space-y-3">
              {report.weaknesses.map((item, idx) => (
                <li key={idx} className="flex items-start gap-2.5 text-xs text-slate-300 leading-relaxed">
                  <span className="w-1.5 h-1.5 rounded-full bg-amber-400 mt-1.5 shrink-0" />
                  <span>{item}</span>
                </li>
              ))}
            </ul>
          ) : (
            <p className="text-xs text-slate-500">No specific deficiencies noted.</p>
          )}
        </Card>
      </div>

      {/* Recommendations Card */}
      {report.recommendations?.length > 0 && (
        <Card className="p-6">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2 text-indigo-400">
              <Sparkles className="w-5 h-5 text-indigo-400" />
              Targeted Recommendations
            </CardTitle>
          </CardHeader>
          <div className="grid grid-cols-1 sm:grid-cols-2 gap-3">
            {report.recommendations.map((rec, idx) => (
              <div
                key={idx}
                className="p-3.5 rounded-xl bg-brand-surface-light/60 border border-brand-border/60 text-xs text-slate-300 leading-relaxed flex items-start gap-2.5"
              >
                <span className="w-5 h-5 rounded-full bg-brand-primary/20 text-brand-primary font-bold text-[11px] flex items-center justify-center shrink-0">
                  {idx + 1}
                </span>
                <span>{rec}</span>
              </div>
            ))}
          </div>
        </Card>
      )}

      {/* Structured Learning Roadmap */}
      {report.learning_plan && (
        <Card className="p-6 border-brand-primary/20 bg-gradient-to-br from-brand-surface via-brand-surface-light to-brand-surface">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2 text-white">
              <BookOpen className="w-5 h-5 text-brand-secondary" />
              Personalized Learning & Study Roadmap
            </CardTitle>
          </CardHeader>

          <div className="space-y-4">
            {Array.isArray(report.learning_plan) ? (
              report.learning_plan.map((item: any, idx: number) => (
                <div
                  key={idx}
                  className="p-4 rounded-xl bg-brand-dark/50 border border-brand-border/60 space-y-1.5"
                >
                  <div className="flex items-center justify-between">
                    <span className="text-xs font-semibold text-brand-secondary">
                      {item.module || item.topic || `Phase ${idx + 1}`}
                    </span>
                    {item.duration && (
                      <span className="text-[11px] text-slate-400">{item.duration}</span>
                    )}
                  </div>
                  <p className="text-xs text-slate-300 leading-relaxed">
                    {item.description || item.focus || JSON.stringify(item)}
                  </p>
                </div>
              ))
            ) : typeof report.learning_plan === 'object' ? (
              <div className="p-4 rounded-xl bg-brand-dark/50 border border-brand-border/60 text-xs text-slate-300 leading-relaxed space-y-3">
                {Object.entries(report.learning_plan).map(([key, val], idx) => (
                  <div key={idx} className="pb-2 border-b border-brand-border/40 last:border-b-0">
                    <span className="font-semibold text-brand-secondary capitalize">
                      {key.replace(/_/g, ' ')}:
                    </span>
                    <p className="mt-0.5 text-slate-300">
                      {typeof val === 'object' ? JSON.stringify(val, null, 2) : String(val)}
                    </p>
                  </div>
                ))}
              </div>
            ) : (
              <p className="text-xs text-slate-300 whitespace-pre-wrap bg-brand-dark/50 p-4 rounded-xl border border-brand-border/60">
                {String(report.learning_plan)}
              </p>
            )}
          </div>
        </Card>
      )}

      {/* Footer Info */}
      <div className="pt-4 border-t border-brand-border/60 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
        <div className="flex items-center gap-1.5">
          <Calendar className="w-3.5 h-3.5" />
          <span>Report generated {formatDate(report.created_at)}</span>
        </div>
        <div className="flex flex-wrap items-center gap-3">
          <Link to={`/skill-gaps?session_id=${sessionId}`}>
            <Button variant="primary" size="sm">
              Analyze Skill Gaps
            </Button>
          </Link>
          <Link to={`/roadmap?session_id=${sessionId}`}>
            <Button variant="outline" size="sm">
              Learning Roadmap
            </Button>
          </Link>
          <Link to="/">
            <Button variant="outline" size="sm">
              Return to Dashboard
            </Button>
          </Link>
          <Link to={`/interviews/${sessionId}/history`}>
            <Button variant="secondary" size="sm">
              View Transcript History
            </Button>
          </Link>
        </div>
      </div>
    </div>
  );
}
