import React, { useState, useRef, useEffect } from 'react';
import { Send, Mic, MicOff, HelpCircle, FastForward, StopCircle } from 'lucide-react';
import { Button } from '../ui/Button';

interface SpeechRecognitionResultLike {
  0: { transcript: string };
}

interface SpeechRecognitionEventLike {
  resultIndex: number;
  results: ArrayLike<SpeechRecognitionResultLike>;
}

interface SpeechRecognitionErrorEventLike {
  error: string;
}

interface SpeechRecognitionInstance {
  continuous: boolean;
  interimResults: boolean;
  lang: string;
  onresult: ((event: SpeechRecognitionEventLike) => void) | null;
  onerror: ((event: SpeechRecognitionErrorEventLike) => void) | null;
  onend: (() => void) | null;
  start: () => void;
  stop: () => void;
  abort: () => void;
}

type SpeechRecognitionConstructor = new () => SpeechRecognitionInstance;

interface WindowWithSpeechRecognition extends Window {
  SpeechRecognition?: SpeechRecognitionConstructor;
  webkitSpeechRecognition?: SpeechRecognitionConstructor;
}

interface MessageInputProps {
  onSendMessage: (message: string) => void;
  onRequestHint: () => void;
  onSkipQuestion: () => void;
  onEndInterview: () => void;
  disabled?: boolean;
  speechLang?: string;
}

