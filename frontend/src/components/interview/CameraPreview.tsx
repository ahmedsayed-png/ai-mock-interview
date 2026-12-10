import { useEffect, useRef, useState } from 'react';
import { Camera, CameraOff, Mic, MicOff, AlertCircle } from 'lucide-react';
import { Button } from '../ui/Button';

interface CameraPreviewProps {
  candidateName: string;
}

export function CameraPreview({ candidateName }: CameraPreviewProps) {
  const videoRef = useRef<HTMLVideoElement>(null);
  const streamRef = useRef<MediaStream | null>(null);

  const [isCameraOn, setIsCameraOn] = useState<boolean>(false);
  const [isMicOn, setIsMicOn] = useState<boolean>(true);
  const [errorMsg, setErrorMsg] = useState<string | null>(null);

  const startCamera = async () => {
    setErrorMsg(null);
    try {
      if (!navigator.mediaDevices?.getUserMedia) {
        throw new Error('Camera access is not supported by your browser.');
      }
      const stream = await navigator.mediaDevices.getUserMedia({
        video: { width: { ideal: 640 }, height: { ideal: 480 }, facingMode: 'user' },
        audio: true,
      });

      streamRef.current = stream;
      if (videoRef.current) {
        videoRef.current.srcObject = stream;
      }
      setIsCameraOn(true);
    } catch (err: unknown) {
      console.warn('Camera permission or device error:', err);
      let message = 'Could not access webcam. Please verify camera permissions in your browser.';
      const errName = err instanceof Error ? err.name : '';
      if (errName === 'NotAllowedError') {
        message = 'Camera permission was denied. Please allow camera access in browser settings.';
      } else if (errName === 'NotFoundError') {
        message = 'No video capture device was found on this system.';
      }
      setErrorMsg(message);
      setIsCameraOn(false);
    }
  };

  const stopCamera = () => {
    if (streamRef.current) {
      streamRef.current.getTracks().forEach((track) => track.stop());
      streamRef.current = null;
    }
    if (videoRef.current) {
      videoRef.current.srcObject = null;
    }
    setIsCameraOn(false);
  };

  const toggleCamera = () => {
    if (isCameraOn) {
      stopCamera();
    } else {
      startCamera();
    }
  };

  const toggleMic = () => {
    if (streamRef.current) {
      const audioTracks = streamRef.current.getAudioTracks();
      audioTracks.forEach((track) => {
        track.enabled = !isMicOn;
      });
      setIsMicOn(!isMicOn);
    } else {
      setIsMicOn(!isMicOn);
    }
  };

  useEffect(() => {
    return () => {
      stopCamera();
    };
  }, []);

  return (
    <div className="relative rounded-xl overflow-hidden bg-brand-surface-light border border-brand-border aspect-video sm:aspect-[4/3] flex flex-col justify-between p-3 shadow-md group">
      {/* Video Feed or Placeholder */}
      {isCameraOn ? (
        <video
          ref={videoRef}
          autoPlay
          playsInline
          muted
          className="absolute inset-0 w-full h-full object-cover transform -scale-x-100"
        />
      ) : (
        <div className="absolute inset-0 flex flex-col items-center justify-center p-4 text-center bg-gradient-to-b from-brand-surface to-brand-surface-light">
          <div className="w-12 h-12 rounded-full bg-brand-border/60 flex items-center justify-center text-slate-400 mb-2">
            <CameraOff className="w-5 h-5" />
          </div>
          <p className="text-xs font-medium text-slate-300">Camera preview is off</p>
          <p className="text-[11px] text-slate-400 max-w-[200px] mt-0.5">
            Turn on to monitor eye contact & speaking posture
          </p>

          {errorMsg && (
            <div className="mt-2 text-[10px] text-rose-400 bg-rose-500/10 border border-rose-500/20 px-2 py-1 rounded-md flex items-center gap-1 max-w-xs">
              <AlertCircle className="w-3 h-3 shrink-0" />
              <span className="truncate">{errorMsg}</span>
            </div>
          )}

          <Button
            size="sm"
            variant="secondary"
            className="mt-3 text-xs"
            onClick={startCamera}
          >
            <Camera className="w-3.5 h-3.5 mr-1 text-brand-primary" />
            Enable Camera
          </Button>
        </div>
      )}

      {/* Top Overlay Badge */}
      <div className="relative z-10 flex items-center justify-between">
        <div className="flex items-center gap-1.5 px-2 py-1 rounded-md bg-black/60 backdrop-blur-md text-[11px] font-medium text-slate-200 border border-white/10">
          <span className={`w-2 h-2 rounded-full ${isCameraOn ? 'bg-emerald-400 animate-pulse' : 'bg-slate-500'}`} />
          <span className="truncate max-w-[120px]">{candidateName || 'Candidate'}</span>
        </div>

        <span className="text-[9px] uppercase tracking-wider px-1.5 py-0.5 rounded bg-black/40 text-slate-400 backdrop-blur-sm border border-white/5">
          Local Preview
        </span>
      </div>

      {/* Bottom Controls Bar */}
      <div className="relative z-10 flex items-center justify-between pt-2">
        <div className="flex items-center gap-1.5">
          <button
            onClick={toggleCamera}
            title={isCameraOn ? 'Turn off camera' : 'Turn on camera'}
            className={`p-2 rounded-lg text-xs backdrop-blur-md transition-colors border ${
              isCameraOn
                ? 'bg-black/60 text-slate-200 border-white/10 hover:bg-black/80'
                : 'bg-rose-500/20 text-rose-400 border-rose-500/30 hover:bg-rose-500/30'
            }`}
          >
            {isCameraOn ? <Camera className="w-4 h-4" /> : <CameraOff className="w-4 h-4" />}
          </button>

          <button
            onClick={toggleMic}
            title={isMicOn ? 'Mute microphone' : 'Unmute microphone'}
            className={`p-2 rounded-lg text-xs backdrop-blur-md transition-colors border ${
              isMicOn
                ? 'bg-black/60 text-slate-200 border-white/10 hover:bg-black/80'
                : 'bg-rose-500/20 text-rose-400 border-rose-500/30 hover:bg-rose-500/30'
            }`}
          >
            {isMicOn ? <Mic className="w-4 h-4 text-emerald-400" /> : <MicOff className="w-4 h-4" />}
          </button>
        </div>
      </div>
    </div>
  );
}
