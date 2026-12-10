export interface ResumeProfileExtracted {
  candidate_summary: string;
  years_of_experience_estimate?: number;
  technical_skills: string[];
  soft_skills: string[];
  tools_and_technologies: string[];
  work_experience: Array<Record<string, unknown>>;
  projects: Array<Record<string, unknown>>;
  education: Array<Record<string, unknown>>;
  certifications: string[];
  achievements: string[];
}

export interface ResumeItem {
  id: string;
  candidate_id: string;
  candidate_name?: string;
  original_filename: string;
  content_type: string;
  file_size_bytes: number;
  extraction_status: string;
  parsed_profile?: ResumeProfileExtracted;
  created_at: string;
}

export interface SkillMatchItem {
  skill: string;
  requirement_type: 'required' | 'preferred' | 'general';
  status: 'explicitly_present' | 'partially_demonstrated' | 'missing' | 'undetermined';
  evidence: string;
}

export interface MissingRequirementItem {
  requirement: string;
  category: string;
  status: string;
  note: string;
}

export interface ResumeSuggestionItem {
  category: string;
  title: string;
  suggestion: string;
  evidence_basis: string;
}

export interface ResumeJobAnalysis {
  id: string;
  resume_id: string;
  candidate_id: string;
  job_source: string;
  erpnext_job_opening?: string;
  job_title: string;
  overall_match_score: number;
  required_skills_match_score: number;
  preferred_skills_match_score: number;
  experience_match_score: number;
  education_match_score?: number;
  project_match_score?: number;
  matching_skills: SkillMatchItem[];
  missing_requirements: MissingRequirementItem[];
  weakly_evidenced_skills: SkillMatchItem[];
  experience_comparison: Record<string, unknown>;
  education_comparison: Record<string, unknown>;
  relevant_projects: Array<Record<string, unknown>>;
  keywords_found: string[];
  strengths: string[];
  weaknesses: string[];
  resume_suggestions: ResumeSuggestionItem[];
  role_prep_recommendations: string[];
  match_summary: string;
  scoring_rubric: Record<string, unknown>;
  advisory_notice: string;
  created_at: string;
}

export interface ResumeCompareResponse {
  resume_id?: string;
  comparisons: Array<{
    analysis_id: string;
    resume_id: string;
    job_title: string;
    job_source: string;
    overall_match_score: number;
    required_skills_match_score: number;
    preferred_skills_match_score: number;
    experience_match_score: number;
    missing_count: number;
    matched_count: number;
    created_at: string;
  }>;
  best_match_analysis_id?: string;
  summary: string;
}

export interface SkillGapItem {
  skill_name: string;
  category: 'Technical Skills' | 'Problem-Solving Skills' | 'Communication Skills' | 'Role-Specific Skills';
  current_proficiency?: number | null;
  expected_proficiency?: number | null;
  gap_score?: number | null;
  evaluation_basis: 'directly_evaluated' | 'inferred' | 'unevaluated';
  evidence_source: 'interview' | 'resume' | 'both' | 'none';
  supporting_evidence: string[];
  strengths: string[];
  weaknesses: string[];
  recommendations: string[];
}

export interface SkillGapAnalysis {
  id: string;
  session_id: string;
  candidate_id: string;
  job_role: string;
  erpnext_job_opening?: string;
  resume_analysis_id?: string;
  overall_readiness_score: number;
  skill_breakdown: SkillGapItem[];
  strongest_skills: Array<Record<string, unknown>>;
  weakest_skills: Array<Record<string, unknown>>;
  critical_skill_gaps: Array<Record<string, unknown>>;
  skills_meeting_expectations: string[];
  skills_requiring_improvement: string[];
  summary: string;
  created_at: string;
  updated_at: string;
}

export interface RoadmapResource {
  title: string;
  resource_type: string;
  source: string;
  url?: string | null;
}

export interface RoadmapTask {
  id: string;
  roadmap_id: string;
  task_key: string;
  phase_number: number;
  week_number: number;
  title: string;
  description: string;
  skill_name: string;
  skill_category: string;
  priority: string;
  difficulty: string;
  estimated_minutes: number;
  learning_objectives: string[];
  instructions: string;
  practical_exercise?: string;
  completion_criteria: string;
  resources: RoadmapResource[];
  status: 'not_started' | 'in_progress' | 'completed';
  progress_notes?: string;
  started_at?: string;
  completed_at?: string;
}