export function MessageInput({
  onSendMessage,
  onRequestHint,
  onSkipQuestion,
  onEndInterview,
  disabled = false,
  speechLang = 'en-US',
}: MessageInputProps) {
  const [text, setText] = useState('');
  const [isListening, setIsListening] = useState(false);
  const [speechSupported, setSpeechSupported] = useState(true);
  const recognitionRef = useRef<SpeechRecognitionInstance | null>(null);
  const textareaRef = useRef<HTMLTextAreaElement>(null);

  // Initialize Web Speech API for voice dictation
  useEffect(() => {
    const speechWindow = window as unknown as WindowWithSpeechRecognition;
    const SpeechRecognition =
      speechWindow.SpeechRecognition || speechWindow.webkitSpeechRecognition;

    if (SpeechRecognition) {
      const recognition = new SpeechRecognition();
      recognition.continuous = true;
      recognition.interimResults = true;
      recognition.lang = speechLang;

      recognition.onresult = (event: SpeechRecognitionEventLike) => {
        let transcript = '';
        for (let i = event.resultIndex; i < event.results.length; i++) {
          transcript += event.results[i][0].transcript;
        }
        if (transcript.trim()) {
          setText((prev) => (prev ? `${prev} ${transcript.trim()}` : transcript.trim()));
        }
      };

      recognition.onerror = (event: SpeechRecognitionErrorEventLike) => {
        console.warn('Speech recognition error:', event.error);
        setIsListening(false);
      };

      recognition.onend = () => {
        setIsListening(false);
      };

      recognitionRef.current = recognition;
    } else {
      setSpeechSupported(false);
    }

    return () => {
      if (recognitionRef.current) {
        recognitionRef.current.abort();
      }
    };
  }, [speechLang]);

  const toggleListening = () => {
    if (!speechSupported) {
      alert('Speech-to-text is not supported in this browser. Please use Google Chrome or Microsoft Edge.');
      return;
    }

    if (isListening) {
      recognitionRef.current?.stop();
      setIsListening(false);
    } else {
      try {
        recognitionRef.current?.start();
        setIsListening(true);
      } catch (err) {
        console.warn('Failed to start speech recognition:', err);
      }
    }
  };

  const handleKeyDown = (e: React.KeyboardEvent<HTMLTextAreaElement>) => {
    if (e.key === 'Enter' && !e.shiftKey) {
      e.preventDefault();
      handleSend();
    }
  };

  const handleSend = () => {
    const trimmed = text.trim();
    if (!trimmed || disabled) return;

    if (isListening) {
      recognitionRef.current?.stop();
      setIsListening(false);
    }

    onSendMessage(trimmed);
    setText('');
    if (textareaRef.current) {
      textareaRef.current.style.height = 'auto';
    }
  };

  // Auto-resize textarea
  const handleInput = (e: React.ChangeEvent<HTMLTextAreaElement>) => {
    setText(e.target.value);
    e.target.style.height = 'auto';
    e.target.style.height = `${Math.min(e.target.scrollHeight, 180)}px`;
  };

  return (
    <div className="space-y-3 pt-3 border-t border-brand-border/80">
      {/* Quick Action Buttons Row */}
      <div className="flex flex-wrap items-center justify-between gap-2">
        <div className="flex items-center gap-2">
          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onRequestHint}
            disabled={disabled}
            className="text-xs py-1 px-2.5 h-8 text-amber-300 hover:text-amber-200 border-amber-500/20 hover:border-amber-500/40"
          >
            <HelpCircle className="w-3.5 h-3.5 mr-1 text-amber-400" />
            Request Hint
          </Button>

          <Button
            type="button"
            variant="secondary"
            size="sm"
            onClick={onSkipQuestion}
            disabled={disabled}
            className="text-xs py-1 px-2.5 h-8 text-slate-300 hover:text-white"
          >
            <FastForward className="w-3.5 h-3.5 mr-1 text-slate-400" />
            Skip Question
          </Button>
        </div>

        <Button
          type="button"
          variant="danger"
          size="sm"
          onClick={onEndInterview}
          disabled={disabled}
          className="text-xs py-1 px-2.5 h-8"
        >
          <StopCircle className="w-3.5 h-3.5 mr-1" />
          End Interview
        </Button>
      </div>

      {/* Main Text Input & Speech Controls */}
      <div className="relative flex items-end gap-2 bg-brand-surface border border-brand-border rounded-xl p-2 shadow-inner focus-within:border-brand-primary focus-within:ring-1 focus-within:ring-brand-primary transition-all">
        {/* Voice Dictation Button */}
        <button
          type="button"
          onClick={toggleListening}
          disabled={disabled}
          title={
            !speechSupported
              ? 'Speech recognition not supported in this browser'
              : isListening
              ? 'Click to stop listening'
              : 'Click to dictate your answer with your microphone'
          }
          className={`p-2 rounded-lg text-xs transition-colors shrink-0 mb-0.5 ${
            isListening
              ? 'bg-rose-500 text-white animate-pulse'
              : 'bg-brand-surface-light text-slate-400 hover:text-slate-200 hover:bg-slate-700'
          }`}
        >
          {isListening ? <Mic className="w-4 h-4" /> : <MicOff className="w-4 h-4" />}
        </button>

        {/* Text Area */}
        <textarea
          ref={textareaRef}
          rows={1}
          value={text}
          onChange={handleInput}
          onKeyDown={handleKeyDown}
          disabled={disabled}
          placeholder={
            isListening
              ? 'Listening to your speech... Speak clearly or edit text before sending.'
              : 'Type your answer here... (Press Enter to send, Shift+Enter for new line)'
          }
          className="flex-1 bg-transparent border-0 text-slate-100 placeholder-slate-500 text-sm focus:outline-none focus:ring-0 resize-none py-1.5 px-1 max-h-[160px] min-h-[36px]"
        />

        {/* Send Button */}
        <Button
          type="button"
          size="sm"
          variant="primary"
          onClick={handleSend}
          disabled={disabled || !text.trim()}
          className="h-9 px-3 shrink-0 mb-0.5"
        >
          <Send className="w-4 h-4" />
        </Button>
      </div>

      {isListening && (
        <div className="flex items-center gap-2 text-xs text-rose-400 font-medium px-2 animate-pulse">
          <span className="w-2 h-2 rounded-full bg-rose-500" />
          <span>Speech dictation active: your spoken words are automatically inserted into the text box for review.</span>
        </div>
      )}
    </div>
  );
}
