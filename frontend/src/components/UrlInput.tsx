import { useRef } from 'react';
import { AlertCircle, X } from 'lucide-react';
import { copy } from '../lib/copy';

export interface FieldMessage {
  text: string;
  tone: 'error' | 'muted';
}

interface UrlInputProps {
  value: string;
  onChange: (value: string) => void;
  onSubmit: () => void;
  onPasteError: () => void;
  message: FieldMessage | null;
  disabled: boolean;
}

export function UrlInput({ value, onChange, onSubmit, onPasteError, message, disabled }: UrlInputProps) {
  const inputRef = useRef<HTMLInputElement>(null);

  const handlePaste = async () => {
    const clipboard = navigator.clipboard;
    if (!clipboard || typeof clipboard.readText !== 'function') {
      onPasteError();
      return;
    }
    try {
      const text = await clipboard.readText();
      if (text.trim().length === 0) return;
      onChange(text.trim());
    } catch {
      onPasteError();
    }
  };

  const handleClear = () => {
    onChange('');
    inputRef.current?.focus();
  };

  return (
    <form
      className="mt-6"
      noValidate
      onSubmit={(event) => {
        event.preventDefault();
        onSubmit();
      }}
    >
      <label className="sr-only" htmlFor="tiktok-url">
        {copy.input.label}
      </label>
      <div className="relative">
        <input
          ref={inputRef}
          id="tiktok-url"
          name="url"
          type="url"
          inputMode="url"
          autoComplete="off"
          autoCapitalize="off"
          autoCorrect="off"
          spellCheck={false}
          enterKeyHint="go"
          placeholder={copy.input.placeholder}
          value={value}
          onChange={(event) => onChange(event.target.value)}
          aria-invalid={message?.tone === 'error'}
          aria-describedby={message ? 'tiktok-url-message' : undefined}
          className="h-14 w-full rounded-input border border-divider bg-page pl-4 pr-12 text-base text-body placeholder:text-muted focus:border-accent focus:outline-none focus-visible:ring-2 focus-visible:ring-accent/40"
        />
        {value.length > 0 && (
          <button
            type="button"
            onClick={handleClear}
            aria-label={copy.input.clear}
            className="absolute right-1 top-1/2 flex h-12 w-12 -translate-y-1/2 items-center justify-center rounded-button text-muted transition-colors hover:text-body"
          >
            <X className="h-4 w-4" aria-hidden="true" />
          </button>
        )}
      </div>

      <div className="mt-3 flex items-center gap-3">
        <button
          type="button"
          onClick={() => {
            void handlePaste();
          }}
          disabled={disabled}
          className="h-12 shrink-0 rounded-button border border-divider px-4 text-sm font-medium text-body transition-colors hover:border-muted disabled:cursor-not-allowed disabled:opacity-60"
        >
          {copy.input.paste}
        </button>
        <button
          type="submit"
          disabled={disabled}
          className="h-12 min-w-0 flex-1 rounded-button bg-accent px-5 text-base font-semibold text-page transition-[filter] hover:brightness-105 disabled:cursor-not-allowed disabled:opacity-60"
        >
          {copy.input.submit}
        </button>
      </div>

      {message && (
        <p
          id="tiktok-url-message"
          role="alert"
          className={`mt-3 flex items-start gap-2 text-sm ${
            message.tone === 'error' ? 'text-danger' : 'text-muted'
          }`}
        >
          <AlertCircle className="mt-0.5 h-4 w-4 shrink-0" aria-hidden="true" />
          <span className="min-w-0 break-words">{message.text}</span>
        </p>
      )}
    </form>
  );
}
