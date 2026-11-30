import { useEffect, useRef } from 'react';
import { Bot, User, HelpCircle, FastForward, CheckCircle2, MessageSquare } from 'lucide-react';
import { ConversationTurn } from '../../types/interview';

interface ChatTimelineProps {
  messages: ConversationTurn[];
  isThinking: boolean;
}

export function ChatTimeline({ messages, isThinking }: ChatTimelineProps) {
  const bottomRef = useRef<HTMLDivElement>(null);

  useEffect(() => {
    bottomRef.current?.scrollIntoView({ behavior: 'smooth' });
  }, [messages, isThinking]);

  return (
    <div className="flex-1 overflow-y-auto space-y-4 pr-1 min-h-[240px] max-h-[480px]">
      {messages.length === 0 ? (
        <div className="h-full flex flex-col items-center justify-center p-8 text-center text-slate-500">
          <MessageSquare className="w-8 h-8 mb-2 opacity-40" />
          <p className="text-xs">Interview session timeline will appear here.</p>
        </div>
      ) : (
        messages.map((turn, index) => {
          const isInterviewer = turn.role === 'interviewer';
          const isCandidate = turn.role === 'candidate';
          const isSystem = turn.role === 'system';

          if (isSystem) {
            return (
              <div key={index} className="flex justify-center my-2">
                <span className="text-[11px] font-medium text-slate-400 bg-brand-surface-light border border-brand-border/60 px-3 py-1 rounded-full flex items-center gap-1.5">
                  <CheckCircle2 className="w-3 h-3 text-emerald-400" />
                  {turn.content}
                </span>
              </div>
            );
          }

          return (
            <div
              key={index}
              className={`flex items-start gap-3 ${
                isCandidate ? 'flex-row-reverse' : 'flex-row'
              } animate-fade-in`}
            >
              {/* Avatar Icon */}
              <div
                className={`w-8 h-8 rounded-lg flex items-center justify-center shrink-0 text-white shadow-sm ${
                  isCandidate
                    ? 'bg-gradient-to-tr from-brand-secondary to-teal-700'
                    : 'bg-gradient-to-tr from-brand-primary to-indigo-700'
                }`}
              >
                {isCandidate ? <User className="w-4 h-4" /> : <Bot className="w-4 h-4" />}
              </div>

              {/* Message Bubble */}
              <div
                className={`max-w-[85%] rounded-2xl px-4 py-3 text-sm leading-relaxed ${
                  isCandidate
                    ? 'bg-brand-surface-light border border-brand-border text-slate-100 rounded-tr-sm'
                    : 'bg-brand-surface border border-brand-border/80 text-slate-200 rounded-tl-sm shadow-sm'
                }`}
              >
                {/* Role Header & Tag */}
                <div
                  className={`flex items-center gap-2 mb-1 text-[11px] font-medium text-slate-400 ${
                    isCandidate ? 'justify-end' : 'justify-start'
                  }`}
                >
                  <span className="font-semibold text-slate-300">
                    {isCandidate ? 'You' : 'AI Interviewer'}
                  </span>

                  {turn.type === 'hint' && (
                    <span className="inline-flex items-center gap-0.5 text-[10px] text-amber-400 bg-amber-400/10 px-1.5 py-0.2 rounded border border-amber-400/20">
                      <HelpCircle className="w-2.5 h-2.5" /> Hint
                    </span>
                  )}
                  {turn.type === 'follow_up' && (
                    <span className="inline-flex items-center gap-0.5 text-[10px] text-indigo-400 bg-indigo-400/10 px-1.5 py-0.2 rounded border border-indigo-400/20">
                      Follow-Up
                    </span>
                  )}
                  {turn.content.includes('[SKIPPED]') && (
                    <span className="inline-flex items-center gap-0.5 text-[10px] text-rose-400 bg-rose-400/10 px-1.5 py-0.2 rounded border border-rose-400/20">
                      <FastForward className="w-2.5 h-2.5" /> Skipped
                    </span>
                  )}
                </div>

                {/* Message Body */}
                <div className="whitespace-pre-wrap">{turn.content}</div>

                {/* Score Tag if evaluation recorded on answer */}
                {turn.score !== undefined && turn.score !== null && (
                  <div className="mt-2 pt-2 border-t border-brand-border/40 flex items-center justify-between text-[11px] text-slate-400">
                    <span>Evaluated Score:</span>
                    <span className="font-bold text-emerald-400">{turn.score.toFixed(1)} / 10</span>
                  </div>
                )}
              </div>
            </div>
          );
        })
      )}

      {/* Thinking Indicator Animation */}
      {isThinking && (
        <div className="flex items-start gap-3 animate-fade-in">
          <div className="w-8 h-8 rounded-lg bg-brand-primary flex items-center justify-center shrink-0 text-white animate-pulse">
            <Bot className="w-4 h-4" />
          </div>
          <div className="bg-brand-surface border border-brand-border/80 rounded-2xl rounded-tl-sm px-4 py-3 text-slate-400 flex items-center gap-2 text-xs">
            <div className="flex space-x-1">
              <span className="w-2 h-2 bg-brand-primary rounded-full animate-bounce" />
              <span className="w-2 h-2 bg-brand-primary rounded-full animate-bounce [animation-delay:0.2s]" />
              <span className="w-2 h-2 bg-brand-primary rounded-full animate-bounce [animation-delay:0.4s]" />
            </div>
            <span>Evaluating answer and formulating response...</span>
          </div>
        </div>
      )}

      <div ref={bottomRef} />
    </div>
  );
}
