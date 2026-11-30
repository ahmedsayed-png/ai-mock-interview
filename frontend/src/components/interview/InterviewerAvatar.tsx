import { Bot, Volume2, VolumeX, Pause, Sparkles } from 'lucide-react';

export type AIStatus = 'ready' | 'thinking' | 'speaking';

interface InterviewerAvatarProps {
  status: AIStatus;
  isVoiceEnabled: boolean;
  onToggleVoice: () => void;
  onStopSpeech: () => void;
}

export function InterviewerAvatar({
  status,
  isVoiceEnabled,
  onToggleVoice,
  onStopSpeech,
}: InterviewerAvatarProps) {
  return (
    <div className="flex items-center justify-between p-3.5 bg-brand-surface border border-brand-border rounded-xl">
      <div className="flex items-center gap-3">
        {/* Animated Avatar Container */}
        <div className="relative">
          <div
            className={`w-11 h-11 rounded-xl flex items-center justify-center transition-all duration-300 shadow-md ${
              status === 'thinking'
                ? 'bg-gradient-to-tr from-brand-primary to-amber-400 animate-pulse'
                : status === 'speaking'
                ? 'bg-gradient-to-tr from-brand-secondary to-brand-primary shadow-brand-secondary/30'
                : 'bg-gradient-to-tr from-brand-surface-light to-brand-border text-brand-primary'
            }`}
          >
            <Bot className="w-6 h-6 text-white" />
          </div>

          {/* Active status dot */}
          <span
            className={`absolute -bottom-1 -right-1 w-3.5 h-3.5 rounded-full border-2 border-brand-surface ${
              status === 'thinking'
                ? 'bg-amber-400 animate-ping'
                : status === 'speaking'
                ? 'bg-brand-secondary animate-pulse'
                : 'bg-emerald-400'
            }`}
          />
        </div>

        {/* AI Information & Status */}
        <div>
          <div className="flex items-center gap-2">
            <span className="font-semibold text-sm text-white">AI Interviewer</span>
            <span className="text-[10px] uppercase font-bold tracking-wider px-1.5 py-0.5 rounded bg-brand-primary/10 text-brand-primary border border-brand-primary/20 flex items-center gap-1">
              <Sparkles className="w-2.5 h-2.5" /> Gemini
            </span>
          </div>

          <div className="flex items-center gap-2 mt-0.5">
            {status === 'thinking' && (
              <span className="text-xs text-amber-400 font-medium flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-amber-400 animate-ping" />
                Analyzing answer & computing parallel scores...
              </span>
            )}
            {status === 'speaking' && (
              <span className="text-xs text-brand-secondary font-medium flex items-center gap-1">
                <span className="flex gap-0.5 items-end h-3">
                  <span className="w-0.5 h-2 bg-brand-secondary animate-pulse" />
                  <span className="w-0.5 h-3 bg-brand-secondary animate-pulse delay-75" />
                  <span className="w-0.5 h-1.5 bg-brand-secondary animate-pulse delay-150" />
                </span>
                Reading question aloud
              </span>
            )}
            {status === 'ready' && (
              <span className="text-xs text-emerald-400 font-medium flex items-center gap-1">
                <span className="w-1.5 h-1.5 rounded-full bg-emerald-400" />
                Listening / Ready for candidate response
              </span>
            )}
          </div>
        </div>
      </div>

      {/* Voice Controls */}
      <div className="flex items-center gap-1.5">
        {status === 'speaking' && (
          <button
            onClick={onStopSpeech}
            className="p-1.5 rounded-lg bg-rose-500/10 border border-rose-500/30 text-rose-400 hover:bg-rose-500/20 text-xs flex items-center gap-1 transition-colors"
            title="Stop speaking"
          >
            <Pause className="w-3.5 h-3.5" />
            <span className="hidden sm:inline">Interrupt</span>
          </button>
        )}

        <button
          onClick={onToggleVoice}
          title={isVoiceEnabled ? 'Mute AI voice output' : 'Enable AI voice output'}
          className={`p-2 rounded-lg text-xs border transition-colors ${
            isVoiceEnabled
              ? 'bg-brand-surface-light border-brand-border text-slate-200 hover:text-white'
              : 'bg-brand-surface-light/40 border-brand-border/40 text-slate-500 hover:text-slate-300'
          }`}
        >
          {isVoiceEnabled ? <Volume2 className="w-4 h-4 text-brand-primary" /> : <VolumeX className="w-4 h-4" />}
        </button>
      </div>
    </div>
  );
}
