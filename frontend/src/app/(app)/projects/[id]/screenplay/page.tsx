"use client";

import { useState } from "react";
import { AlertTriangle, BookMarked, CheckCircle2, Clock, Pencil, PenLine, Plus, RefreshCw, Trash2 } from "lucide-react";
import Link from "next/link";
import { JobProgress } from "@/components/job-progress";
import { useProject } from "@/components/project";
import { SimulatedBadge } from "@/components/status";
import { Badge, Button, Card, ErrorText, Field, Input, Notice, PageHeader, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { duration } from "@/lib/format";
import { useAction, useResource } from "@/lib/hooks";
import type { DialogueLine, Job, Scene, Screenplay } from "@/lib/types";

type Resp = { screenplay: Screenplay | null; job: Job | null };

function SceneEditor({ scene, onDone }: { scene: Scene; onDone: () => Promise<unknown> }) {
  const [d, setD] = useState({
    title: scene.title,
    location: scene.location,
    time_of_day: scene.time_of_day,
    description: scene.description,
    visual_description: scene.visual_description ?? "",
    camera_direction: scene.camera_direction ?? "",
    narration: scene.narration ?? "",
    audio_instructions: scene.audio_instructions ?? "",
    duration_sec: scene.duration_sec,
    characters: scene.characters.join(", "),
  });
  const [lines, setLines] = useState<DialogueLine[]>(scene.dialogue.map((l) => ({ character: l.character, line: l.line, direction: l.direction ?? "" })));
  const act = useAction();
  const s = (k: keyof typeof d) => (e: { target: { value: string } }) => setD((p) => ({ ...p, [k]: e.target.value }));

  return (
    <div className="mt-4 space-y-4">
      <div className="grid gap-3 sm:grid-cols-3">
        <Field label="Title"><Input value={d.title} onChange={s("title")} /></Field>
        <Field label="Location"><Input value={d.location} onChange={s("location")} /></Field>
        <Field label="Time of day"><Input value={d.time_of_day} onChange={s("time_of_day")} /></Field>
      </div>
      <div className="grid gap-3 sm:grid-cols-[1fr_140px]">
        <Field label="Characters in scene" hint="Comma separated"><Input value={d.characters} onChange={s("characters")} /></Field>
        <Field label="Duration (s)"><Input type="number" min={4} max={60} value={d.duration_sec} onChange={s("duration_sec")} /></Field>
      </div>
      <Field label="Action"><Textarea rows={3} value={d.description} onChange={s("description")} /></Field>
      <Field label="Visual description"><Textarea rows={2} value={d.visual_description} onChange={s("visual_description")} /></Field>
      <Field label="Camera direction"><Textarea rows={2} value={d.camera_direction} onChange={s("camera_direction")} /></Field>
      <Field label="Narration"><Textarea rows={2} value={d.narration} onChange={s("narration")} /></Field>
      <div>
        <p className="mb-1.5 text-xs font-semibold uppercase tracking-wider text-mute">Dialogue</p>
        <div className="space-y-2">
          {lines.map((l, i) => (
            <div key={i} className="grid gap-2 sm:grid-cols-[160px_1fr_auto]">
              <Input aria-label="Character" value={l.character} onChange={(e) => setLines((ls) => ls.map((x, j) => (j === i ? { ...x, character: e.target.value } : x)))} />
              <Input aria-label="Line" value={l.line} onChange={(e) => setLines((ls) => ls.map((x, j) => (j === i ? { ...x, line: e.target.value } : x)))} />
              <Button variant="ghost" aria-label="Remove line" onClick={() => setLines((ls) => ls.filter((_, j) => j !== i))}><Trash2 className="size-4" /></Button>
            </div>
          ))}
          {lines.length < 12 && (
            <Button variant="ghost" onClick={() => setLines((ls) => [...ls, { character: scene.characters[0] ?? "", line: "", direction: "" }])}>
              <Plus className="size-4" aria-hidden /> Add line
            </Button>
          )}
        </div>
      </div>
      <Field label="Sound & music notes"><Input value={d.audio_instructions} onChange={s("audio_instructions")} /></Field>
      <ErrorText error={act.error} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={() => onDone()}>Cancel</Button>
        <Button
          busy={act.busy}
          onClick={() =>
            act.run(async () => {
              await api(`/api/scenes/${scene.id}`, {
                method: "PATCH",
                body: {
                  ...d,
                  duration_sec: Number(d.duration_sec),
                  characters: d.characters.split(",").map((c) => c.trim()).filter(Boolean),
                  dialogue: lines.filter((l) => l.character.trim() && l.line.trim()),
                },
              });
              await onDone();
            })
          }
        >
          Save scene
        </Button>
      </div>
    </div>
  );
}

function SceneCard({ scene, onChange }: { scene: Scene; onChange: () => Promise<unknown> }) {
  const [editing, setEditing] = useState(false);
  const warn = scene.continuity?.status === "warning" && scene.continuity.issues.length > 0;
  return (
    <Card className="p-6" >
      <div className="flex flex-wrap items-start justify-between gap-3">
        <div>
          <p className="text-xs font-semibold uppercase tracking-[0.18em] text-gold">Scene {scene.scene_number}</p>
          <h3 className="mt-1 font-display text-2xl text-paper">{scene.title}</h3>
          <p className="mt-1 font-mono text-xs uppercase tracking-wide text-mute">
            {scene.location} — {scene.time_of_day}
          </p>
        </div>
        <div className="flex items-center gap-2">
          <Badge><Clock className="size-3" aria-hidden />{duration(scene.duration_sec)}</Badge>
          <Badge title="Chapters this scene adapts"><BookMarked className="size-3" aria-hidden />ch. {scene.source_chapters.map((c) => c + 1).join(", ") || "—"}</Badge>
          {!editing && <Button variant="ghost" onClick={() => setEditing(true)} aria-label={`Edit scene ${scene.scene_number}`}><Pencil className="size-4" /></Button>}
        </div>
      </div>
      {editing ? (
        <SceneEditor scene={scene} onDone={async () => { setEditing(false); await onChange(); }} />
      ) : (
        <div className="mt-4 space-y-4 text-sm leading-relaxed">
          <p className="text-soft">{scene.description}</p>
          {scene.narration && (
            <p className="border-l-2 border-gold/50 pl-4 italic text-soft"><span className="not-italic text-[11px] font-semibold uppercase tracking-wider text-gold">Narrator · </span>{scene.narration}</p>
          )}
          {scene.dialogue.length > 0 && (
            <div className="space-y-2 rounded-xl bg-night p-4 font-mono text-[13px]">
              {scene.dialogue.map((l, i) => (
                <p key={i}>
                  <span className="font-semibold uppercase text-paper">{l.character}</span>
                  {l.direction ? <span className="text-mute"> ({l.direction})</span> : null}
                  <span className="block pl-6 text-soft">{l.line}</span>
                </p>
              ))}
            </div>
          )}
          {(scene.camera_direction || scene.visual_description) && (
            <p className="text-xs text-mute"><span className="font-semibold text-soft">Camera: </span>{scene.camera_direction} {scene.visual_description}</p>
          )}
          {warn && (
            <Notice tone="warn" title="Continuity check">
              <ul className="list-disc pl-4">{scene.continuity!.issues.map((x, i) => <li key={i}>{x}</li>)}</ul>
            </Notice>
          )}
        </div>
      )}
    </Card>
  );
}

export default function ScreenplayPage() {
  const { project, reload: reloadProject } = useProject();
  const { data, error, reload } = useResource<Resp>(`/api/movies/${project.id}/screenplay`, {
    pollMs: 2500,
    pollWhile: (r) => !!r.job && (r.job.status === "PENDING" || r.job.status === "PROCESSING"),
  });
  const act = useAction();
  const sp = data?.screenplay;
  const running = data?.job && (data.job.status === "PENDING" || data.job.status === "PROCESSING");
  const locked = ["producing", "rendering"].includes(project.status);

  const blockers = [
    project.steps.analysis !== "done" && { text: "Approve the story analysis", href: "analysis" },
    project.characters.main_unapproved.length > 0 && { text: `Approve the main characters (${project.characters.main_unapproved.join(", ")})`, href: "characters" },
    !project.settings.customized && { text: "Save your movie customization", href: "customize" },
  ].filter(Boolean) as { text: string; href: string }[];

  const generate = () =>
    act.run(async () => {
      await api(`/api/movies/${project.id}/screenplay/generate`, { method: "POST" });
      await reload();
      await reloadProject();
    });

  return (
    <>
      <PageHeader
        eyebrow="Step 5 · Screenplay"
        title={sp ? "Review the screenplay" : "Write the screenplay"}
        description="Each scene names the chapters it adapts. Edit anything, then approve to unlock the storyboard."
        actions={
          sp && !locked && (
            <>
              <Button
                variant="ghost"
                disabled={!!running || blockers.length > 0}
                busy={act.busy}
                onClick={() => window.confirm("Write a new screenplay version? The current one and its storyboard will be replaced.") && generate()}
              >
                <RefreshCw className="size-4" aria-hidden /> Rewrite
              </Button>
              <Button
                busy={act.busy}
                disabled={sp.status === "approved" || !!running}
                onClick={() =>
                  act.run(async () => {
                    await api(`/api/movies/${project.id}/screenplay/approve`, { method: "POST" });
                    await reload();
                    await reloadProject();
                  })
                }
              >
                <CheckCircle2 className="size-4" aria-hidden /> {sp.status === "approved" ? "Approved" : "Approve screenplay"}
              </Button>
            </>
          )
        }
      />
      <div className="space-y-4">
        <ErrorText error={error || act.error} />
        {running && data?.job && <JobProgress job={data.job} />}
        {data?.job?.status === "FAILED" && <JobProgress job={data.job} />}
      </div>

      {!data ? (
        <Skeleton className="h-96" />
      ) : !sp ? (
        !running && (
          <Card className="mx-auto mt-4 max-w-xl p-8 text-center">
            <PenLine className="mx-auto size-10 text-gold" aria-hidden />
            <p className="mt-4 font-display text-2xl text-paper">Ready for the writers&apos; room?</p>
            {blockers.length > 0 ? (
              <ul className="mt-4 space-y-2 text-left text-sm">
                {blockers.map((b) => (
                  <li key={b.href} className="flex items-center gap-2 text-warn">
                    <AlertTriangle className="size-4" aria-hidden />
                    <Link href={`/projects/${project.id}/${b.href}`} className="underline">{b.text}</Link>
                  </li>
                ))}
              </ul>
            ) : (
              <p className="mt-2 text-sm text-mute">The screenplay is written from the approved analysis, the character bible and your customization.</p>
            )}
            <Button className="mt-6" busy={act.busy} disabled={blockers.length > 0} onClick={generate}>Write screenplay</Button>
          </Card>
        )
      ) : (
        <div className="mt-2 grid gap-6 lg:grid-cols-[1fr_320px]">
          <div className="space-y-4">
            {sp.scenes.map((s) => <SceneCard key={s.id} scene={s} onChange={async () => { await reload(); await reloadProject(); }} />)}
          </div>
          <aside className="space-y-4 lg:sticky lg:top-24 lg:self-start">
            <Card className="space-y-3 p-6 text-sm">
              <div className="flex flex-wrap gap-2">
                <Badge tone={sp.status === "approved" ? "ok" : "gold"}>{sp.status === "approved" ? "Approved" : "Draft"}</Badge>
                <Badge>v{sp.version}</Badge>
                <SimulatedBadge simulated={sp.is_simulated} what="Not AI-written" />
              </div>
              {sp.logline && <p className="font-display text-lg leading-snug text-paper">{sp.logline}</p>}
              <div className="flex justify-between text-mute"><span>Scenes</span><span className="text-paper">{sp.scenes.length}</span></div>
              <div className="flex justify-between text-mute"><span>Runtime</span><span className="text-paper">{duration(sp.runtime_sec)}</span></div>
              <div className="flex justify-between text-mute"><span>Written by</span><span className="text-right text-paper">{sp.provider}</span></div>
              {sp.adaptation_notes && <p className="border-t border-line pt-3 text-xs text-mute">{sp.adaptation_notes}</p>}
            </Card>
            {sp.is_simulated && (
              <Notice tone="warn">No language model is configured. This screenplay was curated for the sample story or assembled by heuristics, not written by AI.</Notice>
            )}
          </aside>
        </div>
      )}
    </>
  );
}
