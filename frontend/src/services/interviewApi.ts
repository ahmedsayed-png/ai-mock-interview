import { apiRequest } from './api';
import {
  CandidateMessageResponse,
  EvaluationReport,
  InterviewCreateRequest,
  InterviewDetail,
  InterviewHistoryResponse,
  InterviewListResponse,
  InterviewSessionItem,
  JobOpeningsListResponse,
  StartInterviewResponse,
} from '../types/interview';

export const interviewApi = {
  /**
   * List interviews with optional pagination and filtering
   */
  async listInterviews(params?: {
    limit?: number;
    offset?: number;
    status?: string;
    candidate_name?: string;
  }): Promise<InterviewListResponse> {
    const query = new URLSearchParams();
    if (params?.limit !== undefined) query.set('limit', params.limit.toString());
    if (params?.offset !== undefined) query.set('offset', params.offset.toString());
    if (params?.status) query.set('status', params.status);
    if (params?.candidate_name) query.set('candidate_name', params.candidate_name);

    const queryString = query.toString() ? `?${query.toString()}` : '';
    return apiRequest<InterviewListResponse>(`/api/v1/interviews${queryString}`, {
      method: 'GET',
    });
  },

  /**
   * Create and plan a new mock interview
   */
  async createInterview(payload: InterviewCreateRequest): Promise<InterviewSessionItem> {
    return apiRequest<InterviewSessionItem>('/api/v1/interviews', {
      method: 'POST',
      body: JSON.stringify(payload),
    });
  },

  /**
   * Retrieve session details including the plan and questions
   */
  async getInterview(sessionId: string): Promise<InterviewDetail> {
    return apiRequest<InterviewDetail>(`/api/v1/interviews/${sessionId}`, {
      method: 'GET',
    });
  },

  /**
   * Start or resume an interview
   */
  async startInterview(sessionId: string): Promise<StartInterviewResponse> {
    return apiRequest<StartInterviewResponse>(`/api/v1/interviews/${sessionId}/start`, {
      method: 'POST',
    });
  },

  /**
   * Send candidate utterance (answer, hint request, skip request, etc.)
   */
  async sendMessage(sessionId: string, message: string): Promise<CandidateMessageResponse> {
    return apiRequest<CandidateMessageResponse>(`/api/v1/interviews/${sessionId}/messages`, {
      method: 'POST',
      body: JSON.stringify({ message }),
    });
  },

  /**
   * Terminate interview early and generate final report
   */
  async endInterview(sessionId: string): Promise<EvaluationReport> {
    return apiRequest<EvaluationReport>(`/api/v1/interviews/${sessionId}/end`, {
      method: 'POST',
    });
  },

  /**
   * Retrieve final evaluation report
   */
  async getReport(sessionId: string): Promise<EvaluationReport> {
    return apiRequest<EvaluationReport>(`/api/v1/interviews/${sessionId}/report`, {
      method: 'GET',
    });
  },

  /**
   * Retrieve complete transcript history
   */
  async getHistory(sessionId: string): Promise<InterviewHistoryResponse> {
    return apiRequest<InterviewHistoryResponse>(`/api/v1/interviews/${sessionId}/history`, {
      method: 'GET',
    });
  },

  /**
   * List active ERPNext Job Openings with rich skill profiles
   */
  async getJobOpenings(params?: {
    q?: string;
    category?: string;
    designation?: string;
    limit?: number;
    offset?: number;
  }): Promise<JobOpeningsListResponse> {
    const query = new URLSearchParams();
    if (params?.q) query.set('q', params.q);
    if (params?.category) query.set('category', params.category);
    if (params?.designation) query.set('designation', params.designation);
    if (params?.limit !== undefined) query.set('limit', params.limit.toString());
    if (params?.offset !== undefined) query.set('offset', params.offset.toString());
    const queryString = query.toString() ? `?${query.toString()}` : '';
    return apiRequest<JobOpeningsListResponse>(`/api/v1/job-openings${queryString}`, {
      method: 'GET',
    });
  },
};
