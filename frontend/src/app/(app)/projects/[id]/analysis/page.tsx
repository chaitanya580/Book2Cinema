"use client";

import { useState } from "react";
import { CheckCircle2, MapPin, RefreshCw, Save } from "lucide-react";
import { JobProgress } from "@/components/job-progress";
import { useProject } from "@/components/project";
import { SimulatedBadge } from "@/components/status";
import { Badge, Button, Card, ErrorText, Field, Input, Notice, PageHeader, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useResource } from "@/lib/hooks";
import type { Analysis, Book, Job, StoryAnalysisData } from "@/lib/types";

type Resp = { book: Book; analysis: Analysis | null; job: Job | null };
type Editable = Pick<StoryAnalysisData, "title" | "author" | "genre" | "logline" | "plot_summary" | "setting" | "tone" | "ending"> & { themes: string };

function toForm(d: StoryAnalysisData): Editable {
  return { title: d.title, author: d.author, genre: d.genre, logline: d.logline, plot_summary: d.plot_summary, setting: d.setting, tone: d.tone, ending: d.ending, themes: d.themes.join(", ") };
}

export default function AnalysisPage() {
  const { project, reload: reloadProject } = useProject();
  const { data, error, reload } = useResource<Resp>(`/api/books/${project.book_id}/analysis`, {
    pollMs: 3000,
    pollWhile: (r) => !!r.job && (r.job.status === "PENDING" || r.job.status === "PROCESSING"),
  });
  const [edits, setEdits] = useState<Editable | null>(null);
  const act = useAction();
  const a = data?.analysis;
  const form = edits ?? (a ? toForm(a.data) : null);
  const dirty = edits !== null;
  const setDirty = (v: false) => v === false && setEdits(null);

  const running = data?.job && (data.job.status === "PENDING" || data.job.status === "PROCESSING");
  const set = (k: keyof Editable) => (e: { target: { value: string } }) => {
    const v = e.target.value;
    setEdits((f) => (f ?? (a ? toForm(a.data) : null)) && { ...(f ?? toForm(a!.data)), [k]: v });
  };

  async function save(): Promise<Analysis | undefined> {
    if (!a || !form) return;
    const body = { ...form, themes: form.themes.split(",").map((t) => t.trim()).filter(Boolean) };
    const r = await api<Analysis>(`/api/analyses/${a.id}`, { method: "PATCH", body });
    setDirty(false);
    await reload();
    return r;
  }

  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-96" />;

  return (
    <>
      <PageHeader
        eyebrow="Step 2 · Story analysis"
        title="What the story is about"
        description="Check and correct the analysis. Every later step (cast, screenplay and storyboard) is built from it."
        actions={
          a && (
            <>
              <Button
                variant="ghost"
                busy={act.busy}
                disabled={!!running}
                onClick={() => {
                  if (!window.confirm("Re-run the analysis from the book text? Your edits to this version will be kept in history, but the new version replaces it.")) return;
                  act.run(async () => {
                    await api(`/api/books/${project.book_id}/reanalyze`, { method: "POST" });
                    setDirty(false);
                    await reload();
                  });
                }}
              >
                <RefreshCw className="size-4" aria-hidden /> Re-analyse
              </Button>
              <Button variant="secondary" disabled={!dirty} busy={act.busy} onClick={() => act.run(save)}>
                <Save className="size-4" aria-hidden /> Save
              </Button>
              <Button
                busy={act.busy}
                disabled={a.status === "approved" && !dirty}
                onClick={() =>
                  act.run(async () => {
                    if (dirty) await save();
                    await api(`/api/analyses/${a.id}/approve`, { method: "POST" });
                    await reload();
                    await reloadProject();
                  })
                }
              >
                <CheckCircle2 className="size-4" aria-hidden /> {a.status === "approved" && !dirty ? "Approved" : "Approve analysis"}
              </Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        <ErrorText error={act.error} />
        {data.job && running && <JobProgress job={data.job} />}
        {data.job?.status === "FAILED" && !a && <JobProgress job={data.job} />}
      </div>

      {!a || !form ? (
        !running && <Notice>The analysis will appear here once the book has been read.</Notice>
      ) : (
        <div className="mt-6 grid gap-6 lg:grid-cols-[1fr_360px]">
          <Card className="space-y-5 p-6">
            <div className="flex flex-wrap items-center gap-2">
              <Badge tone={a.status === "approved" ? "ok" : "gold"}>{a.status === "approved" ? "Approved" : "Needs review"}</Badge>
              <Badge>v{a.version}</Badge>
              <Badge>{a.provider}</Badge>
              <SimulatedBadge simulated={a.is_simulated} what="Non-AI analysis" />
            </div>
            {a.is_simulated && (
              <Notice tone="warn" title="Heuristic analysis">
                No language model is configured, so this was produced by simple text heuristics (or curated for the
                sample story), not by AI. Review it carefully. Add ANTHROPIC_API_KEY on the server for full AI analysis.
              </Notice>
            )}
            <div className="grid gap-4 sm:grid-cols-2">
              <Field label="Title"><Input value={form.title} onChange={set("title")} /></Field>
              <Field label="Author"><Input value={form.author} onChange={set("author")} /></Field>
              <Field label="Genre"><Input value={form.genre} onChange={set("genre")} /></Field>
              <Field label="Tone"><Input value={form.tone} onChange={set("tone")} /></Field>
            </div>
            <Field label="Logline"><Textarea rows={2} value={form.logline} onChange={set("logline")} /></Field>
            <Field label="Plot summary"><Textarea rows={7} value={form.plot_summary} onChange={set("plot_summary")} /></Field>
            <Field label="Setting"><Textarea rows={2} value={form.setting} onChange={set("setting")} /></Field>
            <Field label="Themes" hint="Comma separated"><Input value={form.themes} onChange={set("themes")} /></Field>
            <Field label="Ending"><Textarea rows={3} value={form.ending} onChange={set("ending")} /></Field>
          </Card>

          <aside className="space-y-6">
            <Card className="p-6">
              <h3 className="font-display text-lg text-paper">Characters found</h3>
              <ul className="mt-3 space-y-2 text-sm">
                {a.data.characters.map((c) => (
                  <li key={c.name} className="flex items-center justify-between gap-2">
                    <span className="text-paper">{c.name}</span>
                    <span className="text-xs text-mute">{c.importance}</span>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="p-6">
              <h3 className="font-display text-lg text-paper">Locations</h3>
              <ul className="mt-3 space-y-3 text-sm">
                {a.data.locations.map((l) => (
                  <li key={l.name}>
                    <p className="flex items-center gap-1.5 text-paper"><MapPin className="size-3.5 text-gold" aria-hidden />{l.name}</p>
                    <p className="text-xs text-mute">{l.description}</p>
                  </li>
                ))}
              </ul>
            </Card>
            <Card className="p-6">
              <h3 className="font-display text-lg text-paper">Timeline</h3>
              <ol className="mt-3 space-y-3 border-l border-line pl-4 text-sm">
                {a.data.timeline.map((t) => (
                  <li key={t.order} className="relative">
                    <span className="absolute -left-[21px] top-1.5 size-2 rounded-full bg-gold" />
                    <p className="text-soft">{t.event}</p>
                    <p className="text-xs text-mute">Chapter {t.chapter_index + 1}{t.importance >= 4 ? " · key event" : ""}</p>
                  </li>
                ))}
              </ol>
            </Card>
            {a.data.key_dialogue.length > 0 && (
              <Card className="p-6">
                <h3 className="font-display text-lg text-paper">Key dialogue</h3>
                <ul className="mt-3 space-y-3 text-sm">
                  {a.data.key_dialogue.slice(0, 6).map((d, i) => (
                    <li key={i}>
                      <p className="italic text-soft">“{d.line}”</p>
                      <p className="text-xs text-mute">— {d.character}</p>
                    </li>
                  ))}
                </ul>
              </Card>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
