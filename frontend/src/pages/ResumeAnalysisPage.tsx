import React, { useEffect, useMemo, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useNavigate } from 'react-router-dom';
import {
  FileUp,
  FileText,
  Briefcase,
  CheckCircle2,
  AlertTriangle,
  Sparkles,
  Trash2,
  ArrowRight,
  BarChart3,
  Lightbulb,
  Search,
  RefreshCw,
  MapPin,
} from 'lucide-react';
import { ApiError } from '../services/api';
import { featuresApi } from '../services/featuresApi';
import { ResumeItem, ResumeJobAnalysis } from '../types/features';
import { ERPNextJobOpeningProfile } from '../types/interview';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { formatDate } from '../utils/formatters';

function formatUserFriendlyError(err: unknown, context: 'upload' | 'analyze' | 'openings'): string {
  if (err instanceof ApiError) {
    if (err.status === 401 || err.status === 403) {
      return context === 'openings'
        ? 'Permission required (HTTP 403): You do not have access to view job openings. You can still use Manual Job Description.'
        : 'Permission denied: You do not have permission to access or analyze this resume.';
    }
    if (err.status === 404) {
      return context === 'analyze'
        ? 'The selected resume could not be found. It may have been deleted—please upload or select another resume.'
        : 'The requested resource could not be found.';
    }
    if (err.status === 422) {
      return err.message || 'The selected job opening is closed or invalid.';
    }
    if (err.status === 503) {
      return 'The ERPNext job catalog is temporarily unavailable. Please retry or use Manual Job Description.';
    }
  }
  const msg = err instanceof Error ? err.message : 'An unexpected error occurred.';
  if (/not found/i.test(msg)) {
    return 'The selected resume could not be found. It may have been deleted—please upload or select another resume.';
  }
  return msg;
}

