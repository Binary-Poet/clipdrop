import { AlertCircle, CheckCircle2, Info, Loader2 } from 'lucide-react';
import type { StateKey } from '../lib/copy';

export type Tone = 'loading' | 'error' | 'success' | 'muted';

export const toneForState: Record<StateKey, Tone> = {
  emptyInput: 'muted',
  invalidLink: 'error',
  parsing: 'loading',
  videoInaccessible: 'error',
  videoDeleted: 'error',
  privateContent: 'error',
  networkError: 'error',
  serverBusy: 'error',
  taskTimeout: 'error',
  downloadReady: 'success',
  taskExpired: 'error',
  offline: 'error',
};

interface StatePanelProps {
  tone: Tone;
  message: string;
  action?: { label: string; onClick: () => void };
  className?: string;
}

function ToneIcon({ tone }: { tone: Tone }) {
  if (tone === 'loading') {
    return <Loader2 className="h-4 w-4 shrink-0 animate-spin text-accent" aria-hidden="true" />;
  }
  if (tone === 'success') {
    return <CheckCircle2 className="h-4 w-4 shrink-0 text-accent" aria-hidden="true" />;
  }
  if (tone === 'muted') {
    return <Info className="h-4 w-4 shrink-0 text-muted" aria-hidden="true" />;
  }
  return <AlertCircle className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />;
}

const TONE_CLASSES: Record<Tone, string> = {
  loading: 'border-divider bg-page text-body',
  success: 'border-accent/30 bg-accent/10 text-body',
  muted: 'border-divider bg-page text-muted',
  error: 'border-danger/30 bg-danger/10 text-danger',
};

export function StatePanel({ tone, message, action, className = '' }: StatePanelProps) {
  return (
    <div
      role={tone === 'error' ? 'alert' : 'status'}
      className={`rounded-card border px-4 py-3 ${TONE_CLASSES[tone]} ${className}`}
    >
      <div className="flex items-start gap-2.5">
        <ToneIcon tone={tone} />
        <p className="min-w-0 flex-1 break-words text-sm leading-relaxed">{message}</p>
      </div>
      {action && (
        <button
          type="button"
          onClick={action.onClick}
          className="mt-3 inline-flex h-12 w-full items-center justify-center rounded-button border border-divider bg-card px-4 text-sm font-medium text-body transition-colors hover:border-muted sm:w-auto"
        >
          {action.label}
        </button>
      )}
    </div>
  );
}
