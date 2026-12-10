export type ExperienceLevel = 'entry' | 'junior' | 'mid' | 'senior' | 'lead' | 'principal';
export type InterviewType = 'technical' | 'behavioral' | 'mixed';
export type InterviewStatus = 'planned' | 'ready' | 'in_progress' | 'completed' | 'failed' | 'cancelled';
export type QuestionStatus = 'pending' | 'in_progress' | 'answered' | 'skipped';
export type CandidateIntent = 'ANSWER' | 'UNCLEAR' | 'HINT' | 'REPEAT' | 'SKIP' | 'END';

export interface InterviewCreateRequest {
  candidate_name: string;
  job_role: string;
  experience_level: ExperienceLevel;
  interview_type: InterviewType;
  language?: string;
  number_of_questions: number;
  interview_duration?: number;
  candidate_email?: string;
  chat_session_id?: string;
  erpnext_job_opening?: string;
}

export interface InterviewPlanSummary {
  total_questions: number;
  target_skills: string[];
  summary: string;
  estimated_duration_minutes?: number;
}

export interface InterviewSessionItem {
  session_id: string;
  candidate_name: string;
  job_role: string;
  experience_level: string;
  interview_type: string;
  language: string;
  number_of_questions: number;
  interview_duration?: number;
  interview_status: InterviewStatus;
  plan_summary?: InterviewPlanSummary;
  candidate_email?: string;
  erpnext_job_opening?: string;
  erpnext_job_applicant?: string;
  erpnext_assessment_id?: string;
  erpnext_interview_id?: string;
  erpnext_sync_status?: string;
  created_at: string;
}

export interface InterviewListResponse {
  items: InterviewSessionItem[];
  total: number;
  limit: number;
  offset: number;
}

export interface PlannedQuestion {
  question_id: string;
  question_index: number;
  question_text: string;
  skill: string;
  difficulty: string;
  question_type: string;
  expected_answer_elements: string[];
  evaluation_criteria: string[];
}

export interface InterviewPlan {
  competencies: Array<{
    name: string;
    description: string;
    target_skills: string[];
  }>;
  target_skills: string[];
  questions: PlannedQuestion[];
  estimated_duration_minutes?: number;
  summary: string;
}

export interface InterviewQuestion {
  id: string;
  session_id: string;
  question_index: number;
  question_text: string;
  skill: string;
  difficulty: string;
  question_type: string;
  expected_answer_elements?: string[];
  evaluation_criteria?: string[];
  question_status: QuestionStatus;
}

export interface InterviewDetail {
  session_id: string;
  candidate_name: string;
  job_role: string;
  experience_level: string;
  interview_type: string;
  language: string;
  number_of_questions: number;
  interview_duration?: number;
  current_question_index: number;
  interview_status: InterviewStatus;
  interview_plan?: InterviewPlan;
  questions: InterviewQuestion[];
  candidate_email?: string;
  erpnext_job_opening?: string;
  erpnext_job_applicant?: string;
  erpnext_assessment_id?: string;
  erpnext_interview_id?: string;
  erpnext_interview_round?: string;
  erpnext_sync_status?: string;
  created_at: string;
  updated_at: string;
  completed_at?: string;
}

export interface StartInterviewResponse {
  session_id: string;
  interview_status: string;
  current_question_index: number;
  current_question?: PlannedQuestion | InterviewQuestion;
  opening_message?: string;
}

export interface CandidateMessageRequest {
  message: string;
}

export interface EvaluationSummary {
  technical_score?: number;
  communication_score?: number;
  average_score?: number;
  decision?: string;
  feedback?: string;
}

export interface CandidateMessageResponse {
  response_message: string;
  current_question?: InterviewQuestion | null;
  current_question_index: number;
  intent?: CandidateIntent | null;
  interview_status: InterviewStatus;
  is_completed: boolean;
  evaluation_summary?: EvaluationSummary | null;
}

export interface LearningPlanItem {
  module?: string;
  topic?: string;
  duration?: string;
  description?: string;
  focus?: string;
  [key: string]: unknown;
}

export interface EvaluationReport {
  id: string;
  session_id: string;
  overall_score?: number | null;
  technical_score?: number | null;
  communication_score?: number | null;
  strengths: string[];
  weaknesses: string[];
  recommendations: string[];
  learning_plan?: LearningPlanItem[] | Record<string, unknown> | string | null;
  full_report?: string | null;
  created_at: string;
}

export interface ConversationTurn {
  role: 'candidate' | 'interviewer' | 'system';
  content: string;
  question_index?: number;
  type?: 'main_question' | 'follow_up' | 'hint' | 'clarification' | 'answer' | 'system';
  timestamp?: string;
  score?: number;
  technical_score?: number;
  communication_score?: number;
}

export interface InterviewHistoryResponse {
  session_id: string;
  candidate_name: string;
  job_role: string;
  interview_status: string;
  conversation_history: ConversationTurn[];
  completed_questions_count: number;
  skipped_questions_count: number;
}

export interface ERPNextJobOpeningProfile {
  job_opening_id: string;
  job_title: string;
  designation: string;
  category: string;
  company?: string;
  department?: string;
  employment_type?: string;
  experience_level: string;
  location: string;
  status: string;
  role_overview: string;
  technical_skills: string[];
  soft_skills: string[];
  tools: string[];
  responsibilities: string[];
  competencies: string[];
  preferred_skills: string[];
  qualifications: string[];
  experience_requirements: string;
  description?: string;
}

export interface JobOpeningsListResponse {
  items: ERPNextJobOpeningProfile[];
  total: number;
  limit: number;
  offset: number;
}
