import React, { useEffect, useState } from 'react';
import { useMutation, useQuery, useQueryClient } from '@tanstack/react-query';
import { useSearchParams } from 'react-router-dom';
import {
  Map,
  CheckCircle2,
  Clock,
  RefreshCw,
  BookOpen,
  ExternalLink,
  PlayCircle,
  RotateCcw,
  FileUp,
  Briefcase,
  Sparkles,
  SlidersHorizontal,
  ArrowRight,
  GitCompare,
  AlertTriangle,
} from 'lucide-react';
import { featuresApi } from '../services/featuresApi';
import {
  CareerTrackSuggestion,
  RoadmapConfiguration,
  RoadmapTask,
  RoadmapWorkflowSession,
} from '../types/features';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';
import { Modal } from '../components/ui/Modal';

type WizardStep = 'input' | 'select_track' | 'configure' | 'roadmap';

export function LearningRoadmapPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const skillGapId = searchParams.get('skill_gap_analysis_id') || undefined;
  const resumeAnalysisId = searchParams.get('resume_analysis_id') || undefined;

  // Step 1: Input
  const [jobTitleInput, setJobTitleInput] = useState('');
  const [selectedResumeId, setSelectedResumeId] = useState('');
  const [uploadMsg, setUploadMsg] = useState<string | null>(null);

  // Step 2 & 3: Track Selection
  const [workflow, setWorkflow] = useState<RoadmapWorkflowSession | null>(null);
  const [pendingTrackName, setPendingTrackName] = useState<string>('');
  const [customTrackName, setCustomTrackName] = useState<string>('');
  const [customTrackDesc, setCustomTrackDesc] = useState<string>('');
  const [showCompare, setShowCompare] = useState(false);

  // Step 4: Configuration
  const [config, setConfig] = useState<RoadmapConfiguration>({
    skill_level: 'intermediate',
    learning_goal: 'Master core skills and build production projects',
    hours_per_week: 8,
    preferred_duration_weeks: 8,
    learning_preference: 'balanced',
  });

  // Step 5 & UI state
  const [step, setStep] = useState<WizardStep>('input');
  const [filterStatus, setFilterStatus] = useState<string>('all');
  const [errorMsg, setErrorMsg] = useState<string | null>(null);
  const [isChangeTrackModalOpen, setIsChangeTrackModalOpen] = useState(false);
  const [hasInitializedStep, setHasInitializedStep] = useState(false);

  const { data: resumesData } = useQuery({
    queryKey: ['resumes'],
    queryFn: () => featuresApi.listResumes(),
  });

  const { data: activeWorkflow, isFetched: wfFetched } = useQuery({
    queryKey: ['active-roadmap-workflow'],
    queryFn: () => featuresApi.getActiveRoadmapWorkflow(),
    retry: false,
  });

  const { data: roadmap, isLoading: loadingRoadmap, isFetched: rmFetched } = useQuery({
    queryKey: ['active-roadmap'],
    queryFn: () => featuresApi.getActiveRoadmap(),
    retry: false,
  });

  const { data: progress } = useQuery({
    queryKey: ['roadmap-progress', roadmap?.id],
    queryFn: () => featuresApi.getRoadmapProgress(),
    enabled: !!roadmap,
  });

  useEffect(() => {
    if (hasInitializedStep || !wfFetched || !rmFetched) return;
    if (activeWorkflow) {
      setWorkflow(activeWorkflow);
      if (activeWorkflow.roadmap_config) {
        setConfig(activeWorkflow.roadmap_config);
      }
      if (activeWorkflow.selected_track?.track_name) {
        setPendingTrackName(activeWorkflow.selected_track.track_name);
      }
      if (activeWorkflow.workflow_status === 'awaiting_track_selection') {
        setStep('select_track');
        setHasInitializedStep(true);
        return;
      }
      if (activeWorkflow.workflow_status === 'track_selected' || activeWorkflow.workflow_status === 'configured') {
        setStep('configure');
        setHasInitializedStep(true);
        return;
      }
    }
    if (roadmap) {
      setStep('roadmap');
    } else {
      setStep('input');
    }
    setHasInitializedStep(true);
  }, [hasInitializedStep, wfFetched, rmFetched, activeWorkflow, roadmap]);

  const uploadMutation = useMutation({
    mutationFn: (file: File) => featuresApi.uploadResume(file),
    onSuccess: (res) => {
      setSelectedResumeId(res.id);
      setUploadMsg(`Uploaded "${res.original_filename}" for track analysis.`);
      setErrorMsg(null);
      queryClient.invalidateQueries({ queryKey: ['resumes'] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const analyzeMutation = useMutation({
    mutationFn: () =>
      featuresApi.analyzeRoadmapTracks({
        job_title: jobTitleInput.trim() || undefined,
        resume_id: selectedResumeId || undefined,
        resume_analysis_id: resumeAnalysisId,
        skill_gap_analysis_id: skillGapId,
      }),
    onSuccess: (wf) => {
      setErrorMsg(null);
      setWorkflow(wf);
      setPendingTrackName('');
      setCustomTrackName('');
      setStep('select_track');
      queryClient.invalidateQueries({ queryKey: ['active-roadmap-workflow'] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const selectTrackMutation = useMutation({
    mutationFn: () => {
      if (!workflow) throw new Error('No active workflow.');
      const chosenName = pendingTrackName === '__custom__' ? customTrackName.trim() : pendingTrackName;
      return featuresApi.selectRoadmapTrack(workflow.id, {
        track_name: chosenName,
        custom_track_description: pendingTrackName === '__custom__' ? customTrackDesc.trim() || undefined : undefined,
      });
    },
    onSuccess: (wf) => {
      setErrorMsg(null);
      setWorkflow(wf);
      setStep('configure');
      queryClient.invalidateQueries({ queryKey: ['active-roadmap-workflow'] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const generateConfirmedMutation = useMutation({
    mutationFn: async () => {
      if (!workflow) throw new Error('No active workflow.');
      await featuresApi.configureRoadmapWorkflow(workflow.id, config);
      return featuresApi.generateConfirmedRoadmap(workflow.id, true);
    },
    onSuccess: () => {
      setErrorMsg(null);
      setStep('roadmap');
      queryClient.invalidateQueries({ queryKey: ['active-roadmap'] });
      queryClient.invalidateQueries({ queryKey: ['roadmap-progress'] });
      queryClient.invalidateQueries({ queryKey: ['active-roadmap-workflow'] });
    },
    onError: (err: Error) => setErrorMsg(err.message),
  });

  const taskMutation = useMutation({
    mutationFn: ({
      taskId,
      status,
    }: {
      taskId: string;
      status: 'not_started' | 'in_progress' | 'completed';
    }) => featuresApi.updateRoadmapTask(taskId, { status }),
    onSuccess: () => {
      queryClient.invalidateQueries({ queryKey: ['active-roadmap'] });
      queryClient.invalidateQueries({ queryKey: ['roadmap-progress'] });
    },
  });

  const resumes = resumesData?.items || [];
  const tasks = roadmap?.tasks || [];
  const filteredTasks =
    filterStatus === 'all' ? tasks : tasks.filter((t) => t.status === filterStatus);
  const completedCount = tasks.filter((t) => t.status === 'completed').length;

  const handleFileChange = (e: React.ChangeEvent<HTMLInputElement>) => {
    const file = e.target.files?.[0];
    if (file) {
      uploadMutation.mutate(file);
      e.target.value = '';
    }
  };

  const handleChangeTrackClick = () => {
    if (completedCount > 0) {
      setIsChangeTrackModalOpen(true);
    } else {
      setStep(workflow?.suggested_tracks?.length ? 'select_track' : 'input');
    }
  };

  const confirmChangeTrack = () => {
    setIsChangeTrackModalOpen(false);
    setStep(workflow?.suggested_tracks?.length ? 'select_track' : 'input');
  };

  const priorityVariant = (p: string): 'danger' | 'warning' | 'primary' | 'default' => {
    if (p === 'critical') return 'danger';
    if (p === 'high') return 'warning';
    if (p === 'medium') return 'primary';
    return 'default';
  };

  const stepIndex = step === 'input' ? 1 : step === 'select_track' ? 3 : step === 'configure' ? 4 : 5;

  return (
    <div className="space-y-6 animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <Map className="w-6 h-6 text-brand-primary" />
            Personalized Learning Roadmap
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            You control the career track. Review AI recommendations, choose your track, configure goals, and confirm before generating.
          </p>
        </div>

        <div className="flex items-center gap-2">
          {roadmap && step !== 'roadmap' && (
            <Button type="button" size="sm" variant="outline" onClick={() => setStep('roadmap')}>
              View Active Roadmap
            </Button>
          )}
          {step === 'roadmap' && (
            <Button
              type="button"
              size="sm"
              variant="outline"
              data-testid="change-track-btn"
              onClick={handleChangeTrackClick}
            >
              <RefreshCw className="w-3.5 h-3.5 mr-1.5" />
              Change Track
            </Button>
          )}
        </div>
      </div>

      {/* 5-Step Progress Indicator */}
      <div className="grid grid-cols-5 gap-2 text-xs">
        {[
          { num: 1, label: '1. Input' },
          { num: 2, label: '2. AI Analysis' },
          { num: 3, label: '3. Select Track' },
          { num: 4, label: '4. Configure' },
          { num: 5, label: '5. Roadmap' },
        ].map((s) => (
          <div
            key={s.num}
            className={`px-3 py-2 rounded-lg border text-center font-medium ${
              stepIndex >= s.num
                ? 'bg-brand-primary/15 border-brand-primary text-white'
                : 'bg-brand-surface/50 border-brand-border text-slate-400'
            }`}
          >
            {s.label}
          </div>
        ))}
      </div>

      {errorMsg && (
        <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300 flex items-center gap-2">
          <AlertTriangle className="w-4 h-4 shrink-0" />
          <span>{errorMsg}</span>
        </div>
      )}

      {/* STEP 1: Input Source */}
      {step === 'input' && (
        <Card className="space-y-5">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <Briefcase className="w-4 h-4 text-brand-primary" />
              Step 1: Enter Job Title and/or Upload Resume
            </CardTitle>
          </CardHeader>

          <div className="grid grid-cols-1 md:grid-cols-2 gap-5">
            <div className="space-y-2">
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300">
                Desired Job Title (Optional if Resume provided)
              </label>
              <input
                type="text"
                data-testid="roadmap-job-title-input"
                placeholder="e.g. Data Engineer, AI Engineer, Backend Developer"
                value={jobTitleInput}
                onChange={(e) => setJobTitleInput(e.target.value)}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3.5 py-2.5 text-sm text-white placeholder-slate-500"
              />
            </div>

            <div className="space-y-2">
              <label className="block text-xs font-semibold uppercase tracking-wider text-slate-300">
                Upload or Select Resume (Optional)
              </label>
              <div className="flex flex-wrap items-center gap-2">
                <label className="inline-flex items-center gap-1.5 px-3 py-2 rounded-lg bg-brand-dark border border-brand-border hover:border-brand-primary cursor-pointer text-xs text-slate-200">
                  <FileUp className="w-4 h-4 text-brand-primary" />
                  <span>{uploadMutation.isPending ? 'Uploading...' : 'Upload PDF/DOCX/TXT'}</span>
                  <input type="file" accept=".pdf,.docx,.txt" onChange={handleFileChange} className="hidden" />
                </label>

                {resumes.length > 0 && (
                  <select
                    value={selectedResumeId}
                    onChange={(e) => setSelectedResumeId(e.target.value)}
                    className="flex-1 rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
                  >
                    <option value="">-- Select uploaded resume --</option>
                    {resumes.map((r) => (
                      <option key={r.id} value={r.id}>
                        {r.original_filename}
                      </option>
                    ))}
                  </select>
                )}
              </div>
              {uploadMsg && <p className="text-xs text-emerald-400">{uploadMsg}</p>}
            </div>
          </div>

          <div className="flex justify-end pt-2">
            <Button
              type="button"
              data-testid="analyze-tracks-btn"
              isLoading={analyzeMutation.isPending}
              disabled={(!jobTitleInput.trim() && !selectedResumeId && !skillGapId && !resumeAnalysisId) || analyzeMutation.isPending}
              onClick={() => analyzeMutation.mutate()}
            >
              <Sparkles className="w-4 h-4 mr-2" />
              Analyze &amp; Recommend Career Tracks
            </Button>
          </div>
        </Card>
      )}

      {/* STEP 2 & 3: AI Recommendations & User Track Selection */}
      {step === 'select_track' && workflow && (
        <div className="space-y-5">
          <Card className="p-4 flex flex-wrap items-center justify-between gap-3">
            <div className="text-xs space-y-1">
              <p className="text-slate-300 font-semibold">
                AI Recommendations Ready — No track has been selected automatically.
              </p>
              <p className="text-slate-400">
                Extracted skills: {workflow.extracted_skills.length > 0 ? workflow.extracted_skills.slice(0, 8).join(', ') : 'From job title'} · Choose one track below or enter your own.
              </p>
            </div>
            <div className="flex items-center gap-2">
              <Button type="button" size="sm" variant="ghost" onClick={() => setStep('input')}>
                Back to Input
              </Button>
              <Button
                type="button"
                size="sm"
                variant="outline"
                onClick={() => setShowCompare((v) => !v)}
              >
                <GitCompare className="w-3.5 h-3.5 mr-1.5" />
                {showCompare ? 'Hide Comparison' : 'Compare Tracks'}
              </Button>
            </div>
          </Card>

          {showCompare && (
            <Card className="overflow-x-auto">
              <table className="w-full text-left text-xs">
                <thead className="border-b border-brand-border text-slate-400 uppercase">
                  <tr>
                    <th className="py-2 pr-3">Track</th>
                    <th className="py-2 pr-3">Difficulty</th>
                    <th className="py-2 pr-3">Duration</th>
                    <th className="py-2 pr-3">You Have</th>
                    <th className="py-2">Missing</th>
                  </tr>
                </thead>
                <tbody className="divide-y divide-brand-border/50">
                  {workflow.suggested_tracks.map((t) => (
                    <tr key={t.track_name} className="text-slate-200">
                      <td className="py-2 pr-3 font-semibold">{t.track_name}</td>
                      <td className="py-2 pr-3 capitalize">{t.estimated_difficulty}</td>
                      <td className="py-2 pr-3">{t.estimated_duration}</td>
                      <td className="py-2 pr-3 text-emerald-400">{t.user_has_skills.length}</td>
                      <td className="py-2 text-amber-300">{t.missing_skills.length}</td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </Card>
          )}

          <div data-testid="track-suggestions-grid" className="grid grid-cols-1 md:grid-cols-2 gap-4">
            {workflow.suggested_tracks.map((track: CareerTrackSuggestion) => {
              const isSelected = pendingTrackName === track.track_name;
              return (
                <button
                  key={track.track_name}
                  type="button"
                  data-testid={`track-card-${track.track_name}`}
                  onClick={() => setPendingTrackName(track.track_name)}
                  className={`text-left p-4 rounded-xl border transition-all space-y-2.5 ${
                    isSelected
                      ? 'bg-brand-primary/15 border-brand-primary ring-1 ring-brand-primary'
                      : 'bg-brand-surface/80 border-brand-border hover:border-slate-600'
                  }`}
                >
                  <div className="flex items-start justify-between gap-2">
                    <div>
                      <h3 className="text-base font-bold text-white">{track.track_name}</h3>
                      <p className="text-xs text-slate-400 mt-0.5">{track.short_description}</p>
                    </div>
                    <div className="flex flex-col items-end gap-1 shrink-0">
                      {track.is_top_recommended && <Badge variant="primary">AI Suggested</Badge>}
                      <Badge variant="default">{track.estimated_difficulty}</Badge>
                    </div>
                  </div>

                  <p className="text-xs text-slate-300">{track.recommendation_reason}</p>

                  <div className="text-[11px] text-slate-400">
                    Duration: <strong className="text-slate-200">{track.estimated_duration}</strong>
                  </div>

                  <div className="flex flex-wrap gap-1">
                    {track.user_has_skills.map((s) => (
                      <span key={s} className="px-2 py-0.5 rounded bg-emerald-500/15 border border-emerald-500/30 text-[11px] text-emerald-300">
                        ✓ {s}
                      </span>
                    ))}
                    {track.missing_skills.map((s) => (
                      <span key={s} className="px-2 py-0.5 rounded bg-amber-500/15 border border-amber-500/30 text-[11px] text-amber-300">
                        + {s}
                      </span>
                    ))}
                  </div>
                </button>
              );
            })}
          </div>

          {/* Custom Track Option */}
          <Card className="p-4 space-y-3">
            <div className="flex items-center justify-between">
              <span className="text-xs font-semibold text-slate-200">
                Or Choose a Custom Career Track
              </span>
              <Button
                type="button"
                size="sm"
                variant={pendingTrackName === '__custom__' ? 'primary' : 'outline'}
                onClick={() => setPendingTrackName('__custom__')}
              >
                Use Custom Track
              </Button>
            </div>
            {pendingTrackName === '__custom__' && (
              <div className="grid grid-cols-1 md:grid-cols-2 gap-3">
                <input
                  type="text"
                  placeholder="Custom Track Name (e.g. Platform Reliability Engineer)"
                  value={customTrackName}
                  onChange={(e) => setCustomTrackName(e.target.value)}
                  className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
                />
                <input
                  type="text"
                  placeholder="Short description (optional)"
                  value={customTrackDesc}
                  onChange={(e) => setCustomTrackDesc(e.target.value)}
                  className="rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-xs text-white"
                />
              </div>
            )}
          </Card>

          <div className="flex justify-end">
            <Button
              type="button"
              data-testid="confirm-track-btn"
              isLoading={selectTrackMutation.isPending}
              disabled={
                !pendingTrackName ||
                (pendingTrackName === '__custom__' && !customTrackName.trim()) ||
                selectTrackMutation.isPending
              }
              onClick={() => selectTrackMutation.mutate()}
            >
              Continue with Selected Track
              <ArrowRight className="w-4 h-4 ml-2" />
            </Button>
          </div>
        </div>
      )}

      {/* STEP 4: Roadmap Configuration */}
      {step === 'configure' && workflow && (
        <Card className="space-y-5">
          <CardHeader>
            <CardTitle className="text-base flex items-center gap-2">
              <SlidersHorizontal className="w-4 h-4 text-brand-primary" />
              Step 4: Configure Roadmap for &ldquo;{workflow.selected_track?.track_name}&rdquo;
            </CardTitle>
          </CardHeader>

          <div className="grid grid-cols-1 sm:grid-cols-2 gap-4 text-xs">
            <label className="space-y-1.5">
              <span className="text-slate-300 font-semibold">Current Skill Level</span>
              <select
                value={config.skill_level}
                onChange={(e) => setConfig({ ...config, skill_level: e.target.value as RoadmapConfiguration['skill_level'] })}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              >
                <option value="beginner">Beginner</option>
                <option value="intermediate">Intermediate</option>
                <option value="advanced">Advanced</option>
              </select>
            </label>

            <label className="space-y-1.5">
              <span className="text-slate-300 font-semibold">Learning Preference</span>
              <select
                value={config.learning_preference}
                onChange={(e) => setConfig({ ...config, learning_preference: e.target.value as RoadmapConfiguration['learning_preference'] })}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              >
                <option value="balanced">Balanced (Theory + Projects)</option>
                <option value="practical">Practical (Hands-on Projects First)</option>
                <option value="theory">Theory (Deep Concepts &amp; Architecture)</option>
              </select>
            </label>

            <label className="space-y-1.5">
              <span className="text-slate-300 font-semibold">Study Hours per Week</span>
              <input
                type="number"
                min={1}
                max={80}
                value={config.hours_per_week}
                onChange={(e) => setConfig({ ...config, hours_per_week: Number(e.target.value) })}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              />
            </label>

            <label className="space-y-1.5">
              <span className="text-slate-300 font-semibold">Preferred Duration (Weeks)</span>
              <input
                type="number"
                min={1}
                max={52}
                value={config.preferred_duration_weeks}
                onChange={(e) => setConfig({ ...config, preferred_duration_weeks: Number(e.target.value) })}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              />
            </label>

            <label className="sm:col-span-2 space-y-1.5">
              <span className="text-slate-300 font-semibold">Learning Goal</span>
              <input
                type="text"
                value={config.learning_goal}
                onChange={(e) => setConfig({ ...config, learning_goal: e.target.value })}
                className="w-full rounded-lg bg-brand-dark border border-brand-border px-3 py-2 text-sm text-white"
              />
            </label>
          </div>

          <div className="flex justify-between pt-2">
            <Button type="button" variant="ghost" onClick={() => setStep('select_track')}>
              Back to Track Selection
            </Button>
            <Button
              type="button"
              data-testid="generate-confirmed-roadmap-btn"
              isLoading={generateConfirmedMutation.isPending}
              onClick={() => generateConfirmedMutation.mutate()}
            >
              <Sparkles className="w-4 h-4 mr-2" />
              Generate Personalized Roadmap
            </Button>
          </div>
        </Card>
      )}

      {/* STEP 5: Generated Roadmap View */}
      {step === 'roadmap' && (
        loadingRoadmap ? (
          <Card className="p-8 text-center text-slate-400 text-sm">Loading roadmap...</Card>
        ) : !roadmap ? (
          <Card className="p-10 text-center space-y-3">
            <Map className="w-10 h-10 text-slate-500 mx-auto" />
            <h2 className="text-lg font-semibold text-white">No Active Learning Roadmap</h2>
            <Button type="button" onClick={() => setStep('input')}>Start Career Track Selection</Button>
          </Card>
        ) : (
          <div className="space-y-6">
            {roadmap.irrelevant_completed_tasks && roadmap.irrelevant_completed_tasks.length > 0 && (
              <Card className="p-4 border-amber-500/30 bg-amber-500/10 text-xs text-amber-200 space-y-1">
                <p className="font-semibold">
                  Track Changed: {roadmap.irrelevant_completed_tasks.length} previously completed task(s) are outside the new track and were archived:
                </p>
                <p className="text-amber-300/90">
                  {roadmap.irrelevant_completed_tasks.map((t) => `${t.title} (${t.skill_name})`).join(' · ')}
                </p>
              </Card>
            )}

            {/* Overview & Progress Summary */}
            <div className="grid grid-cols-1 lg:grid-cols-12 gap-6">
              <Card className="lg:col-span-8 space-y-4">
                <div className="flex items-start justify-between gap-4">
                  <div>
                    <div className="flex items-center gap-2 mb-1.5">
                      <Badge variant="primary">Track: {roadmap.selected_track_name || roadmap.job_role}</Badge>
                      <Badge variant="default">v{roadmap.version}</Badge>
                    </div>
                    <h2 className="text-xl font-bold text-white">{roadmap.title}</h2>
                    {roadmap.selected_track_description && (
                      <p className="text-xs text-slate-400 mt-1">{roadmap.selected_track_description}</p>
                    )}
                    <p className="text-sm text-slate-300 mt-1.5">{roadmap.overview}</p>
                  </div>
                  <div className="text-right shrink-0">
                    <p className="text-xs text-slate-400">Overall Progress</p>
                    <p className="text-3xl font-extrabold text-brand-primary">
                      {roadmap.overall_progress_pct.toFixed(0)}%
                    </p>
                    <p className="text-xs text-slate-500 mt-0.5">{roadmap.estimated_total_hours.toFixed(1)} hrs total</p>
                  </div>
                </div>

                <div className="h-2.5 rounded-full bg-slate-800 overflow-hidden">
                  <div
                    className="h-full bg-gradient-to-r from-brand-primary to-emerald-400 transition-all"
                    style={{ width: `${Math.min(100, roadmap.overall_progress_pct)}%` }}
                  />
                </div>

                <div className="grid grid-cols-1 sm:grid-cols-3 gap-3 pt-2">
                  {(roadmap.phases || []).map((phase) => (
                    <div key={phase.phase_number} className="p-3 rounded-lg bg-brand-dark/50 border border-brand-border">
                      <p className="text-xs font-semibold text-brand-primary">{phase.title}</p>
                      <p className="text-xs text-slate-400 mt-1">{phase.goal}</p>
                    </div>
                  ))}
                </div>
              </Card>

              <Card className="lg:col-span-4 space-y-3">
                <CardHeader>
                  <CardTitle className="text-base">Skill Progress</CardTitle>
                </CardHeader>
                {progress ? (
                  <div className="space-y-3">
                    <div className="flex justify-between text-xs text-slate-300">
                      <span>Completed: {progress.completed_tasks}/{progress.total_tasks}</span>
                      <span>Remaining: {progress.estimated_remaining_hours.toFixed(1)}h</span>
                    </div>
                    <div className="space-y-2 max-h-56 overflow-y-auto pr-1">
                      {progress.skill_progress.map((sp) => (
                        <div key={sp.skill_name} className="space-y-1">
                          <div className="flex justify-between text-xs">
                            <span className="text-slate-200 truncate">{sp.skill_name}</span>
                            <span className="text-slate-400">{sp.completed_tasks}/{sp.total_tasks}</span>
                          </div>
                          <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                            <div
                              className="h-full bg-emerald-400"
                              style={{ width: `${sp.progress_pct}%` }}
                            />
                          </div>
                        </div>
                      ))}
                    </div>
                  </div>
                ) : (
                  <p className="text-xs text-slate-400">Calculating progress...</p>
                )}
              </Card>
            </div>

            {/* Filter Bar */}
            <div className="flex items-center gap-2">
              {['all', 'not_started', 'in_progress', 'completed'].map((st) => (
                <Button
                  key={st}
                  size="sm"
                  variant={filterStatus === st ? 'primary' : 'outline'}
                  onClick={() => setFilterStatus(st)}
                >
                  {st === 'all' ? `All (${tasks.length})` : st.replace('_', ' ')}
                </Button>
              ))}
            </div>

            {/* Task Cards */}
            <div className="space-y-4">
              {filteredTasks.map((task: RoadmapTask) => (
                <Card key={task.id} className="space-y-3">
                  <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                    <div className="space-y-1">
                      <div className="flex flex-wrap items-center gap-2">
                        <Badge variant="default">Phase {task.phase_number} • Week {task.week_number}</Badge>
                        <Badge variant={priorityVariant(task.priority)}>{task.priority}</Badge>
                        <Badge variant="default">{task.skill_name}</Badge>
                        <span className="text-xs text-slate-400 flex items-center gap-1">
                          <Clock className="w-3.5 h-3.5" />
                          {task.estimated_minutes} min
                        </span>
                      </div>
                      <h3 className="text-base font-semibold text-white">{task.title}</h3>
                      <p className="text-xs text-slate-300">{task.description}</p>
                    </div>

                    <div className="flex items-center gap-2 shrink-0">
                      {task.status !== 'completed' ? (
                        <>
                          {task.status === 'not_started' && (
                            <Button
                              size="sm"
                              variant="outline"
                              disabled={taskMutation.isPending}
                              onClick={() => taskMutation.mutate({ taskId: task.id, status: 'in_progress' })}
                            >
                              <PlayCircle className="w-3.5 h-3.5 mr-1.5" />
                              Start
                            </Button>
                          )}
                          <Button
                            size="sm"
                            variant="primary"
                            disabled={taskMutation.isPending}
                            onClick={() => taskMutation.mutate({ taskId: task.id, status: 'completed' })}
                          >
                            <CheckCircle2 className="w-3.5 h-3.5 mr-1.5" />
                            Mark Completed
                          </Button>
                        </>
                      ) : (
                        <Button
                          size="sm"
                          variant="ghost"
                          disabled={taskMutation.isPending}
                          onClick={() => taskMutation.mutate({ taskId: task.id, status: 'not_started' })}
                        >
                          <RotateCcw className="w-3.5 h-3.5 mr-1.5" />
                          Completed (Undo)
                        </Button>
                      )}
                    </div>
                  </div>

                  <div className="grid grid-cols-1 md:grid-cols-2 gap-3 text-xs pt-2 border-t border-brand-border/60">
                    <div>
                      <p className="font-semibold text-slate-300 mb-1">Instructions &amp; Practical Exercise</p>
                      <p className="text-slate-400">{task.instructions}</p>
                      {task.practical_exercise && (
                        <p className="text-slate-300 mt-1.5 italic">{task.practical_exercise}</p>
                      )}
                    </div>
                    <div>
                      <p className="font-semibold text-slate-300 mb-1">Completion Criteria</p>
                      <p className="text-slate-400">{task.completion_criteria}</p>
                      {task.resources && task.resources.length > 0 && (
                        <div className="mt-2 flex flex-wrap gap-2">
                          {task.resources.map((res, idx) =>
                            res.url ? (
                              <a
                                key={idx}
                                href={res.url}
                                target="_blank"
                                rel="noreferrer"
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-brand-dark border border-brand-border text-brand-primary hover:underline"
                              >
                                <BookOpen className="w-3 h-3" />
                                {res.title}
                                <ExternalLink className="w-3 h-3" />
                              </a>
                            ) : (
                              <span
                                key={idx}
                                className="inline-flex items-center gap-1 px-2 py-1 rounded bg-brand-dark border border-brand-border text-slate-300"
                              >
                                <BookOpen className="w-3 h-3" />
                                {res.title} ({res.source})
                              </span>
                            )
                          )}
                        </div>
                      )}
                    </div>
                  </div>
                </Card>
              ))}
            </div>
          </div>
        )
      )}

      {/* Change Track Confirmation Modal */}
      <Modal
        isOpen={isChangeTrackModalOpen}
        onClose={() => setIsChangeTrackModalOpen(false)}
        title="Change Career Track?"
        description={`You currently have ${completedCount} completed task(s) on your roadmap.`}
      >
        <div className="space-y-4 text-xs text-slate-300">
          <p>
            Changing your career track will generate a new roadmap for the track you select. Completed tasks that remain relevant to the new track will be preserved automatically, and tasks outside the new track will be flagged rather than silently discarded.
          </p>
          <div className="flex justify-end gap-2 pt-2 border-t border-brand-border">
            <Button type="button" size="sm" variant="ghost" onClick={() => setIsChangeTrackModalOpen(false)}>
              Cancel
            </Button>
            <Button type="button" size="sm" onClick={confirmChangeTrack}>
              Continue to Change Track
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
