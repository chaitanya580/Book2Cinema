import type { ReactNode } from "react";

export function Prose({ title, updated, children }: { title: string; updated: string; children: ReactNode }) {
  return (
    <article>
      <h1 className="font-display text-4xl font-semibold text-paper">{title}</h1>
      <p className="mt-2 text-sm text-mute">Last updated {updated}</p>
      <div className="mt-10 space-y-5 text-[15px] leading-relaxed text-soft [&_h2]:mt-10 [&_h2]:font-display [&_h2]:text-2xl [&_h2]:text-paper [&_li]:ml-5 [&_li]:list-disc [&_strong]:text-paper">
        {children}
      </div>
    </article>
  );
}
