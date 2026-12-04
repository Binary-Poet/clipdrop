import { copy } from '../lib/copy';

export function Hero() {
  return (
    <div>
      <h1 className="text-hero-mobile font-bold text-body sm:text-hero-desktop">{copy.hero.title}</h1>
      <p className="mt-3 text-[15px] leading-relaxed text-muted sm:text-base">{copy.hero.subtitle}</p>
    </div>
  );
}
