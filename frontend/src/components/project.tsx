"use client";

import clsx from "clsx";
import Link from "next/link";
import { useParams, usePathname } from "next/navigation";
import { createContext, useContext, type ReactNode } from "react";
import { Check, CircleAlert, Loader2 } from "lucide-react";
import { useResource } from "@/lib/hooks";
import type { ProjectState, StepKey, StepState } from "@/lib/types";
import { MovieStatusBadge } from "./status";
import { ErrorText, Skeleton } from "./ui";

interface ProjectCtx {
  project: ProjectState;
  reload: () => Promise<ProjectState | null>;
}

const Ctx = createContext<ProjectCtx | null>(null);

export function useProject(): ProjectCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useProject must be used inside <ProjectProvider>");
  return v;
}

export const STEPS: { key: StepKey; label: string; href: string }[] = [
  { key: "upload", label: "Book", href: "" },
  { key: "analysis", label: "Story", href: "/analysis" },
  { key: "characters", label: "Characters", href: "/characters" },
  { key: "customize", label: "Customize", href: "/customize" },
  { key: "screenplay", label: "Screenplay", href: "/screenplay" },
  { key: "storyboard", label: "Storyboard", href: "/storyboard" },
  { key: "production", label: "Production", href: "/production" },
];

function StepIcon({ state, index }: { state: StepState; index: number }) {
  if (state === "done") return <Check className="size-3.5" aria-hidden />;
  if (state === "active") return <Loader2 className="size-3.5 animate-spin" aria-hidden />;
  if (state === "failed") return <CircleAlert className="size-3.5" aria-hidden />;
  return <span className="text-[11px] font-semibold">{index + 1}</span>;
}

export function ProjectProvider({ children }: { children: ReactNode }) {
  const { id } = useParams<{ id: string }>();
  const pathname = usePathname();
  const { data, error, reload } = useResource<ProjectState>(`/api/movies/${id}`, {
    pollMs: 3000,
    pollWhile: (p) => p.active_jobs.length > 0 || ["producing", "rendering"].includes(p.status),
  });

  if (!data) {
    return error ? (
      <ErrorText error={error} />
    ) : (
      <div className="space-y-4">
        <Skeleton className="h-10 w-72" />
        <Skeleton className="h-14" />
        <Skeleton className="h-96" />
      </div>
    );
  }

  const base = `/projects/${id}`;
  return (
    <Ctx.Provider value={{ project: data, reload }}>
      <div className="mb-8">
        <div className="flex flex-wrap items-center gap-3">
          <Link href="/dashboard" className="text-sm text-mute hover:text-paper">Movies</Link>
          <span className="text-line">/</span>
          <span className="font-display text-xl text-paper" data-testid="project-title">{data.title}</span>
          <MovieStatusBadge status={data.status} kind={data.production_kind} />
        </div>
        <nav aria-label="Production pipeline" className="mt-5 overflow-x-auto">
          <ol className="flex min-w-max items-center gap-1 rounded-2xl border border-line bg-panel/70 p-1.5">
            {STEPS.map((s, i) => {
              const href = base + s.href;
              const active = s.href === "" ? pathname === base : pathname.startsWith(href);
              const state = data.steps[s.key];
              return (
                <li key={s.key} className="flex items-center">
                  <Link
                    href={href}
                    aria-current={active ? "step" : undefined}
                    className={clsx(
                      "flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm transition",
                      active ? "bg-white/10 text-paper" : "text-mute hover:text-paper",
                    )}
                  >
                    <span
                      className={clsx(
                        "flex size-5 items-center justify-center rounded-full border",
                        state === "done" && "border-ok/50 bg-ok/15 text-ok",
                        state === "review" && "border-gold/60 text-gold",
                        state === "active" && "border-gold/60 text-gold",
                        state === "failed" && "border-bad/60 text-bad",
                        state === "pending" && "border-line text-mute",
                      )}
                    >
                      <StepIcon state={state} index={i} />
                    </span>
                    {s.label}
                  </Link>
                  {i < STEPS.length - 1 && <span className="mx-0.5 h-px w-3 bg-line" aria-hidden />}
                </li>
              );
            })}
            {data.status === "completed" && (
              <li className="ml-1">
                <Link href={`${base}/theatre`} className={clsx("flex items-center gap-2 rounded-xl px-3.5 py-2 text-sm font-semibold", pathname.endsWith("/theatre") ? "bg-gold text-ink" : "text-gold hover:bg-gold/10")}>
                  ▶ Theatre
                </Link>
              </li>
            )}
          </ol>
        </nav>
      </div>
      {children}
    </Ctx.Provider>
  );
}

/** Shown on a stage page when an earlier stage must be completed first. */
export function Gate({ ok, children, message, href, cta }: { ok: boolean; children: ReactNode; message: string; href: string; cta: string }) {
  if (ok) return <>{children}</>;
  return (
    <div className="rounded-2xl border border-dashed border-line px-6 py-14 text-center">
      <p className="text-soft">{message}</p>
      <Link href={href} className="mt-4 inline-block rounded-full bg-gold px-5 py-2 text-sm font-semibold text-ink hover:bg-gold-2">
        {cta}
      </Link>
    </div>
  );
}
