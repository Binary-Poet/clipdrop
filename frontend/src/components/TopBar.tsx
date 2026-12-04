import { copy } from '../lib/copy';
import { LogoMark } from './LogoMark';

export function TopBar() {
  return (
    <header className="safe-x mx-auto flex w-full max-w-[600px] items-center justify-between pt-4 sm:pt-6">
      <div className="flex items-center gap-2.5">
        <LogoMark className="h-7 w-7 shrink-0" />
        <span className="text-base font-semibold tracking-tight text-body">{copy.brand.name}</span>
      </div>
      <span className="hidden items-center rounded-full border border-divider px-2.5 py-1 text-[11px] uppercase tracking-[0.14em] text-muted sm:inline-flex">
        {copy.brand.tag}
      </span>
    </header>
  );
}
