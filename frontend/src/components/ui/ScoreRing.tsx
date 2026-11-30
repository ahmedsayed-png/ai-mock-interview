import { cn } from '../../utils/cn';

interface ScoreRingProps {
  score: number; // 0 to 10
  size?: number;
  strokeWidth?: number;
  label?: string;
  className?: string;
}

export function ScoreRing({ score, size = 96, strokeWidth = 8, label, className }: ScoreRingProps) {
  const normalizedScore = Math.max(0, Math.min(10, score || 0));
  const percentage = (normalizedScore / 10) * 100;
  const radius = (size - strokeWidth) / 2;
  const circumference = 2 * Math.PI * radius;
  const strokeDashoffset = circumference - (percentage / 100) * circumference;

  let colorClass = 'stroke-rose-500';
  if (normalizedScore >= 7.5) {
    colorClass = 'stroke-emerald-400';
  } else if (normalizedScore >= 5.5) {
    colorClass = 'stroke-brand-primary';
  } else if (normalizedScore >= 4.0) {
    colorClass = 'stroke-amber-400';
  }

  return (
    <div className={cn('flex flex-col items-center justify-center', className)}>
      <div className="relative" style={{ width: size, height: size }}>
        <svg className="w-full h-full transform -rotate-90">
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            className="stroke-brand-border/60"
            strokeWidth={strokeWidth}
            fill="transparent"
          />
          <circle
            cx={size / 2}
            cy={size / 2}
            r={radius}
            className={cn('transition-all duration-1000 ease-out', colorClass)}
            strokeWidth={strokeWidth}
            strokeDasharray={circumference}
            strokeDashoffset={strokeDashoffset}
            strokeLinecap="round"
            fill="transparent"
          />
        </svg>
        <div className="absolute inset-0 flex flex-col items-center justify-center">
          <span className="text-2xl font-bold tracking-tight text-white">
            {normalizedScore.toFixed(1)}
          </span>
          <span className="text-[10px] text-slate-400 uppercase tracking-wider font-semibold">/ 10</span>
        </div>
      </div>
      {label && <span className="mt-2 text-xs font-medium text-slate-300">{label}</span>}
    </div>
  );
}
