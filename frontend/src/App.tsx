import { BrowserRouter, Routes, Route, Navigate } from 'react-router-dom';
import { QueryClient, QueryClientProvider } from '@tanstack/react-query';
import { AppLayout } from './layouts/AppLayout';
import { DashboardPage } from './pages/DashboardPage';
import { CreateInterviewPage } from './pages/CreateInterviewPage';
import { InterviewLobbyPage } from './pages/InterviewLobbyPage';
import { InterviewWorkspacePage } from './pages/InterviewWorkspacePage';
import { InterviewReportPage } from './pages/InterviewReportPage';
import { InterviewHistoryPage } from './pages/InterviewHistoryPage';
import { GovernancePage } from './pages/GovernancePage';
import { ResumeAnalysisPage } from './pages/ResumeAnalysisPage';
import { SkillGapAnalysisPage } from './pages/SkillGapAnalysisPage';
import { LearningRoadmapPage } from './pages/LearningRoadmapPage';
import { InterviewPerformancePage } from './pages/InterviewPerformancePage';
import { AgentActivityPage } from './pages/AgentActivityPage';
import { ApiManagementPage } from './pages/ApiManagementPage';

const queryClient = new QueryClient({
  defaultOptions: {
    queries: {
      refetchOnWindowFocus: false,
      staleTime: 1000 * 30, // 30 seconds
    },
  },
});

export function App() {
  return (
    <QueryClientProvider client={queryClient}>
      <BrowserRouter>
        <AppLayout>
          <Routes>
            <Route path="/" element={<DashboardPage />} />
            <Route path="/create" element={<CreateInterviewPage />} />
            <Route path="/interviews/:sessionId/lobby" element={<InterviewLobbyPage />} />
            <Route path="/interviews/:sessionId/workspace" element={<InterviewWorkspacePage />} />
            <Route path="/interviews/:sessionId/report" element={<InterviewReportPage />} />
            <Route path="/interviews/:sessionId/history" element={<InterviewHistoryPage />} />
            <Route path="/governance" element={<GovernancePage />} />
            <Route path="/resume-analysis" element={<ResumeAnalysisPage />} />
            <Route path="/skill-gaps" element={<SkillGapAnalysisPage />} />
            <Route path="/roadmap" element={<LearningRoadmapPage />} />
            <Route path="/performance" element={<InterviewPerformancePage />} />
            <Route path="/agent-activity" element={<AgentActivityPage />} />
            <Route path="/agent-activity/:sessionId" element={<AgentActivityPage />} />
            <Route path="/api-management" element={<ApiManagementPage />} />
            <Route path="*" element={<Navigate to="/" replace />} />
          </Routes>
        </AppLayout>
      </BrowserRouter>
    </QueryClientProvider>
  );
}

export default App;
