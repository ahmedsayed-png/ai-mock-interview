import React, { useMemo, useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation, useQuery } from '@tanstack/react-query';
import {
  Sparkles,
  ArrowRight,
  Bot,
  Layers,
  Clock,
  Globe,
  Briefcase,
  User,
  CheckCircle2,
  AlertCircle,
  BrainCircuit,
  Search,
  MapPin,
  Wrench,
  RefreshCw,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import {
  ERPNextJobOpeningProfile,
  ExperienceLevel,
  InterviewCreateRequest,
  InterviewSessionItem,
  InterviewType,
} from '../types/interview';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';

const VALID_EXPERIENCE_LEVELS: ExperienceLevel[] = [
  'entry',
  'junior',
  'mid',
  'senior',
  'lead',
  'principal',
];

export function CreateInterviewPage() {
  const navigate = useNavigate();

  const [formData, setFormData] = useState<InterviewCreateRequest>({
    candidate_name: '',
    job_role: '',
    erpnext_job_opening: '',
    experience_level: 'mid',
    interview_type: 'technical',
    language: 'English',
    number_of_questions: 3,
    interview_duration: 20,
  });

  const [openingSearch, setOpeningSearch] = useState('');
  const [categoryFilter, setCategoryFilter] = useState('');
  const [validationError, setValidationError] = useState<string | null>(null);
  const [createdSession, setCreatedSession] = useState<InterviewSessionItem | null>(null);

  const openingsQuery = useQuery({
    queryKey: ['erpnext-job-openings'],
    queryFn: () => interviewApi.getJobOpenings({ limit: 200 }),
    staleTime: 30_000,
  });

  const allOpenings = useMemo(
    () => openingsQuery.data?.items ?? [],
    [openingsQuery.data?.items],
  );

  const categories = useMemo(() => {
    const set = new Set<string>();
    for (const op of allOpenings) {
      if (op.category) set.add(op.category);
    }
    return Array.from(set).sort();
  }, [allOpenings]);

  const filteredOpenings = useMemo(() => {
    const q = openingSearch.trim().toLowerCase();
    return allOpenings.filter((op) => {
      if (categoryFilter && op.category !== categoryFilter) return false;
      if (!q) return true;
      return (
        op.job_title.toLowerCase().includes(q) ||
        op.job_opening_id.toLowerCase().includes(q) ||
        op.designation.toLowerCase().includes(q) ||
        op.category.toLowerCase().includes(q) ||
        op.technical_skills.some((s) => s.toLowerCase().includes(q))
      );
    });
  }, [allOpenings, openingSearch, categoryFilter]);

  const selectedOpening: ERPNextJobOpeningProfile | undefined = useMemo(
    () => allOpenings.find((op) => op.job_opening_id === formData.erpnext_job_opening),
    [allOpenings, formData.erpnext_job_opening],
  );

  const handleSelectOpening = (openingId: string) => {
    const match = allOpenings.find((op) => op.job_opening_id === openingId);
    if (!match) {
      setFormData((prev) => ({
        ...prev,
        erpnext_job_opening: '',
        job_role: '',
      }));
      return;
    }
    const normalizedExp = match.experience_level.toLowerCase() as ExperienceLevel;
    setFormData((prev) => ({
      ...prev,
      erpnext_job_opening: match.job_opening_id,
      job_role: match.job_title,
      experience_level: VALID_EXPERIENCE_LEVELS.includes(normalizedExp)
        ? normalizedExp
        : prev.experience_level,
    }));
  };

  const mutation = useMutation({
    mutationFn: (payload: InterviewCreateRequest) => interviewApi.createInterview(payload),
    onSuccess: (data) => {
      setCreatedSession(data);
    },
  });

  const handleSubmit = (e: React.FormEvent) => {
    e.preventDefault();
    setValidationError(null);

    if (!formData.candidate_name.trim()) {
      setValidationError('Please enter candidate name.');
      return;
    }
    if (!formData.erpnext_job_opening?.trim()) {
      setValidationError('Please select an active ERPNext Job Opening.');
      return;
    }
    if (formData.number_of_questions < 1 || formData.number_of_questions > 20) {
      setValidationError('Number of questions must be between 1 and 20.');
      return;
    }

    mutation.mutate(formData);
  };

  return (
    <div className="max-w-3xl mx-auto py-2 sm:py-6 animate-fade-in">
      <div className="mb-6">
        <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight flex items-center gap-2.5">
          <BrainCircuit className="w-7 h-7 text-brand-primary" />
          <span>Setup New Interview</span>
        </h1>
        <p className="mt-1 text-sm text-slate-400">
          Configure role criteria and let Gemini construct a structured, competency-mapped interview plan.
        </p>
      </div>

      {mutation.isPending ? (
        /* High-tech AI Generation Loading Card */
        <Card className="p-8 text-center border-brand-primary/40 bg-brand-surface/90 shadow-2xl relative overflow-hidden">
          <div className="w-16 h-16 rounded-2xl bg-gradient-to-tr from-brand-primary to-brand-secondary flex items-center justify-center mx-auto mb-6 shadow-lg shadow-brand-primary/30 animate-pulse-subtle">
            <Bot className="w-8 h-8 text-white animate-bounce" />
          </div>

          <h2 className="text-xl font-bold text-white tracking-tight">Designing Tailored Interview Plan</h2>
          <p className="text-sm text-slate-300 mt-2 max-w-md mx-auto">
            Gemini is analyzing the competencies for <span className="text-brand-primary font-semibold">{formData.job_role}</span> ({formData.experience_level}) and synthesizing structured evaluation rubrics...
          </p>

          <div className="mt-8 max-w-sm mx-auto space-y-3 text-left">
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <CheckCircle2 className="w-4 h-4 text-emerald-400 shrink-0" />
              <span>Analyzing job role requirements & difficulty</span>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-300">
              <div className="w-4 h-4 border-2 border-brand-primary border-t-transparent rounded-full animate-spin shrink-0" />
              <span>Synthesizing expected answers & evaluation rubrics</span>
            </div>
            <div className="flex items-center gap-3 text-xs text-slate-500">
              <div className="w-4 h-4 rounded-full border border-slate-700 shrink-0" />
              <span>Persisting interview questions and state graph</span>
            </div>
          </div>
        </Card>
      ) : createdSession ? (
        /* Success Presentation Card */
        <Card className="p-6 sm:p-8 border-emerald-500/30 bg-brand-surface shadow-2xl space-y-6">
          <div className="flex items-start gap-4">
            <div className="w-12 h-12 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-center text-emerald-400 shrink-0">
              <CheckCircle2 className="w-6 h-6" />
            </div>
            <div>
              <Badge variant="success" className="mb-1">
                Plan Generated Successfully
              </Badge>
              <h2 className="text-xl font-bold text-white">
                Interview Ready for {createdSession.candidate_name}
              </h2>
              <p className="text-xs text-slate-400 mt-0.5">
                Role: <span className="text-slate-200 font-medium">{createdSession.job_role}</span> ({createdSession.experience_level})
              </p>
            </div>
          </div>

          {createdSession.plan_summary && (
            <div className="bg-brand-surface-light/60 border border-brand-border rounded-xl p-4 space-y-3">
              <div className="flex items-center justify-between text-xs text-slate-300">
                <span className="font-semibold text-slate-200 uppercase tracking-wider">Plan Summary</span>
                <span>{createdSession.plan_summary.total_questions} Questions • ~{createdSession.plan_summary.estimated_duration_minutes || createdSession.interview_duration || 20} mins</span>
              </div>
              <p className="text-sm text-slate-300 leading-relaxed">
                {createdSession.plan_summary.summary}
              </p>

              {createdSession.plan_summary.target_skills?.length > 0 && (
                <div className="pt-2 border-t border-brand-border/60">
                  <p className="text-xs font-semibold text-slate-400 mb-2 uppercase tracking-wider">Target Competencies & Skills</p>
                  <div className="flex flex-wrap gap-1.5">
                    {createdSession.plan_summary.target_skills.map((skill, idx) => (
                      <span
                        key={idx}
                        className="px-2.5 py-1 rounded-md text-xs font-medium bg-brand-surface border border-brand-border text-slate-200"
                      >
                        {skill}
                      </span>
                    ))}
                  </div>
                </div>
              )}
            </div>
          )}

          <div className="flex justify-end gap-3 pt-2">
            <Button variant="outline" onClick={() => navigate('/')}>
              Back to Dashboard
            </Button>
            <Button
              variant="primary"
              onClick={() => navigate(`/interviews/${createdSession.session_id}/lobby`)}
            >
              <span>Enter Interview Lobby</span>
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </Card>
      ) : (
        /* Form Card */
        <Card className="p-6 sm:p-8">
          <form onSubmit={handleSubmit} className="space-y-6">
            {validationError && (
              <div className="p-3.5 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-400 text-sm flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>{validationError}</span>
              </div>
            )}

            {mutation.isError && (
              <div className="p-3.5 rounded-lg bg-rose-500/10 border border-rose-500/20 text-rose-400 text-sm flex items-center gap-2">
                <AlertCircle className="w-4 h-4 shrink-0" />
                <span>
                  {mutation.error instanceof Error
                    ? mutation.error.message
                    : 'Failed to generate interview plan. Please verify backend status.'}
                </span>
              </div>
            )}

            <div className="grid grid-cols-1 sm:grid-cols-2 gap-5">
              {/* Candidate Name */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <User className="w-3.5 h-3.5 text-brand-primary" />
                  Candidate Name *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Jane Doe"
                  value={formData.candidate_name}
                  onChange={(e) => setFormData({ ...formData, candidate_name: e.target.value })}
                  className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-brand-primary focus:ring-1 focus:ring-brand-primary transition-all"
                />
              </div>

              {/* ERPNext Job Opening Selector */}
              <div className="md:col-span-2 space-y-3">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 flex items-center gap-1.5">
                    <Briefcase className="w-3.5 h-3.5 text-brand-primary" />
                    ERPNext Job Opening *
                  </label>
                  <span className="text-[11px] text-slate-400">
                    {openingsQuery.isLoading
                      ? 'Loading active openings...'
                      : `${filteredOpenings.length} of ${allOpenings.length} active openings`}
                  </span>
                </div>

                {openingsQuery.isError ? (
                  <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-center justify-between gap-2">
                    <span className="flex items-center gap-2">
                      <AlertCircle className="w-4 h-4 shrink-0" />
                      Failed to load active ERPNext Job Openings. Ensure ERPNext is reachable.
                    </span>
                    <Button
                      type="button"
                      variant="ghost"
                      size="sm"
                      onClick={() => openingsQuery.refetch()}
                    >
                      <RefreshCw className="w-3.5 h-3.5 mr-1" />
                      Retry
                    </Button>
                  </div>
                ) : (
                  <>
                    <div className="grid grid-cols-1 sm:grid-cols-3 gap-2.5">
                      <div className="sm:col-span-2 relative">
                        <Search className="w-4 h-4 text-slate-400 absolute left-3 top-1/2 -translate-y-1/2 pointer-events-none" />
                        <input
                          type="text"
                          data-testid="job-opening-search"
                          placeholder="Search by job title, ID, designation, or skill (e.g. Data Engineer, Python)..."
                          value={openingSearch}
                          onChange={(e) => setOpeningSearch(e.target.value)}
                          className="w-full pl-9 pr-3.5 py-2 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-brand-primary focus:ring-1 focus:ring-brand-primary transition-all"
                        />
                      </div>
                      <select
                        aria-label="Filter by category"
                        value={categoryFilter}
                        onChange={(e) => setCategoryFilter(e.target.value)}
                        className="w-full px-3 py-2 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 focus:outline-none focus:border-brand-primary"
                      >
                        <option value="">All Categories</option>
                        {categories.map((cat) => (
                          <option key={cat} value={cat}>
                            {cat}
                          </option>
                        ))}
                      </select>
                    </div>

                    <select
                      required
                      data-testid="job-opening-select"
                      aria-label="Select ERPNext Job Opening"
                      value={formData.erpnext_job_opening || ''}
                      onChange={(e) => handleSelectOpening(e.target.value)}
                      disabled={openingsQuery.isLoading}
                      className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 focus:outline-none focus:border-brand-primary focus:ring-1 focus:ring-brand-primary"
                    >
                      <option value="">
                        {openingsQuery.isLoading
                          ? 'Loading ERPNext Job Openings...'
                          : filteredOpenings.length === 0
                            ? 'No matching active Job Openings found'
                            : 'Select an active ERPNext Job Opening...'}
                      </option>
                      {filteredOpenings.map((op) => (
                        <option key={op.job_opening_id} value={op.job_opening_id}>
                          {op.job_title} ({op.job_opening_id}) — {op.designation} · {op.experience_level} · {op.location}
                        </option>
                      ))}
                    </select>
                  </>
                )}

                {selectedOpening && (
                  <div
                    data-testid="selected-opening-profile"
                    className="p-4 rounded-xl bg-brand-surface-light/60 border border-brand-primary/30 space-y-3"
                  >
                    <div className="flex flex-wrap items-start justify-between gap-2">
                      <div>
                        <div className="flex items-center gap-2 flex-wrap">
                          <h3 className="text-sm font-bold text-white">{selectedOpening.job_title}</h3>
                          <Badge variant="primary">{selectedOpening.job_opening_id}</Badge>
                          <Badge variant="success">{selectedOpening.status}</Badge>
                        </div>
                        <p className="text-xs text-slate-400 mt-1 flex flex-wrap items-center gap-x-3 gap-y-1">
                          <span>Designation: <strong className="text-slate-200">{selectedOpening.designation}</strong></span>
                          <span>Category: <strong className="text-slate-200">{selectedOpening.category}</strong></span>
                          <span>Level: <strong className="text-slate-200 capitalize">{selectedOpening.experience_level}</strong></span>
                          <span className="inline-flex items-center gap-1">
                            <MapPin className="w-3 h-3 text-brand-primary" />
                            <strong className="text-slate-200">{selectedOpening.location}</strong>
                          </span>
                        </p>
                      </div>
                    </div>

                    {selectedOpening.role_overview && (
                      <p className="text-xs text-slate-300 leading-relaxed">
                        {selectedOpening.role_overview}
                      </p>
                    )}

                    {selectedOpening.technical_skills.length > 0 && (
                      <div>
                        <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1.5">
                          Required Technical Skills (Read-only)
                        </p>
                        <div className="flex flex-wrap gap-1.5">
                          {selectedOpening.technical_skills.map((skill) => (
                            <span
                              key={skill}
                              className="px-2 py-0.5 rounded-md bg-brand-primary/15 border border-brand-primary/30 text-[11px] text-brand-primary font-medium"
                            >
                              {skill}
                            </span>
                          ))}
                        </div>
                      </div>
                    )}

                    {(selectedOpening.soft_skills.length > 0 || selectedOpening.tools.length > 0) && (
                      <div className="grid grid-cols-1 sm:grid-cols-2 gap-2.5 pt-1">
                        {selectedOpening.soft_skills.length > 0 && (
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1">
                              Soft Skills
                            </p>
                            <div className="flex flex-wrap gap-1">
                              {selectedOpening.soft_skills.map((s) => (
                                <span
                                  key={s}
                                  className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] text-slate-300"
                                >
                                  {s}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                        {selectedOpening.tools.length > 0 && (
                          <div>
                            <p className="text-[11px] font-semibold uppercase tracking-wider text-slate-400 mb-1 flex items-center gap-1">
                              <Wrench className="w-3 h-3 text-slate-400" />
                              Tools
                            </p>
                            <div className="flex flex-wrap gap-1">
                              {selectedOpening.tools.map((t) => (
                                <span
                                  key={t}
                                  className="px-2 py-0.5 rounded bg-slate-800 border border-slate-700 text-[11px] text-slate-300"
                                >
                                  {t}
                                </span>
                              ))}
                            </div>
                          </div>
                        )}
                      </div>
                    )}
                  </div>
                )}
              </div>

              {/* Experience Level */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Layers className="w-3.5 h-3.5 text-brand-primary" />
                  Experience Level
                </label>
                <select
                  value={formData.experience_level}
                  onChange={(e) =>
                    setFormData({ ...formData, experience_level: e.target.value as ExperienceLevel })
                  }
                  className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 focus:outline-none focus:border-brand-primary"
                >
                  <option value="entry">Entry Level</option>
                  <option value="junior">Junior (1-2 years)</option>
                  <option value="mid">Mid-Level (3-5 years)</option>
                  <option value="senior">Senior (5-8 years)</option>
                  <option value="lead">Lead Engineer (8+ years)</option>
                  <option value="principal">Principal / Staff</option>
                </select>
              </div>

              {/* Interview Type */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Bot className="w-3.5 h-3.5 text-brand-primary" />
                  Interview Type
                </label>
                <select
                  value={formData.interview_type}
                  onChange={(e) =>
                    setFormData({ ...formData, interview_type: e.target.value as InterviewType })
                  }
                  className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 focus:outline-none focus:border-brand-primary"
                >
                  <option value="technical">Technical (Coding & System Architecture)</option>
                  <option value="behavioral">Behavioral (STAR Method & Culture)</option>
                  <option value="mixed">Mixed (Technical + Behavioral)</option>
                </select>
              </div>

              {/* Language */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Globe className="w-3.5 h-3.5 text-brand-primary" />
                  Language
                </label>
                <select
                  value={formData.language}
                  onChange={(e) => setFormData({ ...formData, language: e.target.value })}
                  className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 focus:outline-none focus:border-brand-primary"
                >
                  <option value="English">English</option>
                  <option value="Arabic">Arabic (العربية)</option>
                  <option value="Spanish">Spanish (Español)</option>
                  <option value="French">French (Français)</option>
                  <option value="German">German (Deutsch)</option>
                </select>
              </div>

              {/* Number of Questions */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Clock className="w-3.5 h-3.5 text-brand-primary" />
                  Number of Questions ({formData.number_of_questions})
                </label>
                <input
                  type="range"
                  min="1"
                  max="10"
                  step="1"
                  value={formData.number_of_questions}
                  onChange={(e) =>
                    setFormData({
                      ...formData,
                      number_of_questions: parseInt(e.target.value, 10),
                      interview_duration: parseInt(e.target.value, 10) * 6,
                    })
                  }
                  className="w-full accent-brand-primary cursor-pointer mt-2"
                />
                <div className="flex justify-between text-[11px] text-slate-400 mt-1">
                  <span>1 question (Quick test)</span>
                  <span>5 questions</span>
                  <span>10 questions (Full)</span>
                </div>
              </div>
            </div>

            <div className="pt-4 border-t border-brand-border flex items-center justify-between">
              <Button type="button" variant="ghost" onClick={() => navigate('/')}>
                Cancel
              </Button>

              <Button
                type="submit"
                size="lg"
                isLoading={mutation.isPending}
                disabled={openingsQuery.isLoading || !formData.erpnext_job_opening}
              >
                <Sparkles className="w-4 h-4 mr-2" />
                Generate Interview Plan
              </Button>
            </div>
          </form>
        </Card>
      )}
    </div>
  );
}
