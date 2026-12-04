import { copy } from '../lib/copy';

export function Steps() {
  return (
    <section aria-labelledby="steps-title" className="mt-6">
      <h2 id="steps-title" className="sr-only">
        {copy.steps.title}
      </h2>
      <ol className="grid gap-3 sm:grid-cols-3">
        {copy.steps.items.map((item) => (
          <li
            key={item.no}
            className="flex items-center gap-2 rounded-card border border-divider bg-card px-4 py-3"
          >
            <span className="text-xs font-medium tracking-wider text-accent">{item.no}</span>
            <span aria-hidden="true" className="text-divider">
              —
            </span>
            <span className="min-w-0 text-sm text-body">{item.text}</span>
          </li>
        ))}
      </ol>
    </section>
  );
}
