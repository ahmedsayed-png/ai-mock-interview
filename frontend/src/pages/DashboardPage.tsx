import { useState } from 'react';
import { useQuery } from '@tanstack/react-query';
import { Link, useNavigate } from 'react-router-dom';
import {
  Search,
  PlusCircle,
  PlayCircle,
  FileText,
  Clock,
  CheckCircle2,
  Calendar,
  AlertCircle,
  Layers,
  ChevronRight,
  Filter,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import { Button } from '../components/ui/Button';
import { Card } from '../components/ui/Card';
import { Badge } from '../components/ui/Badge';
import { formatDate, getStatusBadgeClass } from '../utils/formatters';

export function DashboardPage() {
  const navigate = useNavigate();
  const [searchTerm, setSearchTerm] = useState('');
  const [statusFilter, setStatusFilter] = useState<string>('all');

  const { data, isLoading, isError, error, refetch } = useQuery({
    queryKey: ['interviews', statusFilter, searchTerm],
    queryFn: () =>
      interviewApi.listInterviews({
        status: statusFilter === 'all' ? undefined : statusFilter,
        candidate_name: searchTerm.trim() || undefined,
        limit: 50,
      }),
  });

  const sessions = data?.items || [];
  const totalCount = data?.total || 0;
  const inProgressCount = sessions.filter((s) => s.interview_status === 'in_progress').length;
  const completedCount = sessions.filter((s) => s.interview_status === 'completed').length;

  return (
    <div className="space-y-8 animate-fade-in">
      {/* Hero Welcome Banner */}
      <div className="relative overflow-hidden rounded-2xl bg-gradient-to-r from-brand-surface via-brand-surface-light to-brand-surface border border-brand-border p-6 sm:p-8 shadow-xl">
        <div className="relative z-10 max-w-2xl">
          <Badge variant="primary" className="mb-3">
            Agentic AI Simulation
          </Badge>
          <h1 className="text-2xl sm:text-3xl font-extrabold text-white tracking-tight">
            AI-Powered Mock Interview Platform
          </h1>
          <p className="mt-2 text-sm sm:text-base text-slate-300">
            Practice realistic technical and behavioral interviews with real-time intent analysis, parallel scoring, and adaptive follow-up questions.
          </p>
          <div className="mt-6 flex flex-wrap gap-3">
            <Button size="lg" onClick={() => navigate('/create')}>
              <PlusCircle className="w-5 h-5 mr-2" />
              Start New Interview
            </Button>
          </div>
        </div>
        {/* Subtle decorative glow */}
        <div className="absolute right-0 top-0 -mt-12 -mr-12 w-96 h-96 bg-brand-primary/10 rounded-full blur-3xl pointer-events-none" />
      </div>

      {/* Metrics Row */}
      <div className="grid grid-cols-1 sm:grid-cols-3 gap-4">
        <Card className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-brand-primary/10 border border-brand-primary/20 flex items-center justify-center text-brand-primary">
            <Layers className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">Total Interviews</p>
            <p className="text-2xl font-bold text-white mt-0.5">{totalCount}</p>
          </div>
        </Card>

        <Card className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-indigo-500/10 border border-indigo-500/20 flex items-center justify-center text-indigo-400">
            <Clock className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">In Progress</p>
            <p className="text-2xl font-bold text-white mt-0.5">{inProgressCount}</p>
          </div>
        </Card>

        <Card className="flex items-center gap-4">
          <div className="w-12 h-12 rounded-xl bg-emerald-500/10 border border-emerald-500/20 flex items-center justify-center text-emerald-400">
            <CheckCircle2 className="w-6 h-6" />
          </div>
          <div>
            <p className="text-xs font-medium text-slate-400 uppercase tracking-wider">Completed Sessions</p>
            <p className="text-2xl font-bold text-white mt-0.5">{completedCount}</p>
          </div>
        </Card>
      </div>

      {/* Search & Filter Controls */}
      <div className="flex flex-col sm:flex-row gap-3 items-stretch sm:items-center justify-between">
        <div className="relative flex-1 max-w-md">
          <Search className="absolute left-3.5 top-1/2 -translate-y-1/2 w-4 h-4 text-slate-400" />
          <input
            type="text"
            placeholder="Search candidate name..."
            value={searchTerm}
            onChange={(e) => setSearchTerm(e.target.value)}
            className="w-full pl-10 pr-4 py-2 bg-brand-surface border border-brand-border rounded-lg text-sm text-slate-100 placeholder-slate-500 focus:outline-none focus:border-brand-primary focus:ring-1 focus:ring-brand-primary transition-all"
          />
        </div>

        <div className="flex items-center gap-2">
          <Filter className="w-4 h-4 text-slate-400" />
          <select
            value={statusFilter}
            onChange={(e) => setStatusFilter(e.target.value)}
            className="bg-brand-surface border border-brand-border rounded-lg px-3 py-2 text-sm text-slate-200 focus:outline-none focus:border-brand-primary"
          >
            <option value="all">All Statuses</option>
            <option value="planned">Planned / Ready</option>
            <option value="in_progress">In Progress</option>
            <option value="completed">Completed</option>
          </select>
        </div>
      </div>

      {/* Interviews Table / List */}
      <Card className="p-0 overflow-hidden">
        {isLoading ? (
          <div className="p-12 text-center">
            <div className="w-8 h-8 border-2 border-brand-primary border-t-transparent rounded-full animate-spin mx-auto mb-3" />
            <p className="text-sm text-slate-400">Loading interview sessions...</p>
          </div>
        ) : isError ? (
          <div className="p-12 text-center text-rose-400">
            <AlertCircle className="w-8 h-8 mx-auto mb-2 opacity-80" />
            <p className="font-semibold text-sm">Failed to load interview sessions</p>
            <p className="text-xs text-slate-400 mt-1 max-w-md mx-auto">
              {error instanceof Error ? error.message : 'Please check your connection to the API backend.'}
            </p>
            <Button variant="outline" size="sm" onClick={() => refetch()} className="mt-4">
              Retry
            </Button>
          </div>
        ) : sessions.length === 0 ? (
          <div className="p-12 text-center">
            <div className="w-12 h-12 rounded-full bg-brand-surface-light border border-brand-border flex items-center justify-center mx-auto mb-3 text-slate-400">
              <Layers className="w-6 h-6" />
            </div>
            <h3 className="text-base font-semibold text-slate-200">No interviews found</h3>
            <p className="text-xs text-slate-400 mt-1 max-w-sm mx-auto">
              {searchTerm || statusFilter !== 'all'
                ? 'Try adjusting your search criteria or filter to see more sessions.'
                : 'Create your first AI mock interview session to get started.'}
            </p>
            <Button size="sm" onClick={() => navigate('/create')} className="mt-4">
              <PlusCircle className="w-4 h-4 mr-1.5" />
              Create Interview
            </Button>
          </div>
        ) : (
          <div className="overflow-x-auto">
            <table className="w-full text-left text-sm">
              <thead className="bg-brand-surface-light/60 border-b border-brand-border text-xs text-slate-400 uppercase tracking-wider font-semibold">
                <tr>
                  <th className="py-3.5 px-4 sm:px-6">Candidate & Role</th>
                  <th className="py-3.5 px-4">Level & Type</th>
                  <th className="py-3.5 px-4">Questions</th>
                  <th className="py-3.5 px-4">Status</th>
                  <th className="py-3.5 px-4">Created</th>
                  <th className="py-3.5 px-4 sm:px-6 text-right">Actions</th>
                </tr>
              </thead>
              <tbody className="divide-y divide-brand-border/60">
                {sessions.map((session) => (
                  <tr
                    key={session.session_id}
                    className="hover:bg-brand-surface-light/30 transition-colors group"
                  >
                    <td className="py-4 px-4 sm:px-6">
                      <div className="font-semibold text-slate-100">{session.candidate_name}</div>
                      <div className="text-xs text-slate-400">{session.job_role}</div>
                    </td>

                    <td className="py-4 px-4">
                      <div className="capitalize text-slate-200 font-medium">{session.experience_level}</div>
                      <div className="text-xs text-slate-400 capitalize">{session.interview_type}</div>
                    </td>

                    <td className="py-4 px-4">
                      <span className="font-medium text-slate-200">{session.number_of_questions}</span>
                      <span className="text-xs text-slate-400 ml-1">questions</span>
                    </td>

                    <td className="py-4 px-4">
                      <span
                        className={`inline-flex items-center px-2.5 py-0.5 rounded-full text-xs font-medium border capitalize ${getStatusBadgeClass(
                          session.interview_status
                        )}`}
                      >
                        {session.interview_status.replace('_', ' ')}
                      </span>
                    </td>

                    <td className="py-4 px-4 text-xs text-slate-400">
                      <div className="flex items-center gap-1.5">
                        <Calendar className="w-3.5 h-3.5" />
                        <span>{formatDate(session.created_at)}</span>
                      </div>
                    </td>

                    <td className="py-4 px-4 sm:px-6 text-right">
                      <div className="flex items-center justify-end gap-2">
                        {session.interview_status === 'completed' ? (
                          <Link to={`/interviews/${session.session_id}/report`}>
                            <Button size="sm" variant="secondary" className="text-xs">
                              <FileText className="w-3.5 h-3.5 mr-1 text-brand-secondary" />
                              Report
                            </Button>
                          </Link>
                        ) : session.interview_status === 'in_progress' ? (
                          <Link to={`/interviews/${session.session_id}/workspace`}>
                            <Button size="sm" variant="primary" className="text-xs">
                              <PlayCircle className="w-3.5 h-3.5 mr-1" />
                              Resume
                            </Button>
                          </Link>
                        ) : (
                          <Link to={`/interviews/${session.session_id}/lobby`}>
                            <Button size="sm" variant="primary" className="text-xs">
                              <PlayCircle className="w-3.5 h-3.5 mr-1" />
                              Lobby
                            </Button>
                          </Link>
                        )}

                        <Link to={`/interviews/${session.session_id}/history`}>
                          <Button size="sm" variant="ghost" className="text-xs p-1.5">
                            <ChevronRight className="w-4 h-4 text-slate-400 group-hover:text-white transition-colors" />
                          </Button>
                        </Link>
                      </div>
                    </td>
                  </tr>
                ))}
              </tbody>
            </table>
          </div>
        )}
      </Card>
    </div>
  );
}
