"use client";

import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { BookOpen, Clapperboard, Film, Plus, Sparkles } from "lucide-react";
import { MovieStatusBadge } from "@/components/status";
import { Button, EmptyState, ErrorText, LinkButton, PageHeader, ProgressBar, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { JOB_LABEL, relativeTime, styleLabel } from "@/lib/format";
import { useAction, useResource } from "@/lib/hooks";
import type { Movie, MovieListItem } from "@/lib/types";

const FILTERS = [
  { id: "all", label: "All" },
  { id: "processing", label: "Processing" },
  { id: "completed", label: "Completed" },
  { id: "failed", label: "Failed" },
] as const;

function isBusy(m: MovieListItem) {
  return !!m.active_job || ["producing", "rendering"].includes(m.status);
}

export default function DashboardPage() {
  const [filter, setFilter] = useState<(typeof FILTERS)[number]["id"]>("all");
  const { data, error, loading } = useResource<MovieListItem[]>(`/api/movies?status=${filter}`, {
    pollMs: 4000,
    pollWhile: (d) => d.some(isBusy),
  });
  const router = useRouter();
  const demo = useAction();

  async function openDemo() {
    const r = await demo.run(() => api<{ movie: Movie }>("/api/demo/project", { method: "POST" }));
    if (r) router.push(`/projects/${r.movie.id}`);
  }

  return (
    <>
      <PageHeader
        eyebrow="Your studio"
        title="Movies"
        description="Every adaptation you are working on, from first upload to final cut."
        actions={
          <>
            <Button variant="secondary" onClick={openDemo} busy={demo.busy}>
              <Sparkles className="size-4" aria-hidden /> Demo project
            </Button>
            <LinkButton href="/new">
              <Plus className="size-4" aria-hidden /> New movie
            </LinkButton>
          </>
        }
      />
      <ErrorText error={demo.error} />

      <div className="mb-6 flex gap-1 rounded-full border border-line bg-panel/60 p-1 text-sm w-fit" role="tablist" aria-label="Filter movies">
        {FILTERS.map((f) => (
          <button
            key={f.id}
            role="tab"
            aria-selected={filter === f.id}
            onClick={() => setFilter(f.id)}
            className={clsx("rounded-full px-4 py-1.5 transition", filter === f.id ? "bg-gold text-ink font-semibold" : "text-mute hover:text-paper")}
          >
            {f.label}
          </button>
        ))}
      </div>

      <ErrorText error={error} />
      {loading && !data ? (
        <div className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {[0, 1, 2].map((i) => (
            <Skeleton key={i} className="h-72" />
          ))}
        </div>
      ) : data && data.length === 0 ? (
        filter === "all" ? (
          <EmptyState icon={<Clapperboard className="size-10" />} title="Your first premiere awaits">
            Upload a book you have the right to adapt, or open the bundled public-domain demo to try the whole pipeline.
            <div className="mt-6 flex justify-center gap-2">
              <LinkButton href="/new">Upload a book</LinkButton>
              <Button variant="secondary" onClick={openDemo} busy={demo.busy}>Open demo project</Button>
            </div>
          </EmptyState>
        ) : (
          <EmptyState icon={<Film className="size-10" />} title="Nothing here yet">No movies match this filter.</EmptyState>
        )
      ) : (
        <ul className="grid gap-5 sm:grid-cols-2 lg:grid-cols-3">
          {data?.map((m) => (
            <li key={m.id}>
              <Link
                href={m.status === "completed" ? `/projects/${m.id}/theatre` : `/projects/${m.id}`}
                className="group block overflow-hidden rounded-2xl border border-line bg-panel/80 transition hover:-translate-y-0.5 hover:border-gold/40"
              >
                <div className="relative aspect-video bg-gradient-to-br from-panel-2 to-ink">
                  {m.thumbnail_url ? (
                    // eslint-disable-next-line @next/next/no-img-element
                    <img src={m.thumbnail_url} alt="" className="size-full object-cover opacity-90 transition group-hover:opacity-100" />
                  ) : (
                    <div className="flex size-full items-center justify-center">
                      <BookOpen className="size-10 text-line" aria-hidden />
                    </div>
                  )}
                  <div className="absolute left-3 top-3 flex gap-1.5">
                    <MovieStatusBadge status={m.status} kind={m.production_kind} />
                    {m.book?.is_demo && <span className="rounded-full bg-black/60 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-soft">Sample story</span>}
                  </div>
                </div>
                <div className="p-5">
                  <h2 className="truncate font-display text-xl text-paper">{m.title}</h2>
                  <p className="mt-0.5 text-xs text-mute">
                    {styleLabel(m.settings.visual_style)} · {m.settings.aspect_ratio} · updated {relativeTime(m.updated_at)}
                  </p>
                  {m.active_job ? (
                    <div className="mt-4">
                      <p className="mb-1.5 text-xs text-soft">
                        {JOB_LABEL[m.active_job.job_type] ?? m.active_job.job_type}
                        {m.active_job.message ? ` · ${m.active_job.message}` : ""}
                      </p>
                      <ProgressBar value={m.active_job.progress} />
                    </div>
                  ) : m.status === "failed" || m.book?.status === "failed" ? (
                    <p className="mt-4 line-clamp-2 text-xs text-bad">{m.error_message || m.book?.error_message || "Something went wrong."}</p>
                  ) : null}
                </div>
              </Link>
            </li>
          ))}
        </ul>
      )}
    </>
  );
}
