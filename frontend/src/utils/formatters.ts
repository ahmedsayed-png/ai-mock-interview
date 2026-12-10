export function formatDate(dateString: string): string {
  try {
    const d = new Date(dateString);
    return d.toLocaleDateString('en-US', {
      month: 'short',
      day: 'numeric',
      year: 'numeric',
      hour: '2-digit',
      minute: '2-digit',
    });
  } catch {
    return dateString;
  }
}

export function formatDuration(seconds: number): string {
  const mins = Math.floor(seconds / 60);
  const secs = seconds % 60;
  return `${mins.toString().padStart(2, '0')}:${secs.toString().padStart(2, '0')}`;
}

export function getStatusBadgeClass(status: string): string {
  switch (status?.toLowerCase()) {
    case 'completed':
      return 'bg-emerald-500/10 text-emerald-400 border-emerald-500/20';
    case 'in_progress':
      return 'bg-indigo-500/10 text-indigo-400 border-indigo-500/20';
    case 'ready':
    case 'planned':
      return 'bg-amber-500/10 text-amber-400 border-amber-500/20';
    case 'failed':
    case 'cancelled':
      return 'bg-rose-500/10 text-rose-400 border-rose-500/20';
    default:
      return 'bg-slate-500/10 text-slate-400 border-slate-500/20';
  }
}

export function getScoreColor(score?: number | null): string {
  if (score === undefined || score === null) return 'text-slate-400';
  if (score >= 8) return 'text-emerald-400';
  if (score >= 6) return 'text-indigo-400';
  if (score >= 4) return 'text-amber-400';
  return 'text-rose-400';
}

const LANGUAGE_TO_BCP47: Record<string, string> = {
  english: 'en-US',
  arabic: 'ar-SA',
  spanish: 'es-ES',
  french: 'fr-FR',
  german: 'de-DE',
};

export function mapInterviewLanguageToBcp47(language?: string | null): string {
  if (!language) return 'en-US';
  const normalized = language.trim().toLowerCase();
  if (LANGUAGE_TO_BCP47[normalized]) {
    return LANGUAGE_TO_BCP47[normalized];
  }
  if (/^[a-z]{2}-[A-Z]{2}$/.test(language.trim())) {
    return language.trim();
  }
  return 'en-US';
}
