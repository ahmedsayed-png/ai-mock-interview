import { useState, useEffect, useRef, useCallback } from 'react';
import { useParams, useNavigate, Link } from 'react-router-dom';
import { useQuery, useMutation } from '@tanstack/react-query';
import {
  AlertTriangle,
  ArrowLeft,
  FileText,
  StopCircle,
  Sparkles,
} from 'lucide-react';
import { interviewApi } from '../services/interviewApi';
import {
  ConversationTurn,
  EvaluationSummary,
  InterviewQuestion,
  PlannedQuestion,
} from '../types/interview';
import { Button } from '../components/ui/Button';
import { Modal } from '../components/ui/Modal';
import { CameraPreview } from '../components/interview/CameraPreview';
import { InterviewerAvatar, AIStatus } from '../components/interview/InterviewerAvatar';
import { ActiveQuestionCard } from '../components/interview/ActiveQuestionCard';
import { ChatTimeline } from '../components/interview/ChatTimeline';
import { MessageInput } from '../components/interview/MessageInput';
import { WorkspaceSidebar } from '../components/interview/WorkspaceSidebar';
import { AgentActivityPanel } from '../components/interview/AgentActivityPanel';
import { mapInterviewLanguageToBcp47 } from '../utils/formatters';

export function InterviewWorkspacePage() {
  const { sessionId } = useParams<{ sessionId: string }>();
  const navigate = useNavigate();

  // State
  const [messages, setMessages] = useState<ConversationTurn[]>([]);
  const [currentQuestion, setCurrentQuestion] = useState<InterviewQuestion | PlannedQuestion | null>(null);
  const [currentQuestionIndex, setCurrentQuestionIndex] = useState<number>(0);
  const [followUpCount, setFollowUpCount] = useState<number>(0);
  const [latestEvaluation, setLatestEvaluation] = useState<EvaluationSummary | null>(null);
  const [isCompleted, setIsCompleted] = useState<boolean>(false);
  const [aiStatus, setAiStatus] = useState<AIStatus>('ready');

  // Voice synthesis (TTS)
  const [isVoiceEnabled, setIsVoiceEnabled] = useState<boolean>(true);
  const lastSpokenTextRef = useRef<string>('');

  // End Interview Confirmation Modal
  const [isEndModalOpen, setIsEndModalOpen] = useState<boolean>(false);
  const hasHydratedHistoryRef = useRef<boolean>(false);

  // 1. Fetch interview configuration details
  const { data: interview, isLoading, isError, error } = useQuery({
    queryKey: ['interview-workspace', sessionId],
    queryFn: () => interviewApi.getInterview(sessionId!),
    enabled: !!sessionId,
  });

  const speechLang = mapInterviewLanguageToBcp47(interview?.language);
  const shouldLoadHistory =
    !!sessionId &&
    !!interview &&
    (interview.interview_status === 'in_progress' || interview.interview_status === 'completed');

  const { data: historyData } = useQuery({
    queryKey: ['interview-history', sessionId],
    queryFn: () => interviewApi.getHistory(sessionId!),
    enabled: shouldLoadHistory,
    retry: 1,
  });

  useEffect(() => {
    hasHydratedHistoryRef.current = false;
  }, [sessionId]);

  useEffect(() => {
    if (!interview) return;
    if (interview.interview_status === 'completed') {
      setIsCompleted(true);
    }
    if (
      !hasHydratedHistoryRef.current &&
      historyData?.conversation_history &&
      historyData.conversation_history.length > 0
    ) {
      hasHydratedHistoryRef.current = true;
      setMessages(historyData.conversation_history);
    }
  }, [interview, historyData]);

  // Speech synthesis helper
  const speakText = useCallback(
    (textToSpeak: string) => {
      if (!isVoiceEnabled || !('speechSynthesis' in window)) return;
      if (!textToSpeak || textToSpeak === lastSpokenTextRef.current) return;

      window.speechSynthesis.cancel();
      const utterance = new SpeechSynthesisUtterance(textToSpeak);
      utterance.rate = 1.0;
      utterance.pitch = 1.0;
      utterance.lang = speechLang;

      utterance.onstart = () => setAiStatus('speaking');
      utterance.onend = () => setAiStatus('ready');
      utterance.onerror = () => setAiStatus('ready');

      lastSpokenTextRef.current = textToSpeak;
      window.speechSynthesis.speak(utterance);
    },
    [isVoiceEnabled, speechLang]
  );

  const stopSpeech = () => {
    if ('speechSynthesis' in window) {
      window.speechSynthesis.cancel();
      setAiStatus('ready');
    }
  };

  // 2. Start or Resume Session Mutation
  const startMutation = useMutation({
    mutationFn: () => interviewApi.startInterview(sessionId!),
    onSuccess: (data) => {
      if (data.current_question) {
        setCurrentQuestion(data.current_question);
      }
      setCurrentQuestionIndex(data.current_question_index || 0);

      const opening =
        data.opening_message ||
        data.current_question?.question_text ||
        "Hello! I am your AI interviewer. Let's begin.";

      setMessages((prev) => {
        if (prev.length === 0) {
          return [
            {
              role: 'interviewer',
              content: opening,
              question_index: data.current_question_index,
              type: 'main_question',
            },
          ];
        }
        return prev;
      });

      speakText(opening);
    },
  });

  const { mutate: startMutate, isPending: isStartPending, isSuccess: isStartSuccess, isError: isStartError } = startMutation;

  // Automatically start/resume when page loads
  useEffect(() => {
    if (sessionId && !isStartPending && !isStartSuccess && !isStartError) {
      startMutate();
    }
  }, [sessionId, isStartPending, isStartSuccess, isStartError, startMutate]);

  // Clean up speech on unmount
  useEffect(() => {
    return () => {
      if ('speechSynthesis' in window) {
        window.speechSynthesis.cancel();
      }
    };
  }, []);

  // 3. Send Candidate Message Mutation
  const messageMutation = useMutation({
    mutationFn: (text: string) => interviewApi.sendMessage(sessionId!, text),
    onMutate: (text: string) => {
      setAiStatus('thinking');
      stopSpeech();

      // Optimistically add candidate message
      setMessages((prev) => [
        ...prev,
        {
          role: 'candidate',
          content: text,
          question_index: currentQuestionIndex,
          type: 'answer',
        },
      ]);
    },
    onSuccess: (response) => {
      setAiStatus('ready');

      // Update question pointer and status
      if (response.current_question) {
        setCurrentQuestion(response.current_question);
      }
      setCurrentQuestionIndex(response.current_question_index);

      if (response.evaluation_summary) {
        setLatestEvaluation(response.evaluation_summary);
      }

      // Check intent
      let messageType: 'main_question' | 'follow_up' | 'hint' | 'clarification' = 'main_question';
      if (response.intent === 'HINT') messageType = 'hint';
      else if (response.intent === 'UNCLEAR') messageType = 'clarification';
      else if (response.evaluation_summary?.decision === 'ASK_TARGETED_FOLLOW_UP') {
        messageType = 'follow_up';
        setFollowUpCount((prev) => prev + 1);
      } else {
        setFollowUpCount(0);
      }

      // Append interviewer response
      setMessages((prev) => [
        ...prev,
        {
          role: 'interviewer',
          content: response.response_message,
          question_index: response.current_question_index,
          type: messageType,
          score: response.evaluation_summary?.average_score,
        },
      ]);

      speakText(response.response_message);

      if (response.is_completed || response.interview_status === 'completed') {
        setIsCompleted(true);
      }
    },
    onError: (err: unknown) => {
      setAiStatus('ready');
      setMessages((prev) => [
        ...prev,
        {
          role: 'system',
          content: `Error: ${err instanceof Error ? err.message : 'Failed to process message. Please retry.'}`,
        },
      ]);
    },
  });

  // 4. End Interview Early Mutation
  const endMutation = useMutation({
    mutationFn: () => interviewApi.endInterview(sessionId!),
    onSuccess: () => {
      navigate(`/interviews/${sessionId}/report`);
    },
  });

  const handleSendMessage = (text: string) => {
    messageMutation.mutate(text);
  };

  const handleRequestHint = () => {
    handleSendMessage('Can I get a hint, please?');
  };

  const handleSkipQuestion = () => {
    handleSendMessage('Skip this question please');
  };

  const handleConfirmEnd = () => {
    setIsEndModalOpen(false);
    endMutation.mutate();
  };

  if (isLoading) {
    return (
      <div className="py-24 text-center">
        <div className="w-8 h-8 border-2 border-brand-primary border-t-transparent rounded-full animate-spin mx-auto mb-3" />
        <p className="text-sm text-slate-400">Loading interview workspace...</p>
      </div>
    );
  }

  if (isError || !interview) {
    return (
      <div className="max-w-md mx-auto py-16 text-center">
        <AlertTriangle className="w-10 h-10 text-rose-400 mx-auto mb-3" />
        <h2 className="text-lg font-bold text-white">Interview Not Found</h2>
        <p className="text-xs text-slate-400 mt-1">{error instanceof Error ? error.message : 'Session missing.'}</p>
        <Link to="/">
          <Button variant="secondary" size="sm" className="mt-4">
            <ArrowLeft className="w-4 h-4 mr-1.5" />
            Back to Dashboard
          </Button>
        </Link>
      </div>
    );
  }

  const totalQuestions = interview.number_of_questions || 3;

  return (
    <div className="py-1 space-y-4 animate-fade-in">
      {/* Top Bar Navigation */}
      <div className="flex items-center justify-between pb-3 border-b border-brand-border/60">
        <div className="flex items-center gap-3">
          <Link
            to="/"
            className="p-1.5 rounded-lg bg-brand-surface border border-brand-border text-slate-400 hover:text-white transition-colors"
          >
            <ArrowLeft className="w-4 h-4" />
          </Link>
          <div>
            <h1 className="text-base sm:text-lg font-bold text-white leading-tight">
              {interview.job_role} Mock Interview
            </h1>
            <p className="text-xs text-slate-400">
              Candidate: <span className="text-slate-200">{interview.candidate_name}</span> •{' '}
              <span className="capitalize">{interview.experience_level}</span> Level
            </p>
          </div>
        </div>

        <div className="flex items-center gap-2">
          {isCompleted ? (
            <Link to={`/interviews/${sessionId}/report`}>
              <Button size="sm" variant="primary">
                <FileText className="w-4 h-4 mr-1.5" />
                View Final Report
              </Button>
            </Link>
          ) : (
            <Button
              size="sm"
              variant="danger"
              onClick={() => setIsEndModalOpen(true)}
              isLoading={endMutation.isPending}
            >
              <StopCircle className="w-4 h-4 mr-1.5" />
              End Session
            </Button>
          )}
        </div>
      </div>

      {/* Completion Banner */}
      {isCompleted && (
        <div className="p-4 rounded-xl bg-emerald-500/10 border border-emerald-500/30 flex items-center justify-between animate-fade-in">
          <div className="flex items-center gap-3">
            <div className="w-8 h-8 rounded-lg bg-emerald-500/20 text-emerald-400 flex items-center justify-center">
              <Sparkles className="w-4 h-4" />
            </div>
            <div>
              <h2 className="text-sm font-bold text-emerald-400">Interview Session Concluded!</h2>
              <p className="text-xs text-slate-300">
                All questions have been evaluated. Your personalized scorecard, competency breakdown, and study roadmap are ready.
              </p>
            </div>
          </div>
          <Link to={`/interviews/${sessionId}/report`}>
            <Button size="sm" variant="primary">
              <FileText className="w-4 h-4 mr-1.5" />
              View Comprehensive Report
            </Button>
          </Link>
        </div>
      )}

      {/* Main Workspace Split Layout */}
      <div className="grid grid-cols-1 lg:grid-cols-12 gap-5">
        {/* Left / Center Area: AI Interviewer, Active Question, Timeline, Message Input */}
        <div className="lg:col-span-8 space-y-4">
          {/* AI Interviewer Status & Voice Controls */}
          <InterviewerAvatar
            status={aiStatus}
            isVoiceEnabled={isVoiceEnabled}
            onToggleVoice={() => {
              const nextState = !isVoiceEnabled;
              setIsVoiceEnabled(nextState);
              if (!nextState) stopSpeech();
            }}
            onStopSpeech={stopSpeech}
          />

          {/* Current Question Banner */}
          <ActiveQuestionCard
            question={currentQuestion}
            currentIndex={currentQuestionIndex}
            totalQuestions={totalQuestions}
            followUpCount={followUpCount}
          />

          {/* Conversation Transcript Timeline */}
          <div className="p-4 rounded-xl bg-brand-surface/70 border border-brand-border/80 shadow-md">
            <div className="text-xs font-semibold uppercase tracking-wider text-slate-400 pb-2 mb-2 border-b border-brand-border/60 flex items-center justify-between">
              <span>Live Dialogue & Evaluation Timeline</span>
              <span className="text-[11px] text-slate-500">
                {messages.length} exchange{messages.length === 1 ? '' : 's'}
              </span>
            </div>

            <ChatTimeline messages={messages} isThinking={aiStatus === 'thinking'} />

            {/* Candidate Interaction Input */}
            {!isCompleted ? (
              <MessageInput
                onSendMessage={handleSendMessage}
                onRequestHint={handleRequestHint}
                onSkipQuestion={handleSkipQuestion}
                onEndInterview={() => setIsEndModalOpen(true)}
                disabled={aiStatus === 'thinking' || messageMutation.isPending}
                speechLang={speechLang}
              />
            ) : (
              <div className="pt-4 border-t border-brand-border/60 text-center">
                <p className="text-xs text-slate-400">
                  This interview has completed. View your detailed performance report above.
                </p>
              </div>
            )}
          </div>
        </div>

        {/* Right Area: Candidate Camera Preview & Progress Sidebar */}
        <div className="lg:col-span-4 space-y-4">
          {/* Local Camera Preview */}
          <CameraPreview candidateName={interview.candidate_name} />

          {/* Sidebar Metrics */}
          <WorkspaceSidebar
            currentIndex={currentQuestionIndex}
            totalQuestions={totalQuestions}
            candidateName={interview.candidate_name}
            jobRole={interview.job_role}
            experienceLevel={interview.experience_level}
            followUpCount={followUpCount}
            latestEvaluation={latestEvaluation}
            isCompleted={isCompleted}
          />

          {/* Unobtrusive Live Agent Activity Panel */}
          {sessionId && <AgentActivityPanel sessionId={sessionId} />}
        </div>
      </div>

      {/* End Interview Confirmation Modal */}
      <Modal
        isOpen={isEndModalOpen}
        onClose={() => setIsEndModalOpen(false)}
        title="Conclude Interview Early?"
        description="Are you sure you want to end this interview session now?"
      >
        <div className="space-y-4 text-xs text-slate-300">
          <p>
            Ending the interview will terminate the conversation, persist all completed answers and scores, and generate your final evaluation report with the questions answered so far.
          </p>

          <div className="flex justify-end gap-2.5 pt-3 border-t border-brand-border">
            <Button variant="ghost" size="sm" onClick={() => setIsEndModalOpen(false)}>
              Cancel & Continue Interview
            </Button>
            <Button
              variant="danger"
              size="sm"
              onClick={handleConfirmEnd}
              isLoading={endMutation.isPending}
            >
              <StopCircle className="w-4 h-4 mr-1.5" />
              Confirm & Generate Report
            </Button>
          </div>
        </div>
      </Modal>
    </div>
  );
}
