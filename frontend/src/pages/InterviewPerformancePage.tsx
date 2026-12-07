import { useState } from 'react';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  TrendingUp,
  TrendingDown,
  AlertTriangle,
  GitCompare,
  BarChart2,
  CheckCircle2,
} from 'lucide-react';
import { featuresApi } from '../services/featuresApi';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { formatDate } from '../utils/formatters';

export function InterviewPerformancePage() {
  const [roleFilter, setRoleFilter] = useState('');
  const [typeFilter, setTypeFilter] = useState('');
  const [selectedIds, setSelectedIds] = useState<string[]>([]);

  const { data: historyData, isLoading: loadingHistory } = useQuery({
    queryKey: ['perf-history', roleFilter, typeFilter],
    queryFn: () =>
      featuresApi.getPerformanceHistory({
        job_role: roleFilter.trim() || undefined,
        interview_type: typeFilter || undefined,
      }),
  });

  const { data: trendsData } = useQuery({
    queryKey: ['perf-trends', roleFilter, typeFilter],
    queryFn: () =>
      featuresApi.getPerformanceTrends({
        job_role: roleFilter.trim() || undefined,
        interview_type: typeFilter || undefined,
      }),
  });

  const compareMutation = useMutation({
    mutationFn: (ids: string[]) => featuresApi.compareInterviews(ids),
  });

  const sessions = historyData?.items || [];

  const toggleSelect = (id: string) => {
    setSelectedIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div className="space-y-8 animate-fade-in">
      <div>
        <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
          <BarChart2 className="w-6 h-6 text-brand-primary" />
          Interview Performance Comparison
        </h1>
        <p className="text-sm text-slate-400 mt-1">
          Track historical progress across completed interviews, identify repeated weaknesses, and compare sessions side by side.
        </p>
      </div>

      {/* Filters */}
      <Card className="flex flex-col sm:flex-row gap-4">
        <input
          type="text"
          placeholder="Filter by job role..."
          value={roleFilter}
          onChange={(e) => setRoleFilter(e.target.value)}
          className="flex-1 rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white placeholder-slate-500"
        />
        <select
          value={typeFilter}
          onChange={(e) => setTypeFilter(e.target.value)}
          className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
        >
          <option value="">All Interview Types</option>
          <option value="technical">Technical</option>
          <option value="behavioral">Behavioral</option>
          <option value="mixed">Mixed</option>
        </select>
      </Card>

      {/* Trends Overview */}
      {trendsData && (
        <div className="space-y-6">
          <Card className="space-y-4">
            <CardHeader>
              <CardTitle className="text-base">Performance Trends</CardTitle>
            </CardHeader>
            <p className="text-sm text-slate-300">{trendsData.summary}</p>

            {!trendsData.has_sufficient_data ? (
              <div className="p-4 rounded-lg bg-brand-dark/50 border border-brand-border text-xs text-slate-400">
                {trendsData.total_completed_interviews === 0
                  ? 'No completed interviews yet. Complete interviews to unlock trend charts.'
                  : 'Complete at least one more interview to visualize score progression over time.'}
              </div>
            ) : (
              <div className="space-y-4">
                {/* Score Progression Bar Chart (Real Historical Data) */}
                <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-4 gap-3">
                  {trendsData.trend_points.map((pt, idx) => (
                    <div key={pt.session_id} className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border space-y-2">
                      <div className="flex justify-between items-center text-xs">
                        <span className="font-semibold text-white">#{idx + 1} {pt.job_role}</span>
                        <Badge variant="default">{pt.interview_type}</Badge>
                      </div>
                      <p className="text-[11px] text-slate-500">{formatDate(pt.date)}</p>
                      <div className="space-y-1 text-xs">
                        <div className="flex justify-between">
                          <span className="text-slate-400">Overall</span>
                          <span className="font-bold text-brand-primary">{pt.overall_score ?? 'N/A'}/10</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Technical</span>
                          <span className="text-slate-200">{pt.technical_score ?? 'N/A'}/10</span>
                        </div>
                        <div className="flex justify-between">
                          <span className="text-slate-400">Communication</span>
                          <span className="text-slate-200">{pt.communication_score ?? 'N/A'}/10</span>
                        </div>
                      </div>
                    </div>
                  ))}
                </div>

                {/* Improved / Declined / Repeated Weaknesses */}
                <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                  <div className="p-3 rounded-lg bg-emerald-500/5 border border-emerald-500/20 space-y-1.5">
                    <p className="text-xs font-semibold text-emerald-400 flex items-center gap-1.5">
                      <TrendingUp className="w-4 h-4" /> Improved Skills
                    </p>
                    {trendsData.improved_skills.length === 0 ? (
                      <p className="text-xs text-slate-500">No skill improvements detected yet.</p>
                    ) : (
                      trendsData.improved_skills.map((s) => (
                        <p key={s.skill} className="text-xs text-slate-200">
                          {s.skill}: {s.first_score} → {s.latest_score} (+{s.delta})
                        </p>
                      ))
                    )}
                  </div>

                  <div className="p-3 rounded-lg bg-rose-500/5 border border-rose-500/20 space-y-1.5">
                    <p className="text-xs font-semibold text-rose-400 flex items-center gap-1.5">
                      <TrendingDown className="w-4 h-4" /> Declined Skills
                    </p>
                    {trendsData.declined_skills.length === 0 ? (
                      <p className="text-xs text-slate-500">No declined skills.</p>
                    ) : (
                      trendsData.declined_skills.map((s) => (
                        <p key={s.skill} className="text-xs text-slate-200">
                          {s.skill}: {s.first_score} → {s.latest_score} ({s.delta})
                        </p>
                      ))
                    )}
                  </div>

                  <div className="p-3 rounded-lg bg-amber-500/5 border border-amber-500/20 space-y-1.5">
                    <p className="text-xs font-semibold text-amber-400 flex items-center gap-1.5">
                      <AlertTriangle className="w-4 h-4" /> Repeated Weaknesses
                    </p>
                    {trendsData.repeated_weaknesses.length === 0 ? (
                      <p className="text-xs text-slate-500">No repeated weaknesses across sessions.</p>
                    ) : (
                      trendsData.repeated_weaknesses.map((w, i) => (
                        <p key={i} className="text-xs text-slate-200">
                          • {w.weakness} ({w.count}x)
                        </p>
                      ))
                    )}
                  </div>
                </div>
              </div>
            )}
          </Card>
        </div>
      )}

      {/* Completed Interviews Selection & Comparison */}
      <Card className="space-y-4">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="text-base">Completed Interview History ({sessions.length})</CardTitle>
          <Button
            size="sm"
            disabled={selectedIds.length < 2 || compareMutation.isPending}
            onClick={() => compareMutation.mutate(selectedIds)}
          >
            <GitCompare className="w-4 h-4 mr-2" />
            Compare Selected ({selectedIds.length})
          </Button>
        </CardHeader>

        {loadingHistory ? (
          <p className="text-xs text-slate-400">Loading completed interviews...</p>
        ) : sessions.length === 0 ? (
          <p className="text-sm text-slate-400">No completed interviews available.</p>
        ) : (
          <div className="space-y-2">
            {sessions.map((s) => (
              <div
                key={s.session_id}
                className="p-3 rounded-lg bg-brand-dark/40 border border-brand-border flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={selectedIds.includes(s.session_id)}
                    onChange={() => toggleSelect(s.session_id)}
                    aria-label={`Select ${s.job_role}`}
                  />
                  <div>
                    <p className="text-sm font-semibold text-white">
                      {s.job_role} ({s.experience_level})
                    </p>
                    <p className="text-xs text-slate-400">
                      {s.interview_type} • {formatDate(s.completed_at || s.created_at)}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-3 text-xs">
                  <Badge variant="primary">Overall: {s.overall_score ?? 'N/A'}/10</Badge>
                  <span className="text-slate-400">Tech: {s.technical_score ?? 'N/A'}</span>
                  <span className="text-slate-400">Comm: {s.communication_score ?? 'N/A'}</span>
                </div>
              </div>
            ))}
          </div>
        )}

        {compareMutation.data && (
          <div className="mt-4 p-4 rounded-xl bg-brand-dark/70 border border-brand-primary/30 space-y-4">
            <div className="flex flex-wrap items-center justify-between gap-2">
              <p className="text-sm font-bold text-white">{compareMutation.data.summary}</p>
              <Badge variant={compareMutation.data.is_directly_comparable ? 'success' : 'warning'}>
                {compareMutation.data.is_directly_comparable ? 'Directly Comparable' : 'Comparability Warnings'}
              </Badge>
            </div>

            {compareMutation.data.comparability_warnings.length > 0 && (
              <div className="p-3 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-300 space-y-1">
                {compareMutation.data.comparability_warnings.map((w, i) => (
                  <p key={i}>• {w}</p>
                ))}
              </div>
            )}

            {compareMutation.data.skill_comparison.length > 0 && (
              <div className="overflow-x-auto">
                <table className="w-full text-xs text-left">
                  <thead className="text-slate-400 border-b border-brand-border">
                    <tr>
                      <th className="py-2 pr-4">Skill</th>
                      {compareMutation.data.sessions.map((sess, i) => (
                        <th key={sess.session_id} className="py-2 pr-4">
                          Session #{i + 1} ({sess.job_role})
                        </th>
                      ))}
                      <th className="py-2">Delta</th>
                    </tr>
                  </thead>
                  <tbody className="divide-y divide-brand-border/50 text-slate-200">
                    {compareMutation.data.skill_comparison.map((row) => (
                      <tr key={row.skill}>
                        <td className="py-2 pr-4 font-semibold">{row.skill}</td>
                        {compareMutation.data!.sessions.map((sess) => (
                          <td key={sess.session_id} className="py-2 pr-4">
                            {row.scores_by_session[sess.session_id] ?? '—'}
                          </td>
                        ))}
                        <td className="py-2">
                          {row.delta !== null && row.delta !== undefined ? (
                            <span className={row.delta >= 0 ? 'text-emerald-400' : 'text-rose-400'}>
                              {row.delta > 0 ? `+${row.delta}` : row.delta}
                            </span>
                          ) : (
                            '—'
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>
            )}

            <div className="grid grid-cols-1 md:grid-cols-2 gap-4 text-xs">
              {compareMutation.data.sessions.map((sess, i) => (
                <div key={sess.session_id} className="p-3 rounded-lg bg-brand-surface/50 border border-brand-border space-y-1">
                  <p className="font-semibold text-white">
                    Session #{i + 1}: {sess.job_role} ({sess.overall_score ?? 'N/A'}/10)
                  </p>
                  {sess.strengths.slice(0, 2).map((st, idx) => (
                    <p key={idx} className="text-emerald-300 flex items-center gap-1">
                      <CheckCircle2 className="w-3 h-3 shrink-0" /> {st}
                    </p>
                  ))}
                  {sess.weaknesses.slice(0, 2).map((wk, idx) => (
                    <p key={idx} className="text-amber-300">• {wk}</p>
                  ))}
                </div>
              ))}
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
