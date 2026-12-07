import { useEffect, useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import { useNavigate, useSearchParams } from 'react-router-dom';
import {
  Target,
  Sparkles,
  CheckCircle2,
  AlertTriangle,
  ArrowRight,
  Layers,
} from 'lucide-react';
import { featuresApi } from '../services/featuresApi';
import { SkillGapAnalysis } from '../types/features';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';

export function SkillGapAnalysisPage() {
  const [searchParams] = useSearchParams();
  const navigate = useNavigate();
  const initialSession = searchParams.get('session_id') || '';

  const [selectedSessionId, setSelectedSessionId] = useState(initialSession);
  const [selectedResumeAnalysisId, setSelectedResumeAnalysisId] = useState('');
  const [analysis, setAnalysis] = useState<SkillGapAnalysis | null>(null);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const { data: historyData } = useQuery({
    queryKey: ['performance-history'],
    queryFn: () => featuresApi.getPerformanceHistory(),
  });

  const { data: resumeAnalysesData } = useQuery({
    queryKey: ['resume-analyses-all'],
    queryFn: () => featuresApi.listResumeAnalyses(),
  });

  useEffect(() => {
    if (initialSession) {
      featuresApi
        .getSkillGapBySession(initialSession)
        .then((res) => setAnalysis(res))
        .catch(() => {
          // Not yet generated; user can click Generate
        });
    }
  }, [initialSession]);

  const generateMutation = useMutation({
    mutationFn: (force: boolean) =>
      featuresApi.generateSkillGap({
        session_id: selectedSessionId,
        resume_analysis_id: selectedResumeAnalysisId || undefined,
        force_regenerate: force,
      }),
    onSuccess: (res) => {
      setErrorMsg(null);
      setAnalysis(res);
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const completedSessions = historyData?.items || [];
  const resumeAnalyses = resumeAnalysesData?.items || [];

  const categories = [
    'Technical Skills',
    'Problem-Solving Skills',
    'Communication Skills',
    'Role-Specific Skills',
  ] as const;

  return (
    <div className="space-y-8 animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <Target className="w-6 h-6 text-brand-primary" />
            Skill Gap Analysis
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Evidence-based breakdown of evaluated interview skills versus role expectations, separated from resume claims.
          </p>
        </div>
        {analysis && (
          <Button
            onClick={() => navigate(`/roadmap?skill_gap_analysis_id=${analysis.id}&session_id=${analysis.session_id}`)}
          >
            Generate Learning Roadmap
            <ArrowRight className="w-4 h-4 ml-2" />
          </Button>
        )}
      </div>

      {/* Selector Card */}
      <Card className="space-y-4">
        <CardHeader>
          <CardTitle className="text-base">Select Completed Interview Session</CardTitle>
        </CardHeader>

        {completedSessions.length === 0 ? (
          <div className="p-4 rounded-lg bg-brand-dark/50 border border-brand-border text-sm text-slate-400">
            No completed interviews found yet. Complete a mock interview first to run Skill Gap Analysis.
          </div>
        ) : (
          <div className="grid grid-cols-1 md:grid-cols-2 gap-4">
            <div>
              <label className="block text-xs text-slate-400 mb-1">Completed Interview</label>
              <select
                value={selectedSessionId}
                onChange={(e) => setSelectedSessionId(e.target.value)}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              >
                <option value="">-- Select a completed interview --</option>
                {completedSessions.map((s) => (
                  <option key={s.session_id} value={s.session_id}>
                    {s.job_role} ({s.experience_level}) — Score: {s.overall_score ?? 'N/A'}/10
                  </option>
                ))}
              </select>
            </div>
            <div>
              <label className="block text-xs text-slate-400 mb-1">Optional Resume Analysis Context</label>
              <select
                value={selectedResumeAnalysisId}
                onChange={(e) => setSelectedResumeAnalysisId(e.target.value)}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              >
                <option value="">-- None --</option>
                {resumeAnalyses.map((r) => (
                  <option key={r.id} value={r.id}>
                    {r.job_title} ({r.overall_match_score.toFixed(0)}% resume match)
                  </option>
                ))}
              </select>
            </div>
          </div>
        )}

        {errorMsg && (
          <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
            {errorMsg}
          </div>
        )}

        <div className="flex gap-3">
          <Button
            disabled={!selectedSessionId || generateMutation.isPending}
            onClick={() => generateMutation.mutate(false)}
          >
            <Sparkles className="w-4 h-4 mr-2" />
            {generateMutation.isPending ? 'Analyzing...' : 'Analyze Skill Gaps'}
          </Button>
          {analysis && (
            <Button
              variant="outline"
              disabled={!selectedSessionId || generateMutation.isPending}
              onClick={() => generateMutation.mutate(true)}
            >
              Recalculate
            </Button>
          )}
        </div>
      </Card>

      {analysis && (
        <div className="space-y-6">
          {/* Overview */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <Card className="md:col-span-2 flex items-center justify-between gap-4">
              <div>
                <p className="text-xs uppercase tracking-wider text-slate-400">Overall Job Readiness</p>
                <h2 className="text-lg font-bold text-white mt-1">{analysis.job_role}</h2>
                <p className="text-xs text-slate-300 mt-2 leading-relaxed">{analysis.summary}</p>
              </div>
              <div className="shrink-0 text-center bg-brand-dark/60 border border-brand-border rounded-xl px-5 py-3">
                <p className="text-3xl font-extrabold text-brand-primary">
                  {analysis.overall_readiness_score.toFixed(1)}
                </p>
                <p className="text-[11px] text-slate-400">out of 100</p>
              </div>
            </Card>

            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Meeting Expectations</p>
              <p className="text-2xl font-bold text-emerald-400 mt-1">
                {analysis.skills_meeting_expectations.length}
              </p>
              <p className="text-xs text-slate-400 mt-1 truncate">
                {analysis.skills_meeting_expectations.join(', ') || 'None yet'}
              </p>
            </Card>

            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Critical Gaps</p>
              <p className="text-2xl font-bold text-rose-400 mt-1">
                {analysis.critical_skill_gaps.length}
              </p>
              <p className="text-xs text-slate-400 mt-1">Gap &ge; 20 points</p>
            </Card>
          </div>

          {/* Categorized Skill Breakdown */}
          {categories.map((cat) => {
            const items = analysis.skill_breakdown.filter((b) => b.category === cat);
            if (items.length === 0) return null;
            return (
              <Card key={cat} className="space-y-4">
                <CardHeader>
                  <CardTitle className="flex items-center gap-2 text-base">
                    <Layers className="w-4 h-4 text-brand-secondary" />
                    {cat}
                  </CardTitle>
                </CardHeader>
                <div className="space-y-4">
                  {items.map((item) => (
                    <div
                      key={item.skill_name}
                      className="p-4 rounded-xl bg-brand-dark/50 border border-brand-border space-y-3"
                    >
                      <div className="flex flex-wrap items-center justify-between gap-2">
                        <div className="flex items-center gap-2">
                          <span className="font-semibold text-white">{item.skill_name}</span>
                          <Badge
                            variant={
                              item.evaluation_basis === 'directly_evaluated'
                                ? 'primary'
                                : item.evaluation_basis === 'inferred'
                                ? 'warning'
                                : 'default'
                            }
                          >
                            {item.evaluation_basis.replace('_', ' ')}
                          </Badge>
                          <Badge variant="default">source: {item.evidence_source}</Badge>
                        </div>
                        <div className="text-xs text-slate-300">
                          {item.current_proficiency !== null && item.current_proficiency !== undefined ? (
                            <span>
                              Current: <strong className="text-white">{item.current_proficiency.toFixed(1)}</strong> / Expected:{' '}
                              <strong className="text-white">{item.expected_proficiency?.toFixed(1) ?? 'N/A'}</strong>{' '}
                              {item.gap_score !== null && item.gap_score !== undefined && (
                                <span className={item.gap_score > 0 ? 'text-amber-400 ml-2' : 'text-emerald-400 ml-2'}>
                                  (Gap: {item.gap_score.toFixed(1)})
                                </span>
                              )}
                            </span>
                          ) : (
                            <span className="text-slate-400">Unevaluated (no score invented)</span>
                          )}
                        </div>
                      </div>

                      {item.current_proficiency !== null && item.current_proficiency !== undefined && (
                        <div className="relative h-2.5 rounded-full bg-slate-800 overflow-hidden">
                          <div
                            className="h-full bg-brand-primary rounded-full"
                            style={{ width: `${Math.min(100, item.current_proficiency)}%` }}
                          />
                          {item.expected_proficiency !== null && item.expected_proficiency !== undefined && (
                            <div
                              className="absolute top-0 bottom-0 w-0.5 bg-amber-400"
                              style={{ left: `${Math.min(100, item.expected_proficiency)}%` }}
                              title={`Expected: ${item.expected_proficiency}`}
                            />
                          )}
                        </div>
                      )}

                      {item.supporting_evidence.length > 0 && (
                        <div className="text-xs text-slate-400 space-y-1">
                          {item.supporting_evidence.map((ev, i) => (
                            <p key={i}>• {ev}</p>
                          ))}
                        </div>
                      )}

                      <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs">
                        {item.strengths.length > 0 && (
                          <div className="text-emerald-300">
                            <p className="font-semibold flex items-center gap-1 mb-1">
                              <CheckCircle2 className="w-3.5 h-3.5" /> Strengths
                            </p>
                            {item.strengths.map((s, i) => (
                              <p key={i}>• {s}</p>
                            ))}
                          </div>
                        )}
                        {(item.weaknesses.length > 0 || item.recommendations.length > 0) && (
                          <div className="text-amber-300">
                            <p className="font-semibold flex items-center gap-1 mb-1">
                              <AlertTriangle className="w-3.5 h-3.5" /> Weaknesses & Recommendations
                            </p>
                            {item.weaknesses.map((w, i) => (
                              <p key={`w-${i}`}>• {w}</p>
                            ))}
                            {item.recommendations.map((r, i) => (
                              <p key={`r-${i}`} className="text-slate-300">→ {r}</p>
                            ))}
                          </div>
                        )}
                      </div>
                    </div>
                  ))}
                </div>
              </Card>
            );
          })}
        </div>
      )}
    </div>
  );
}
