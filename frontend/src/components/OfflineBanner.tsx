import { WifiOff } from 'lucide-react';
import { states } from '../lib/copy';

export function OfflineBanner({ online }: { online: boolean }) {
  if (online) return null;

  return (
    <div role="status" className="sticky top-0 z-20 border-b border-divider bg-card px-4 py-2.5">
      <p className="mx-auto flex w-full max-w-[600px] items-center justify-center gap-2 text-sm text-body">
        <WifiOff className="h-4 w-4 shrink-0 text-danger" aria-hidden="true" />
        <span>{states.offline}</span>
      </p>
    </div>
  );
}
