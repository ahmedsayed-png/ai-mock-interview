import React from 'react';
import { Link, useLocation } from 'react-router-dom';
import { Bot, PlusCircle, LayoutDashboard, Sparkles, Activity, ShieldCheck, FileText, Target, Map, BarChart2, KeyRound } from 'lucide-react';
import { cn } from '../utils/cn';

export function AppLayout({ children }: { children: React.ReactNode }) {
  const location = useLocation();

  const isCurrent = (path: string) => {
    if (path === '/' && location.pathname === '/') return true;
    if (path !== '/' && location.pathname.startsWith(path)) return true;
    return false;
  };

  return (
    <div className="min-h-screen bg-brand-dark text-slate-100 flex flex-col font-sans selection:bg-brand-primary/30 selection:text-white">
      {/* Top Navigation */}
      <header className="sticky top-0 z-40 w-full border-b border-brand-border/80 bg-brand-dark/80 backdrop-blur-md">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 h-16 flex items-center justify-between">
          {/* Logo & Brand */}
          <Link to="/" className="flex items-center gap-3 group">
            <div className="w-10 h-10 rounded-xl bg-gradient-to-tr from-brand-primary to-brand-secondary flex items-center justify-center shadow-lg shadow-brand-primary/20 group-hover:scale-105 transition-transform">
              <Bot className="w-5 h-5 text-white" />
            </div>
            <div>
              <div className="flex items-center gap-2">
                <span className="font-bold text-lg tracking-tight bg-gradient-to-r from-white via-slate-200 to-slate-400 bg-clip-text text-transparent">
                  MockAI
                </span>
                <span className="inline-flex items-center px-1.5 py-0.5 rounded text-[10px] font-semibold bg-brand-primary/10 text-brand-primary border border-brand-primary/20">
                  <Sparkles className="w-2.5 h-2.5 mr-0.5" /> AGENTIC
                </span>
              </div>
              <p className="text-[11px] text-brand-muted font-medium">LangGraph Mock Interview Simulator</p>
            </div>
          </Link>

          {/* Nav Links */}
          <nav className="flex items-center gap-1.5 sm:gap-2 overflow-x-auto">
            <Link
              to="/"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <LayoutDashboard className="w-4 h-4" />
              <span className="hidden md:inline">Dashboard</span>
            </Link>

            <Link
              to="/resume-analysis"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/resume-analysis')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <FileText className="w-4 h-4" />
              <span>Resume</span>
            </Link>

            <Link
              to="/skill-gaps"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/skill-gaps')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <Target className="w-4 h-4" />
              <span>Skill Gaps</span>
            </Link>

            <Link
              to="/roadmap"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/roadmap')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <Map className="w-4 h-4" />
              <span>Roadmap</span>
            </Link>

            <Link
              to="/performance"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/performance')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <BarChart2 className="w-4 h-4" />
              <span>Performance</span>
            </Link>

            <Link
              to="/agent-activity"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/agent-activity')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <Activity className="w-4 h-4" />
              <span>Agent Activity</span>
            </Link>

            <Link
              to="/api-management"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/api-management')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <KeyRound className="w-4 h-4" />
              <span className="hidden lg:inline">API Keys</span>
            </Link>

            <Link
              to="/governance"
              className={cn(
                'flex items-center gap-1.5 px-3 py-2 rounded-lg text-sm font-medium transition-colors whitespace-nowrap',
                isCurrent('/governance')
                  ? 'bg-brand-surface-light text-white border border-brand-border'
                  : 'text-slate-400 hover:text-slate-200 hover:bg-white/5'
              )}
            >
              <ShieldCheck className="w-4 h-4" />
              <span className="hidden lg:inline">Governance</span>
            </Link>

            <Link
              to="/create"
              className={cn(
                'flex items-center gap-1.5 px-3.5 py-2 rounded-lg text-sm font-medium transition-all shadow-sm whitespace-nowrap',
                'bg-brand-primary hover:bg-brand-primary-hover text-white shadow-brand-primary/20'
              )}
            >
              <PlusCircle className="w-4 h-4" />
              <span>New Interview</span>
            </Link>
          </nav>
        </div>
      </header>

      {/* Main Page Area */}
      <main className="flex-1 max-w-7xl w-full mx-auto px-4 sm:px-6 lg:px-8 py-6 sm:py-8">
        {children}
      </main>

      {/* Footer */}
      <footer className="border-t border-brand-border/60 bg-brand-surface/30 py-4 mt-auto">
        <div className="max-w-7xl mx-auto px-4 sm:px-6 lg:px-8 flex flex-col sm:flex-row items-center justify-between text-xs text-slate-500 gap-2">
          <div className="flex items-center gap-2">
            <Activity className="w-3.5 h-3.5 text-emerald-400" />
            <span>FastAPI • LangGraph Multi-Agent Engine • Google Gemini</span>
          </div>
          <div className="flex items-center gap-4">
            <a
              href="http://localhost:8000/docs"
              target="_blank"
              rel="noreferrer"
              className="hover:text-slate-300 transition-colors"
            >
              API Swagger
            </a>
            <span className="text-slate-700">•</span>
            <span>Version 0.1.0</span>
          </div>
        </div>
      </footer>
    </div>
  );
}
