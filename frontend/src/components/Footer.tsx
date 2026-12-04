import { copy } from '../lib/copy';

export function Footer() {
  return (
    <footer className="safe-x safe-bottom mx-auto w-full max-w-[600px] pt-6">
      <div className="border-t border-divider pt-6">
        <p className="text-sm text-body">{copy.footer.line}</p>
        <p className="mt-2 text-xs leading-relaxed text-muted">{copy.footer.notice}</p>
        <nav className="mt-2 flex flex-wrap items-center gap-x-2">
          <a
            href="/privacy.html"
            className="inline-flex min-h-[48px] items-center px-2 text-xs text-muted underline underline-offset-4 transition-colors hover:text-body"
          >
            {copy.footer.privacy}
          </a>
          <a
            href="/terms.html"
            className="inline-flex min-h-[48px] items-center px-2 text-xs text-muted underline underline-offset-4 transition-colors hover:text-body"
          >
            {copy.footer.terms}
          </a>
        </nav>
      </div>
    </footer>
  );
}
