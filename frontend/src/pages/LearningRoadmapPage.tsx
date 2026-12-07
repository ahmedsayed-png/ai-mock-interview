import { useState } from 'react';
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
} from 'lucide-react';
import { featuresApi } from '../services/featuresApi';
import { RoadmapTask } from '../types/features';
import { Card, CardHeader, CardTitle } from '../components/ui/Card';
import { Button } from '../components/ui/Button';
import { Badge } from '../components/ui/Badge';

export function LearningRoadmapPage() {
  const [searchParams] = useSearchParams();
  const queryClient = useQueryClient();

  const skillGapId = searchParams.get('skill_gap_analysis_id') || undefined;
  const resumeAnalysisId = searchParams.get('resume_analysis_id') || undefined;
  const sessionId = searchParams.get('session_id') || undefined;

  const [genError, setGenError] = useState<string | null>(null);
  const [filterStatus, setFilterStatus] = useState<string>('all');

  const { data: roadmap, isLoading, isError } = useQuery({
    queryKey: ['active-roadmap'],
    queryFn: () => featuresApi.getActiveRoadmap(),
    retry: false,
  });

  const { data: progress } = useQuery({
    queryKey: ['roadmap-progress', roadmap?.id],
    queryFn: () => featuresApi.getRoadmapProgress(),
    enabled: !!roadmap,
  });

  const generateMutation = useMutation({
    mutationFn: () =>
      featuresApi.generateRoadmap({
        skill_gap_analysis_id: skillGapId,
        resume_analysis_id: resumeAnalysisId,
        session_id: sessionId,
        regenerate: true,
      }),
    onSuccess: () => {
      setGenError(null);
      queryClient.invalidateQueries({ queryKey: ['active-roadmap'] });
      queryClient.invalidateQueries({ queryKey: ['roadmap-progress'] });
    },
    onError: (err: Error) => setGenError(err.message),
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

  const tasks = roadmap?.tasks || [];
  const filteredTasks =
    filterStatus === 'all' ? tasks : tasks.filter((t) => t.status === filterStatus);

  const priorityVariant = (p: string): 'danger' | 'warning' | 'primary' | 'default' => {
    if (p === 'critical') return 'danger';
    if (p === 'high') return 'warning';
    if (p === 'medium') return 'primary';
    return 'default';
  };

  return (
    <div className="space-y-8 animate-fade-in">
      <div className="flex flex-col sm:flex-row sm:items-center justify-between gap-4">
        <div>
          <h1 className="text-2xl font-bold text-white flex items-center gap-2.5">
            <Map className="w-6 h-6 text-brand-primary" />
            Personalized Learning Roadmap
          </h1>
          <p className="text-sm text-slate-400 mt-1">
            Phased learning plan combining Skill Gap Analysis and Resume findings. Completed tasks are preserved when regenerating.
          </p>
        </div>
        <Button
          onClick={() => generateMutation.mutate()}
          disabled={generateMutation.isPending}
        >
          <RefreshCw className={`w-4 h-4 mr-2 ${generateMutation.isPending ? 'animate-spin' : ''}`} />
          {roadmap ? 'Regenerate Roadmap' : 'Generate Roadmap'}
        </Button>
      </div>

      {genError && (
        <div className="p-3 rounded-lg bg-red-500/10 border border-red-500/30 text-xs text-red-300">
          {genError}
        </div>
      )}

      {isLoading ? (
        <div className="py-16 text-center text-sm text-slate-400">Loading your learning roadmap...</div>
      ) : isError || !roadmap ? (
        <Card className="py-12 text-center space-y-4">
          <BookOpen className="w-10 h-10 text-brand-primary mx-auto" />
          <h2 className="text-lg font-bold text-white">No Active Learning Roadmap</h2>
          <p className="text-sm text-slate-400 max-w-md mx-auto">
            Generate a personalized learning roadmap from your latest Skill Gap Analysis or Resume Analysis, or click the button above to create a role-based baseline roadmap.
          </p>
          <Button onClick={() => generateMutation.mutate()} disabled={generateMutation.isPending}>
            Generate My Learning Roadmap
          </Button>
        </Card>
      ) : (
        <div className="space-y-6">
          {/* Overview & Progress */}
          <div className="grid grid-cols-1 md:grid-cols-4 gap-4">
            <Card className="md:col-span-2 space-y-2">
              <div className="flex items-center gap-2">
                <Badge variant="primary">Version {roadmap.version}</Badge>
                <Badge variant="default">{roadmap.job_role}</Badge>
              </div>
              <h2 className="text-lg font-bold text-white">{roadmap.title}</h2>
              <p className="text-xs text-slate-300 leading-relaxed">{roadmap.overview}</p>
            </Card>

            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Overall Progress</p>
              <p className="text-3xl font-extrabold text-emerald-400 mt-1">
                {roadmap.overall_progress_pct.toFixed(0)}%
              </p>
              <div className="h-2 rounded-full bg-slate-800 mt-2 overflow-hidden">
                <div
                  className="h-full bg-emerald-500 rounded-full transition-all"
                  style={{ width: `${Math.min(100, roadmap.overall_progress_pct)}%` }}
                />
              </div>
              {progress && (
                <p className="text-xs text-slate-400 mt-2">
                  {progress.completed_tasks}/{progress.total_tasks} tasks completed
                </p>
              )}
            </Card>

            <Card>
              <p className="text-xs uppercase tracking-wider text-slate-400">Estimated Effort</p>
              <p className="text-3xl font-extrabold text-white mt-1">
                {progress ? progress.estimated_remaining_hours : roadmap.estimated_total_hours}h
              </p>
              <p className="text-xs text-slate-400 mt-1">
                remaining of {roadmap.estimated_total_hours}h total
              </p>
            </Card>
          </div>

          {/* Weekly Learning Plan Phases */}
          {roadmap.phases.length > 0 && (
            <Card className="space-y-4">
              <CardHeader>
                <CardTitle className="text-base">Phased Weekly Plan</CardTitle>
              </CardHeader>
              <div className="grid grid-cols-1 md:grid-cols-3 gap-4">
                {roadmap.phases.map((p) => (
                  <div key={p.phase_number} className="p-4 rounded-xl bg-brand-dark/50 border border-brand-border space-y-2">
                    <p className="text-sm font-bold text-white">{p.title}</p>
                    <p className="text-xs text-slate-400">{p.goal}</p>
                    <div className="space-y-1 pt-2 border-t border-brand-border/50">
                      {p.weeks.map((w) => (
                        <p key={w.week_number} className="text-xs text-slate-300">
                          <span className="font-semibold text-brand-primary">Week {w.week_number}:</span> {w.skills.join(', ')}
                        </p>
                      ))}
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Skill Improvement Tracking */}
          {progress && progress.skill_progress.length > 0 && (
            <Card className="space-y-3">
              <CardHeader>
                <CardTitle className="text-base">Skill Progress Tracking</CardTitle>
              </CardHeader>
              <div className="grid grid-cols-1 sm:grid-cols-2 lg:grid-cols-3 gap-3">
                {progress.skill_progress.map((sp) => (
                  <div key={sp.skill_name} className="p-3 rounded-lg bg-brand-dark/40 border border-brand-border">
                    <div className="flex justify-between text-xs mb-1">
                      <span className="font-semibold text-white">{sp.skill_name}</span>
                      <span className="text-slate-400">{sp.completed_tasks}/{sp.total_tasks}</span>
                    </div>
                    <div className="h-1.5 rounded-full bg-slate-800 overflow-hidden">
                      <div
                        className="h-full bg-brand-secondary rounded-full"
                        style={{ width: `${sp.progress_pct}%` }}
                      />
                    </div>
                  </div>
                ))}
              </div>
            </Card>
          )}

          {/* Task Filter & Cards */}
          <div className="flex flex-wrap items-center justify-between gap-3">
            <h3 className="text-lg font-bold text-white">Learning Tasks ({filteredTasks.length})</h3>
            <div className="flex gap-2">
              {(['all', 'not_started', 'in_progress', 'completed'] as const).map((st) => (
                <Button
                  key={st}
                  size="sm"
                  variant={filterStatus === st ? 'primary' : 'outline'}
                  onClick={() => setFilterStatus(st)}
                >
                  {st === 'all' ? 'All' : st.replace('_', ' ')}
                </Button>
              ))}
            </div>
          </div>

          <div className="space-y-4">
            {filteredTasks.map((task: RoadmapTask) => (
              <Card key={task.id} className="space-y-3">
                <div className="flex flex-col sm:flex-row sm:items-start justify-between gap-3">
                  <div className="space-y-1">
                    <div className="flex flex-wrap items-center gap-2">
                      <Badge variant={priorityVariant(task.priority)}>{task.priority}</Badge>
                      <Badge variant="default">Phase {task.phase_number} • Week {task.week_number}</Badge>
                      <Badge variant="default">{task.difficulty}</Badge>
                      <span className="text-xs text-slate-400 flex items-center gap-1">
                        <Clock className="w-3.5 h-3.5" /> {task.estimated_minutes} min
                      </span>
                    </div>
                    <h4 className="text-base font-bold text-white">{task.title}</h4>
                    <p className="text-xs text-slate-300">{task.description}</p>
                  </div>

                  <div className="flex items-center gap-2 shrink-0">
                    {task.status !== 'in_progress' && task.status !== 'completed' && (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={taskMutation.isPending}
                        onClick={() => taskMutation.mutate({ taskId: task.id, status: 'in_progress' })}
                      >
                        <PlayCircle className="w-4 h-4 mr-1.5" />
                        Start
                      </Button>
                    )}
                    {task.status !== 'completed' ? (
                      <Button
                        size="sm"
                        disabled={taskMutation.isPending}
                        onClick={() => taskMutation.mutate({ taskId: task.id, status: 'completed' })}
                      >
                        <CheckCircle2 className="w-4 h-4 mr-1.5" />
                        Mark Complete
                      </Button>
                    ) : (
                      <Button
                        size="sm"
                        variant="outline"
                        disabled={taskMutation.isPending}
                        onClick={() => taskMutation.mutate({ taskId: task.id, status: 'in_progress' })}
                      >
                        <RotateCcw className="w-4 h-4 mr-1.5" />
                        Revisit
                      </Button>
                    )}
                  </div>
                </div>

                <div className="grid grid-cols-1 md:grid-cols-2 gap-4 pt-2 border-t border-brand-border/60 text-xs">
                  <div className="space-y-1.5">
                    <p className="font-semibold text-slate-200">Instructions & Exercise</p>
                    <p className="text-slate-400">{task.instructions}</p>
                    {task.practical_exercise && (
                      <p className="text-slate-300">
                        <strong className="text-brand-secondary">Exercise:</strong> {task.practical_exercise}
                      </p>
                    )}
                    <p className="text-slate-400">
                      <strong className="text-slate-200">Completion Criteria:</strong> {task.completion_criteria}
                    </p>
                  </div>

                  <div className="space-y-1.5">
                    <p className="font-semibold text-slate-200">Recommended Resources</p>
                    {task.resources.map((res, idx) => (
                      <div key={idx} className="flex items-center justify-between gap-2 p-2 rounded bg-brand-dark/40 border border-brand-border/60">
                        <div>
                          <p className="text-slate-200 font-medium">{res.title}</p>
                          <p className="text-[11px] text-slate-500">{res.source} • {res.resource_type}</p>
                        </div>
                        {res.url ? (
                          <a
                            href={res.url}
                            target="_blank"
                            rel="noreferrer"
                            className="text-brand-primary hover:underline flex items-center gap-1 shrink-0"
                          >
                            Open <ExternalLink className="w-3 h-3" />
                          </a>
                        ) : (
                          <span className="text-[11px] text-slate-500 shrink-0">Reference</span>
                        )}
                      </div>
                    ))}
                  </div>
                </div>
              </Card>
            ))}
          </div>
        </div>
      )}
    </div>
  );
}
