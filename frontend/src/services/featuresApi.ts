import { apiRequest } from './api';
import { JobOpeningsListResponse } from '../types/interview';
import {
  CompletedInterviewSummary,
  LearningRoadmap,
  PerformanceCompareResponse,
  PerformanceTrends,
  ResumeCompareResponse,
  ResumeItem,
  ResumeJobAnalysis,
  RoadmapConfiguration,
  RoadmapProgress,
  RoadmapTask,
  RoadmapWorkflowSession,
  SkillGapAnalysis,
} from '../types/features';

export const featuresApi = {
  // --- ERPNext Job Openings ---
  async listErpnextJobOpenings(): Promise<{ configured: boolean; items: Array<Record<string, string>> }> {
    return apiRequest('/api/v1/erpnext/job-openings', { method: 'GET' });
  },

  async listJobOpeningsCatalog(params?: {
    q?: string;
    category?: string;
    limit?: number;
    offset?: number;
  }): Promise<JobOpeningsListResponse & { erpnext_available?: boolean }> {
    const query = new URLSearchParams();
    if (params?.q) query.set('q', params.q);
    if (params?.category) query.set('category', params.category);
    if (params?.limit !== undefined) query.set('limit', params.limit.toString());
    if (params?.offset !== undefined) query.set('offset', params.offset.toString());
    const qs = query.toString() ? `?${query.toString()}` : '';
    return apiRequest(`/api/v1/job-openings${qs}`, { method: 'GET' });
  },

  // --- Resume Analysis ---
  async uploadResume(file: File, candidateId?: string, candidateName?: string): Promise<ResumeItem> {
    const form = new FormData();
    form.append('file', file);
    if (candidateId) form.append('candidate_id', candidateId);
    if (candidateName) form.append('candidate_name', candidateName);
    return apiRequest<ResumeItem>('/api/v1/resumes/upload', {
      method: 'POST',
      body: form,
    });
  },

  async listResumes(): Promise<{ items: ResumeItem[]; total: number }> {
    return apiRequest('/api/v1/resumes', { method: 'GET' });
  },

  async deleteResume(resumeId: string): Promise<void> {
    await apiRequest(`/api/v1/resumes/${resumeId}`, { method: 'DELETE' });
  },

  async analyzeResume(
    resumeId: string,
    payload: {
      erpnext_job_opening?: string;
      job_title?: string;
      job_description?: string;
      force_reanalyze?: boolean;
    }
  ): Promise<ResumeJobAnalysis> {
    return apiRequest<ResumeJobAnalysis>(`/api/v1/resumes/${resumeId}/analyze`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async listResumeAnalyses(resumeId?: string): Promise<{ items: ResumeJobAnalysis[]; total: number }> {
    const q = resumeId ? `?resume_id=${encodeURIComponent(resumeId)}` : '';
    return apiRequest(`/api/v1/resumes/analyses/history${q}`, { method: 'GET' });
  },

  async compareResumeAnalyses(analysisIds: string[]): Promise<ResumeCompareResponse> {
    return apiRequest<ResumeCompareResponse>('/api/v1/resumes/analyses/compare', {
      method: 'POST',
      body: JSON.stringify({ analysis_ids: analysisIds }),
    });
  },

  // --- Skill Gap Analysis ---
  async generateSkillGap(payload: {
    session_id: string;
    resume_analysis_id?: string;
    force_regenerate?: boolean;
  }): Promise<SkillGapAnalysis> {
    return apiRequest<SkillGapAnalysis>('/api/v1/skill-gaps/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async getSkillGapBySession(sessionId: string): Promise<SkillGapAnalysis> {
    return apiRequest<SkillGapAnalysis>(`/api/v1/skill-gaps/session/${sessionId}`, { method: 'GET' });
  },

  // --- Learning Roadmap (User-Controlled Track Selection) ---
  async analyzeRoadmapTracks(payload: {
    job_title?: string;
    resume_id?: string;
    resume_analysis_id?: string;
    skill_gap_analysis_id?: string;
  }): Promise<RoadmapWorkflowSession> {
    return apiRequest<RoadmapWorkflowSession>('/api/v1/roadmap/analyze', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async getActiveRoadmapWorkflow(): Promise<RoadmapWorkflowSession> {
    return apiRequest<RoadmapWorkflowSession>('/api/v1/roadmap/workflow/active', {
      method: 'GET',
    });
  },

  async selectRoadmapTrack(
    workflowId: string,
    payload: { track_name: string; custom_track_description?: string }
  ): Promise<RoadmapWorkflowSession> {
    return apiRequest<RoadmapWorkflowSession>(`/api/v1/roadmap/workflow/${workflowId}/select-track`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async configureRoadmapWorkflow(
    workflowId: string,
    payload: RoadmapConfiguration
  ): Promise<RoadmapWorkflowSession> {
    return apiRequest<RoadmapWorkflowSession>(`/api/v1/roadmap/workflow/${workflowId}/configure`, {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async generateConfirmedRoadmap(
    workflowId: string,
    regenerate = true
  ): Promise<LearningRoadmap> {
    return apiRequest<LearningRoadmap>(`/api/v1/roadmap/workflow/${workflowId}/generate`, {
      method: 'POST',
      body: JSON.stringify({ regenerate }),
    });
  },

  async generateRoadmap(payload: {
    skill_gap_analysis_id?: string;
    resume_analysis_id?: string;
    session_id?: string;
    job_role?: string;
    workflow_session_id?: string;
    confirmed_track_selection?: boolean;
    regenerate?: boolean;
  }): Promise<LearningRoadmap> {
    return apiRequest<LearningRoadmap>('/api/v1/roadmap/generate', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  async getActiveRoadmap(): Promise<LearningRoadmap> {
    return apiRequest<LearningRoadmap>('/api/v1/roadmap', { method: 'GET' });
  },

  async getRoadmapProgress(): Promise<RoadmapProgress> {
    return apiRequest<RoadmapProgress>('/api/v1/roadmap/progress', { method: 'GET' });
  },

  async updateRoadmapTask(
    taskId: string,
    payload: { status: 'not_started' | 'in_progress' | 'completed'; progress_notes?: string }
  ): Promise<RoadmapTask> {
    return apiRequest<RoadmapTask>(`/api/v1/roadmap/tasks/${taskId}`, {
      method: 'PATCH',
      body: JSON.stringify(payload),
    });
  },

  // --- Interview Performance Comparison ---
  async getPerformanceHistory(params?: {
    job_role?: string;
    interview_type?: string;
  }): Promise<{ items: CompletedInterviewSummary[]; total: number }> {
    const q = new URLSearchParams();
    if (params?.job_role) q.set('job_role', params.job_role);
    if (params?.interview_type) q.set('interview_type', params.interview_type);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiRequest(`/api/v1/performance/history${qs}`, { method: 'GET' });
  },

  async getPerformanceTrends(params?: {
    job_role?: string;
    interview_type?: string;
  }): Promise<PerformanceTrends> {
    const q = new URLSearchParams();
    if (params?.job_role) q.set('job_role', params.job_role);
    if (params?.interview_type) q.set('interview_type', params.interview_type);
    const qs = q.toString() ? `?${q.toString()}` : '';
    return apiRequest(`/api/v1/performance/trends${qs}`, { method: 'GET' });
  },

  async compareInterviews(sessionIds: string[]): Promise<PerformanceCompareResponse> {
    return apiRequest<PerformanceCompareResponse>('/api/v1/performance/compare', {
      method: 'POST',
      body: JSON.stringify({ session_ids: sessionIds }),
    });
  },
};