export interface CareerTrackSuggestion {
  track_name: string;
  short_description: string;
  required_skills: string[];
  user_has_skills: string[];
  missing_skills: string[];
  estimated_difficulty: 'beginner' | 'intermediate' | 'advanced';
  estimated_duration: string;
  recommendation_reason: string;
  is_top_recommended: boolean;
}

export interface RoadmapConfiguration {
  skill_level: 'beginner' | 'intermediate' | 'advanced';
  learning_goal: string;
  hours_per_week: number;
  preferred_duration_weeks: number;
  learning_preference: 'theory' | 'practical' | 'balanced';
}

export interface RoadmapWorkflowSession {
  id: string;
  candidate_id: string;
  input_source: string;
  original_job_title?: string | null;
  resume_id?: string | null;
  resume_analysis_id?: string | null;
  skill_gap_analysis_id?: string | null;
  extracted_skills: string[];
  missing_skills: string[];
  experience_level: string;
  suggested_tracks: CareerTrackSuggestion[];
  selected_track?: CareerTrackSuggestion | null;
  selection_confirmed_at?: string | null;
  roadmap_config?: RoadmapConfiguration | null;
  workflow_status: 'awaiting_track_selection' | 'track_selected' | 'configured' | 'completed' | string;
  roadmap_id?: string | null;
  created_at: string;
  updated_at: string;
}

export interface LearningRoadmap {
  id: string;
  candidate_id: string;
  skill_gap_analysis_id?: string;
  resume_analysis_id?: string;
  session_id?: string;
  job_role: string;
  version: number;
  title: string;
  overview: string;
  target_skills: Array<Record<string, unknown>>;
  phases: Array<{
    phase_number: number;
    title: string;
    goal: string;
    weeks: Array<{ week_number: number; goal: string; skills: string[] }>;
  }>;
  estimated_total_hours: number;
  overall_progress_pct: number;
  is_active: boolean;
  workflow_session_id?: string | null;
  selected_track_name?: string | null;
  selected_track_description?: string | null;
  roadmap_config?: RoadmapConfiguration | null;
  selection_confirmed_at?: string | null;
  irrelevant_completed_tasks?: Array<{ task_key: string; title: string; skill_name: string }>;
  tasks: RoadmapTask[];
  created_at: string;
  updated_at: string;
}

export interface RoadmapProgress {
  roadmap_id: string;
  version: number;
  job_role: string;
  total_tasks: number;
  completed_tasks: number;
  in_progress_tasks: number;
  not_started_tasks: number;
  overall_progress_pct: number;
  estimated_remaining_hours: number;
  skill_progress: Array<{
    skill_name: string;
    total_tasks: number;
    completed_tasks: number;
    in_progress_tasks: number;
    progress_pct: number;
  }>;
}

export interface CompletedInterviewSummary {
  session_id: string;
  candidate_name: string;
  candidate_email?: string;
  job_role: string;
  experience_level: string;
  interview_type: string;
  completed_at?: string;
  created_at: string;
  overall_score?: number;
  technical_score?: number;
  communication_score?: number;
  evaluated_skills: Record<string, number>;
  strengths: string[];
  weaknesses: string[];
}

export interface PerformanceTrends {
  total_completed_interviews: number;
  has_sufficient_data: boolean;
  trend_points: Array<{
    session_id: string;
    date: string;
    job_role: string;
    interview_type: string;
    overall_score?: number;
    technical_score?: number;
    communication_score?: number;
  }>;
  skill_trends: Array<{
    skill: string;
    first_score: number;
    latest_score: number;
    delta: number;
    appearances: number;
  }>;
  improved_skills: Array<{ skill: string; first_score: number; latest_score: number; delta: number }>;
  declined_skills: Array<{ skill: string; first_score: number; latest_score: number; delta: number }>;
  repeated_weaknesses: Array<{ weakness: string; count: number }>;
  summary: string;
}

export interface PerformanceCompareResponse {
  sessions: CompletedInterviewSummary[];
  is_directly_comparable: boolean;
  comparability_warnings: string[];
  score_deltas: {
    overall_delta?: number | null;
    technical_delta?: number | null;
    communication_delta?: number | null;
  };
  skill_comparison: Array<{
    skill: string;
    scores_by_session: Record<string, number | undefined>;
    delta?: number | null;
    comparable: boolean;
  }>;
  question_level_comparison: Array<{
    skill: string;
    questions: Array<{
      session_id: string;
      question_index: number;
      question_text: string;
      average_score?: number | null;
      status: string;
    }>;
  }>;
  summary: string;
}
