interface DownloadButtonProps {
  label: string;
  onClick?: () => void;
  href?: string;
  disabled?: boolean;
  variant?: 'primary' | 'secondary';
}

const BASE =
  'flex h-12 w-full items-center justify-center rounded-button px-5 text-base font-semibold transition-[filter,border-color] disabled:cursor-not-allowed disabled:opacity-60';

const VARIANTS: Record<NonNullable<DownloadButtonProps['variant']>, string> = {
  primary: 'bg-accent text-page hover:brightness-105',
  secondary: 'border border-divider bg-card text-body hover:border-muted',
};

export function DownloadButton({
  label,
  onClick,
  href,
  disabled = false,
  variant = 'primary',
}: DownloadButtonProps) {
  const className = `${BASE} ${VARIANTS[variant]}`;

  if (href) {
    return (
      <a href={href} download="" className={className}>
        {label}
      </a>
    );
  }

  return (
    <button type="button" onClick={onClick} disabled={disabled} className={className}>
      {label}
    </button>
  );
}
