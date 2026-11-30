import React, { useState } from 'react';
import { useNavigate } from 'react-router-dom';
import { useMutation } from '@tanstack/react-query';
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
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import {
  ExperienceLevel,
  InterviewCreateRequest,
  InterviewSessionItem,
  InterviewType,
} from '../types/interview';
import { Button } from '../components/ui/Button';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';

export function CreateInterviewPage() {
  const navigate = useNavigate();

  const [formData, setFormData] = useState<InterviewCreateRequest>({
    candidate_name: '',
    job_role: '',
    experience_level: 'mid',
    interview_type: 'technical',
    language: 'English',
    number_of_questions: 3,
    interview_duration: 20,
  });

  const [validationError, setValidationError] = useState<string | null>(null);
  const [createdSession, setCreatedSession] = useState<InterviewSessionItem | null>(null);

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
    if (!formData.job_role.trim()) {
      setValidationError('Please enter target job role.');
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

              {/* Job Role */}
              <div>
                <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300 mb-1.5 flex items-center gap-1.5">
                  <Briefcase className="w-3.5 h-3.5 text-brand-primary" />
                  Job Role / Title *
                </label>
                <input
                  type="text"
                  required
                  placeholder="e.g. Senior Python Backend Engineer"
                  value={formData.job_role}
                  onChange={(e) => setFormData({ ...formData, job_role: e.target.value })}
                  className="w-full px-3.5 py-2.5 bg-brand-surface-light border border-brand-border rounded-lg text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-brand-primary focus:ring-1 focus:ring-brand-primary transition-all"
                />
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

              <Button type="submit" size="lg" isLoading={mutation.isPending}>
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