export function ResumeAnalysisPage() {
  const navigate = useNavigate();
  const queryClient = useQueryClient();

  const [selectedResumeId, setSelectedResumeId] = useState<string>('');
  const [jdMode, setJdMode] = useState<'manual' | 'erpnext'>('manual');
  const [erpnextOpening, setErpnextOpening] = useState('');
  const [openingSearch, setOpeningSearch] = useState('');
  const [jobTitle, setJobTitle] = useState('');
  const [jobDescription, setJobDescription] = useState('');
  const [activeAnalysis, setActiveAnalysis] = useState<ResumeJobAnalysis | null>(null);
  const [compareIds, setCompareIds] = useState<string[]>([]);
  const [uploadError, setUploadError] = useState<string | null>(null);
  const [uploadSuccess, setUploadSuccess] = useState<string | null>(null);
  const [analyzeError, setAnalyzeError] = useState<string | null>(null);

  const {
    data: resumesData,
    isLoading: loadingResumes,
    isFetching: fetchingResumes,
    isError: resumesError,
    refetch: refetchResumes,
  } = useQuery({
    queryKey: ['resumes'],
    queryFn: () => featuresApi.listResumes(),
  });

  const {
    data: erpnextData,
    isLoading: loadingErpnext,
    isError: erpnextIsError,
    error: erpnextError,
    refetch: refetchErpnext,
  } = useQuery({
    queryKey: ['resume-job-openings-catalog'],
    queryFn: () => featuresApi.listJobOpeningsCatalog({ limit: 200 }),
    staleTime: 30_000,
    retry: (failureCount, err) =>
      !(err instanceof ApiError && (err.status === 401 || err.status === 403)) && failureCount < 1,
  });

  const erpnextAuthDenied =
    erpnextIsError && erpnextError instanceof ApiError && (erpnextError.status === 401 || erpnextError.status === 403);

  const { data: analysesData } = useQuery({
    queryKey: ['resume-analyses', selectedResumeId],
    queryFn: () => featuresApi.listResumeAnalyses(selectedResumeId || undefined),
  });

  const resumes = useMemo(() => resumesData?.items || [], [resumesData?.items]);
  const analyses = analysesData?.items || [];
  const erpOpenings: ERPNextJobOpeningProfile[] = useMemo(
    () => erpnextData?.items || [],
    [erpnextData?.items],
  );

  const filteredOpenings = useMemo(() => {
    const q = openingSearch.trim().toLowerCase();
    if (!q) return erpOpenings;
    return erpOpenings.filter(
      (o) =>
        o.job_title.toLowerCase().includes(q) ||
        o.job_opening_id.toLowerCase().includes(q) ||
        o.designation.toLowerCase().includes(q) ||
        o.category.toLowerCase().includes(q) ||
        o.technical_skills.some((s) => s.toLowerCase().includes(q)),
    );
  }, [erpOpenings, openingSearch]);

  const selectedOpeningProfile = useMemo(
    () => erpOpenings.find((o) => o.job_opening_id === erpnextOpening),
    [erpOpenings, erpnextOpening],
  );

  const uploadMutation = useMutation({
    mutationFn: (file: File) => featuresApi.uploadResume(file),
    onSuccess: (res) => {
      setUploadError(null);
      setAnalyzeError(null);
      setUploadSuccess(`Uploaded "${res.original_filename}" and selected it for analysis.`);
      queryClient.setQueryData<{ items: ResumeItem[]; total: number } | undefined>(
        ['resumes'],
        (old) => {
          const prevItems = old?.items || [];
          const filtered = prevItems.filter((item) => item.id !== res.id);
          return {
            items: [res, ...filtered],
            total: (old?.total ?? prevItems.length) + (prevItems.some((item) => item.id === res.id) ? 0 : 1),
          };
        },
      );
      setSelectedResumeId(res.id);
      queryClient.invalidateQueries({ queryKey: ['resumes'] });
    },
    onError: (err: unknown) => {
      setUploadSuccess(null);
      setUploadError(formatUserFriendlyError(err, 'upload'));
    },
  });

  // Synchronize selectedResumeId with persisted resumes list (prevents stale/deleted IDs)
  useEffect(() => {
    if (loadingResumes || fetchingResumes || !resumesData || uploadMutation.isPending) return;
    if (resumes.length === 0) {
      if (selectedResumeId) setSelectedResumeId('');
      return;
    }
    const exists = resumes.some((r) => r.id === selectedResumeId);
    if (!selectedResumeId || !exists) {
      setSelectedResumeId(resumes[0].id);
    }
  }, [loadingResumes, fetchingResumes, resumesData, resumes, selectedResumeId, uploadMutation.isPending]);

  const deleteMutation = useMutation({
    mutationFn: (id: string) => featuresApi.deleteResume(id),
    onSuccess: (_, deletedId) => {
      setUploadSuccess(null);
      setAnalyzeError(null);
      if (selectedResumeId === deletedId) setSelectedResumeId('');
      if (activeAnalysis?.resume_id === deletedId) setActiveAnalysis(null);
      queryClient.invalidateQueries({ queryKey: ['resumes'] });
      queryClient.invalidateQueries({ queryKey: ['resume-analyses'] });
    },
  });

  const analyzeMutation = useMutation({
    mutationFn: () =>
      featuresApi.analyzeResume(selectedResumeId, {
        erpnext_job_opening: jdMode === 'erpnext' ? erpnextOpening : undefined,
        job_title: jdMode === 'manual' ? jobTitle || undefined : undefined,
        job_description: jdMode === 'manual' ? jobDescription : undefined,
      }),
    onSuccess: (res) => {
      setAnalyzeError(null);
      setActiveAnalysis(res);
      queryClient.invalidateQueries({ queryKey: ['resume-analyses'] });
    },
    onError: (err: unknown) => {
      setAnalyzeError(formatUserFriendlyError(err, 'analyze'));
      queryClient.invalidateQueries({ queryKey: ['resumes'] });
    },
  });

  const compareMutation = useMutation({
    mutationFn: (ids: string[]) => featuresApi.compareResumeAnalyses(ids),
  });

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      uploadMutation.mutate(file);
      e.target.value = '';
    }
  };

  const toggleCompare = (id: string) => {
    setCompareIds((prev) => (prev.includes(id) ? prev.filter((x) => x !== id) : [...prev, id]));
  };

  return (
    <div className="space-y-8 animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <FileText className="w-6 h-6 text-brand-primary" />
            Resume vs Job Description Analysis
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Upload your resume (PDF, DOCX, TXT) and evaluate qualification match against an ERPNext Job Opening or manual job description.
          </p>
        </div>
        {activeAnalysis && (
          <Button
            variant="secondary"
            onClick={() => navigate(`/create?job_role=${encodeURIComponent(activeAnalysis.job_title)}`)}
          >
            Start Mock Interview for {activeAnalysis.job_title}
            <ArrowRight className="w-4 h-4 ml-2" />
          </Button>
        )}
      </div>

      {/* Upload & JD Input Grid */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
        {/* Left: Resume Upload & Selector */}
        <Card className="lg:col-span-5 space-y-4">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <FileUp className="w-4 h-4 text-brand-primary" />
              1. Upload or Select Resume
            </CardTitle>
          </CardHeader>

          <label className="block border-2 border-dashed border-brand-border hover:border-brand-primary/60 rounded-xl p-5 text-center cursor-pointer transition-colors bg-brand-dark/40">
            <input
              type="file"
              accept=".pdf,.docx,.txt"
              onChange={handleFileChange}
              className="hidden"
              disabled={uploadMutation.isPending}
            />
            <FileUp className="w-7 h-7 text-brand-primary mx-auto mb-2" />
            <p className="text-sm font-medium text-white">
              {uploadMutation.isPending ? 'Parsing & extracting resume...' : 'Click to upload PDF, DOCX, or TXT'}
            </p>
            <p className="text-xs text-slate-400 mt-1">Max 5 MB • Text-based PDF, DOCX, or TXT</p>
          </label>

          {uploadSuccess && (
            <div
              data-testid="resume-upload-success"
              className="p-3 rounded-lg bg-emerald-500/10 border border-emerald-500/30 text-xs text-emerald-300 flex items-start gap-2"
            >
              <CheckCircle2 className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{uploadSuccess}</span>
            </div>
          )}

          {uploadError && (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-start gap-2">
              <AlertTriangle className="w-4 h-4 shrink-0 mt-0.5" />
              <span>{uploadError}</span>
            </div>
          )}

          <div className="space-y-2">
            <p className="text-xs font-semibold uppercase tracking-wider text-slate-400">Your Uploaded Resumes</p>
            {loadingResumes ? (
              <p className="text-xs text-slate-500">Loading resumes...</p>
            ) : resumesError ? (
              <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-center justify-between gap-2">
                <span>Failed to load uploaded resumes.</span>
                <Button type="button" size="sm" variant="ghost" onClick={() => refetchResumes()}>
                  <RefreshCw className="w-3.5 h-3.5 mr-1" />
                  Retry
                </Button>
              </div>
            ) : resumes.length === 0 ? (
              <p className="text-xs text-slate-500">No resumes uploaded yet.</p>
            ) : (
              <div className="space-y-2 max-h-60 overflow-y-auto pr-1">
                {resumes.map((r) => (
                  <div
                    key={r.id}
                    data-testid={`resume-item-${r.id}`}
                    onClick={() => {
                      setSelectedResumeId(r.id);
                      setAnalyzeError(null);
                    }}
                    className={`p-3 rounded-lg border cursor-pointer flex items-center justify-between transition-colors ${
                      selectedResumeId === r.id
                        ? 'bg-brand-primary/15 border-brand-primary text-white'
                        : 'bg-brand-dark/50 border-brand-border text-slate-300 hover:border-slate-600'
                    }`}
                  >
                    <div className="min-w-0">
                      <p className="text-sm font-medium truncate">{r.original_filename}</p>
                      <p className="text-xs text-slate-400">
                        {(r.file_size_bytes / 1024).toFixed(1)} KB • {formatDate(r.created_at)}
                        {selectedResumeId === r.id ? ' • Selected' : ''}
                      </p>
                    </div>
                    <button
                      type="button"
                      disabled={deleteMutation.isPending}
                      onClick={(e) => {
                        e.stopPropagation();
                        deleteMutation.mutate(r.id);
                      }}
                      className="p-1.5 text-slate-400 hover:text-red-400 disabled:opacity-40 rounded"
                      aria-label="Delete resume"
                    >
                      <Trash2 className="w-4 h-4" />
                    </button>
                  </div>
                ))}
              </div>
            )}
          </div>
        </Card>

        {/* Right: Job Description Input */}
        <Card className="lg:col-span-7 space-y-4">
          <CardHeader>
            <CardTitle className="flex items-center gap-2 text-base">
              <Briefcase className="w-4 h-4 text-brand-secondary" />
              2. Select Job Description
            </CardTitle>
          </CardHeader>

          <div className="flex gap-2">
            <Button
              type="button"
              size="sm"
              variant={jdMode === 'manual' ? 'primary' : 'outline'}
              onClick={() => {
                setJdMode('manual');
                setAnalyzeError(null);
              }}
            >
              Manual Job Description
            </Button>
            <Button
              type="button"
              size="sm"
              variant={jdMode === 'erpnext' ? 'primary' : 'outline'}
              onClick={() => {
                setJdMode('erpnext');
                setAnalyzeError(null);
              }}
            >
              ERPNext Job Opening{' '}
              {erpnextAuthDenied
                ? '(Restricted)'
                : loadingErpnext
                ? '(Loading...)'
                : erpnextIsError
                ? '(Unavailable)'
                : `(${erpOpenings.length})`}
            </Button>
          </div>

          {jdMode === 'erpnext' ? (
            <div className="space-y-3">
              {erpnextAuthDenied ? (
                <div
                  role="alert"
                  className="p-4 rounded-lg bg-amber-500/10 border border-amber-500/30 text-xs text-amber-200"
                >
                  {formatUserFriendlyError(erpnextError, 'openings')}
                </div>
              ) : loadingErpnext ? (
                <div className="p-4 rounded-lg bg-brand-dark/50 border border-brand-border text-xs text-slate-400">
                  Loading approved open ERPNext job openings...
                </div>
              ) : erpnextIsError ? (
                <div className="p-4 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-center justify-between gap-2">
                  <span>{formatUserFriendlyError(erpnextError, 'openings')}</span>
                  <Button type="button" size="sm" variant="ghost" onClick={() => refetchErpnext()}>
                    <RefreshCw className="w-3.5 h-3.5 mr-1" />
                    Retry
                  </Button>
                </div>
              ) : erpOpenings.length === 0 ? (
                <div className="p-4 rounded-lg bg-brand-dark/50 border border-brand-border text-xs text-slate-400">
                  No open ERPNext job openings found.
                </div>
              ) : (
                <>
                  <div className="relative">
                    <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                    <input
                      type="text"
                      data-testid="resume-job-opening-search"
                      placeholder="Search open job openings by title, ID, or skill..."
                      value={openingSearch}
                      onChange={(e) => setOpeningSearch(e.target.value)}
                      className="w-full pl-9 pr-3 py-2 rounded-lg bg-brand-dark border border-brand-border text-sm text-white placeholder-slate-500"
                    />
                  </div>
                  <select
                    data-testid="resume-job-opening-select"
                    value={erpnextOpening}
                    onChange={(e) => {
                      setErpnextOpening(e.target.value);
                      setAnalyzeError(null);
                    }}
                    className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
                  >
                    <option value="">-- Select ERPNext Job Opening --</option>
                    {filteredOpenings.map((o) => (
                      <option key={o.job_opening_id} value={o.job_opening_id}>
                        {o.job_title} ({o.job_opening_id}) — {o.designation} · {o.experience_level}
                      </option>
                    ))}
                  </select>

                  {selectedOpeningProfile && (
                    <div
                      data-testid="resume-opening-profile"
                      className="p-3.5 rounded-lg bg-brand-dark/60 border border-brand-primary/30 space-y-2"
                    >
                      <div className="flex flex-wrap items-center gap-2">
                        <span className="text-sm font-semibold text-white">
                          {selectedOpeningProfile.job_title}
                        </span>
                        <Badge variant="primary">{selectedOpeningProfile.job_opening_id}</Badge>
                        <Badge variant="success">{selectedOpeningProfile.status}</Badge>
                      </div>
                      <p className="text-xs text-slate-400 flex flex-wrap items-center gap-x-3 gap-y-1">
                        <span>Designation: <strong className="text-slate-200">{selectedOpeningProfile.designation}</strong></span>
                        <span>Level: <strong className="text-slate-200 capitalize">{selectedOpeningProfile.experience_level}</strong></span>
                        {selectedOpeningProfile.location && (
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="w-3 h-3 text-brand-primary" />
                            <strong className="text-slate-200">{selectedOpeningProfile.location}</strong>
                          </span>
                        )}
                      </p>
                      {selectedOpeningProfile.role_overview && (
                        <p className="text-xs text-slate-300">{selectedOpeningProfile.role_overview}</p>
                      )}
                      {selectedOpeningProfile.technical_skills.length > 0 && (
                        <div className="flex flex-wrap gap-1 pt-1">
                          {selectedOpeningProfile.technical_skills.slice(0, 12).map((s) => (
                            <span
                              key={s}
                              className="px-2 py-0.5 rounded bg-brand-primary/15 border border-brand-primary/30 text-[11px] text-brand-primary"
                            >
                              {s}
                            </span>
                          ))}
                        </div>
                      )}
                    </div>
                  )}
                </>
              )}
            </div>
          ) : (
            <div className="space-y-3">
              <input
                type="text"
                placeholder="Job Title (e.g., Senior Python Backend Engineer)"
                value={jobTitle}
                onChange={(e) => setJobTitle(e.target.value)}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white placeholder-slate-500"
              />
              <textarea
                rows={6}
                placeholder="Paste the full job description, required skills, experience, and responsibilities..."
                value={jobDescription}
                onChange={(e) => setJobDescription(e.target.value)}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white placeholder-slate-500"
              />
            </div>
          )}

          {analyzeError && (
            <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
              {analyzeError}
            </div>
          )}

          <div className="flex justify-end">
            <Button
              type="button"
              data-testid="analyze-resume-btn"
              disabled={
                !selectedResumeId ||
                uploadMutation.isPending ||
                deleteMutation.isPending ||
                analyzeMutation.isPending ||
                (jdMode === 'manual' ? !jobDescription.trim() : !erpnextOpening)
              }
              onClick={() => analyzeMutation.mutate()}
            >
              <Sparkles className="w-4 h-4 mr-2" />
              {analyzeMutation.isPending ? 'Analyzing Match...' : 'Analyze Resume vs Job Description'}
            </Button>
          </div>
        </Card>
      </div>

      {/* Active Analysis Result */}
      {activeAnalysis && (
        <div className="space-y-6">
          <Card className="space-y-5">
            <div className="flex flex-col md:flex-row md:items-center justify-between gap-4">
              <div>
                <Badge variant="primary" className="mb-2">
                  Advisory Match Report
                </Badge>
                <h2 className="text-xl font-bold text-white">{activeAnalysis.job_title}</h2>
                <p className="text-sm text-slate-300 mt-1">{activeAnalysis.match_summary}</p>
                <p className="text-xs text-slate-500 mt-2">{activeAnalysis.advisory_notice}</p>
              </div>
              <div className="shrink-0 text-center bg-brand-dark/60 border border-brand-border rounded-xl px-6 py-4">
                <p className="text-xs uppercase tracking-wider text-slate-400">Overall Match</p>
                <p className="text-3xl font-extrabold text-brand-primary mt-1">
                  {activeAnalysis.overall_match_score.toFixed(1)}%
                </p>
              </div>
            </div>

            {/* Component Score Bars */}
            <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
              {[
                { label: 'Required Skills', score: activeAnalysis.required_skills_match_score },
                { label: 'Preferred Skills', score: activeAnalysis.preferred_skills_match_score },
                { label: 'Experience Match', score: activeAnalysis.experience_match_score },
              ].map((item) => (
                <div key={item.label} className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                  <div className="flex justify-between text-xs mb-1.5">
                    <span className="text-slate-300">{item.label}</span>
                    <span className="font-semibold text-white">{item.score.toFixed(1)}%</span>
                  </div>
                  <div className="h-2 rounded-full bg-slate-800 overflow-hidden">
                    <div
                      className="h-full bg-brand-primary rounded-full transition-all"
                      style={{ width: `${Math.min(100, Math.max(0, item.score))}%` }}
                    />
                  </div>
                </div>
              ))}
            </div>

            {/* Matching vs Missing Requirements */}
            <div className="grid grid-cols-1 md:grid-cols-2 gap-6">
              <div>
                <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
                  <CheckCircle2 className="w-4 h-4 text-emerald-400" />
                  Skill Qualification Breakdown
                </h3>
                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {activeAnalysis.matching_skills.map((m, idx) => (
                    <div key={idx} className="p-2.5 rounded-lg bg-brand-dark/40 border border-brand-border text-xs">
                      <div className="flex items-center justify-between gap-2">
                        <span className="font-semibold text-white">{m.skill}</span>
                        <Badge
                          variant={
                            m.status === 'explicitly_present'
                              ? 'success'
                              : m.status === 'partially_demonstrated'
                              ? 'warning'
                              : 'danger'
                          }
                        >
                          {m.status.replace('_', ' ')}
                        </Badge>
                      </div>
                      <p className="text-slate-400 mt-1">{m.evidence}</p>
                    </div>
                  ))}
                </div>
              </div>

              <div>
                <h3 className="text-sm font-semibold text-white mb-3 flex items-center gap-2">
                  <Lightbulb className="w-4 h-4 text-amber-400" />
                  Resume Improvement Suggestions (Non-Fabricated)
                </h3>
                <div className="space-y-2 max-h-72 overflow-y-auto pr-1">
                  {activeAnalysis.resume_suggestions.map((s, idx) => (
                    <div key={idx} className="p-2.5 rounded-lg bg-brand-dark/40 border border-brand-border text-xs">
                      <p className="font-semibold text-white">{s.title}</p>
                      <p className="text-slate-300 mt-1">{s.suggestion}</p>
                      {s.evidence_basis && (
                        <p className="text-slate-500 mt-1">Basis: {s.evidence_basis}</p>
                      )}
                    </div>
                  ))}
                </div>
              </div>
            </div>

            <div className="flex flex-wrap gap-3 pt-2 border-t border-brand-border">
              <Button
                variant="outline"
                size="sm"
                onClick={() => navigate(`/roadmap?resume_analysis_id=${activeAnalysis.id}`)}
              >
                Generate Learning Roadmap from Resume Gaps
              </Button>
            </div>
          </Card>
        </div>
      )}

      {/* Analysis History & Multi-JD Comparison */}
      <Card className="space-y-4">
        <CardHeader className="flex flex-row items-center justify-between">
          <CardTitle className="flex items-center gap-2 text-base">
            <BarChart3 className="w-4 h-4 text-brand-primary" />
            Analysis History & Multi-JD Comparison
          </CardTitle>
          {compareIds.length >= 2 && (
            <Button
              size="sm"
              onClick={() => compareMutation.mutate(compareIds)}
              disabled={compareMutation.isPending}
            >
              Compare Selected ({compareIds.length})
            </Button>
          )}
        </CardHeader>

        {analyses.length === 0 ? (
          <p className="text-sm text-slate-400">No resume analyses yet. Upload a resume and run an analysis above.</p>
        ) : (
          <div className="space-y-2">
            {analyses.map((a) => (
              <div
                key={a.id}
                className="p-3 rounded-lg bg-brand-dark/40 border border-brand-border flex flex-col sm:flex-row sm:items-center justify-between gap-3"
              >
                <div className="flex items-center gap-3">
                  <input
                    type="checkbox"
                    checked={compareIds.includes(a.id)}
                    onChange={() => toggleCompare(a.id)}
                    aria-label={`Select ${a.job_title} for comparison`}
                    className="rounded border-slate-600"
                  />
                  <div>
                    <p className="text-sm font-semibold text-white">{a.job_title}</p>
                    <p className="text-xs text-slate-400">
                      Source: {a.job_source} • {formatDate(a.created_at)}
                    </p>
                  </div>
                </div>
                <div className="flex items-center gap-3">
                  <Badge variant={a.overall_match_score >= 70 ? 'success' : 'warning'}>
                    {a.overall_match_score.toFixed(1)}% match
                  </Badge>
                  <Button size="sm" variant="outline" onClick={() => setActiveAnalysis(a)}>
                    View Report
                  </Button>
                </div>
              </div>
            ))}
          </div>
        )}

        {compareMutation.data && (
          <div className="mt-4 p-4 rounded-xl bg-brand-dark/70 border border-brand-primary/30 space-y-3">
            <p className="text-sm font-semibold text-white">{compareMutation.data.summary}</p>
            <div className="overflow-x-auto">
              <table className="w-full text-xs text-left">
                <thead className="text-slate-400 border-b border-brand-border">
                  <tr>
                    <th className="py-2 pr-4">Job Title</th>
                    <th className="py-2 pr-4">Overall</th>
                    <th className="py-2 pr-4">Required Skills</th>
                    <th className="py-2 pr-4">Experience</th>
                    <th className="py-2">Missing Reqs</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-brand-border/50 text-slate-200">
                  {compareMutation.data.comparisons.map((c) => (
                    <tr key={c.analysis_id}>
                      <td className="py-2 pr-4 font-medium">
                        {c.job_title}
                        {c.analysis_id === compareMutation.data?.best_match_analysis_id && (
                          <Badge variant="success" className="ml-2">Best</Badge>
                        )}
                      </td>
                      <td className="py-2 pr-4">{c.overall_match_score.toFixed(1)}%</td>
                      <td className="py-2 pr-4">{c.required_skills_match_score.toFixed(1)}%</td>
                      <td className="py-2 pr-4">{c.experience_match_score.toFixed(1)}%</td>
                      <td className="py-2">{c.missing_count}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </div>
        )}
      </Card>
    </div>
  );
}
