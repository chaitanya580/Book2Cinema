"use client";

import Link from "next/link";
import { useRouter } from "next/navigation";
import { useState } from "react";
import { ArrowRight, BookText, ShieldCheck, Trash2 } from "lucide-react";
import { JobProgress } from "@/components/job-progress";
import { STEPS, useProject } from "@/components/project";
import { Button, Card, ErrorText, LinkButton, Notice, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { bytes } from "@/lib/format";
import { useAction, useResource } from "@/lib/hooks";
import type { Book, ChapterInfo, Job } from "@/lib/types";

type BookDetail = Book & { chapters: ChapterInfo[]; jobs: Job[] };

export default function ProjectHubPage() {
  const { project } = useProject();
  const router = useRouter();
  const busy = project.active_jobs.some((j) => j.book_id === project.book_id && ["extract_book", "analyze_story"].includes(j.job_type));
  const { data: book } = useResource<BookDetail>(`/api/books/${project.book_id}`, { pollMs: 3000, pollWhile: (b) => b.jobs.some((j) => j.status === "PENDING" || j.status === "PROCESSING") });
  const [open, setOpen] = useState<number | null>(null);
  const del = useAction();
  const next = STEPS.find((s) => s.key !== "upload" && project.steps[s.key] !== "done");
  const failedJob = book?.jobs.find((j) => j.status === "FAILED");

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <div className="space-y-6">
        {project.active_jobs
          .filter((j) => ["extract_book", "analyze_story"].includes(j.job_type))
          .map((j) => (
            <JobProgress key={j.id} job={j} />
          ))}
        {project.book?.status === "failed" && (
          <Notice tone="bad" title="We could not read this book">
            {project.book.error_message || failedJob?.error_message || "The file could not be processed."} Try another
            copy of the file (for example an EPUB instead of a scanned PDF).
          </Notice>
        )}
        {!busy && failedJob && project.book?.status !== "failed" && <JobProgress job={failedJob} />}

        <Card className="p-6">
          <div className="flex items-center justify-between">
            <h2 className="flex items-center gap-2 font-display text-2xl text-paper">
              <BookText className="size-5 text-gold" aria-hidden /> Chapters
            </h2>
            {book && <span className="text-sm text-mute">{book.chapters.length} chapters · {(book.word_count ?? 0).toLocaleString()} words</span>}
          </div>
          {!book ? (
            <Skeleton className="mt-4 h-40" />
          ) : book.chapters.length === 0 ? (
            <p className="mt-4 text-sm text-mute">{busy ? "Reading the book…" : "No chapters were extracted."}</p>
          ) : (
            <ol className="mt-4 divide-y divide-line">
              {book.chapters.map((c) => (
                <li key={c.index}>
                  <button className="flex w-full items-center justify-between gap-4 py-3 text-left" onClick={() => setOpen(open === c.index ? null : c.index)} aria-expanded={open === c.index}>
                    <span className="text-paper">
                      <span className="mr-3 text-xs text-mute">{String(c.index + 1).padStart(2, "0")}</span>
                      {c.title}
                    </span>
                    <span className="shrink-0 text-xs text-mute">{c.word_count.toLocaleString()} words</span>
                  </button>
                  {open === c.index && (
                    <div className="pb-4 pl-8 text-sm leading-relaxed text-soft">
                      {c.summary ? <p><span className="text-xs uppercase tracking-wider text-gold">Summary · </span>{c.summary}</p> : null}
                      <p className="mt-2 whitespace-pre-line text-mute">{c.preview}…</p>
                    </div>
                  )}
                </li>
              ))}
            </ol>
          )}
        </Card>
      </div>

      <aside className="space-y-6">
        <Card className="p-6">
          <p className="text-xs font-semibold uppercase tracking-wider text-mute">Next step</p>
          {next ? (
            <>
              <p className="mt-2 font-display text-2xl text-paper">{next.label}</p>
              <LinkButton href={`/projects/${project.id}${next.href}`} className="mt-4 w-full">
                Continue <ArrowRight className="size-4" aria-hidden />
              </LinkButton>
            </>
          ) : (
            <LinkButton href={`/projects/${project.id}/theatre`} className="mt-4 w-full">Watch the movie</LinkButton>
          )}
        </Card>
        {project.book && (
          <Card className="space-y-3 p-6 text-sm">
            <p className="text-xs font-semibold uppercase tracking-wider text-mute">Source</p>
            <p className="text-paper">{project.book.original_filename}</p>
            <p className="text-mute">
              {project.book.file_format.toUpperCase()} · {bytes(project.book.file_size)}
              {project.book.author ? ` · ${project.book.author}` : ""}
            </p>
            {project.book.rights_declaration?.statement && (
              <p className="flex gap-2 rounded-xl border border-line bg-night p-3 text-xs text-soft">
                <ShieldCheck className="size-4 shrink-0 text-ok" aria-hidden />
                <span>
                  {project.book.rights_declaration.statement}
                  {project.book.rights_declaration.accepted_at && (
                    <span className="block text-mute">Declared {new Date(project.book.rights_declaration.accepted_at).toLocaleString()}</span>
                  )}
                </span>
              </p>
            )}
          </Card>
        )}
        <Card className="p-6">
          <p className="text-xs font-semibold uppercase tracking-wider text-mute">Danger zone</p>
          <p className="mt-2 text-sm text-mute">Deletes the book, its analysis, characters and every generated file.</p>
          <ErrorText error={del.error} />
          <Button
            variant="danger"
            className="mt-4 w-full"
            busy={del.busy}
            onClick={() => {
              if (!window.confirm(`Delete "${project.title}" and its book permanently?`)) return;
              del.run(async () => {
                await api(`/api/books/${project.book_id}`, { method: "DELETE" });
                router.replace("/dashboard");
              });
            }}
          >
            <Trash2 className="size-4" aria-hidden /> Delete project
          </Button>
        </Card>
        <p className="px-2 text-xs text-mute">
          Need help? <Link className="underline" href="/#faq">Read the FAQ</Link>.
        </p>
      </aside>
    </div>
  );
}
