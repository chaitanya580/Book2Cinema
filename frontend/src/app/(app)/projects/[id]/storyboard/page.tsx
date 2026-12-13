"use client";

import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { Check, CheckCheck, Clapperboard, Pencil, RefreshCw } from "lucide-react";
import { JobProgress } from "@/components/job-progress";
import { Gate, useProject } from "@/components/project";
import { AssetBadge } from "@/components/status";
import { Badge, Button, Card, ErrorText, Field, Input, LinkButton, PageHeader, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { duration } from "@/lib/format";
import { useAction, useResource, useSystemStatus } from "@/lib/hooks";
import type { Job, Scene, Shot, Storyboard } from "@/lib/types";

type SceneWithBoard = Scene & { storyboard: Storyboard | null };
type Resp = { screenplay_status?: string; scenes: SceneWithBoard[]; jobs: Job[] };

const active = (j: Job) => j.status === "PENDING" || j.status === "PROCESSING";

function ShotEditor({ sb, onDone }: { sb: Storyboard; onDone: () => Promise<unknown> }) {
  const [shots, setShots] = useState<Shot[]>(sb.shots.map((s) => ({ ...s })));
  const [lighting, setLighting] = useState(sb.lighting ?? "");
  const [composition, setComposition] = useState(sb.composition ?? "");
  const act = useAction();
  const upd = (i: number, k: keyof Shot, v: string) =>
    setShots((ss) => ss.map((s, j) => (j === i ? { ...s, [k]: k === "duration_sec" ? Number(v) : v } : s)));
  return (
    <div className="space-y-3">
      {shots.map((s, i) => (
        <div key={i} className="rounded-xl border border-line bg-night p-3">
          <p className="mb-2 text-xs font-semibold text-gold">Shot {s.shot_number}</p>
          <Textarea rows={2} aria-label="Shot description" value={s.description} onChange={(e) => upd(i, "description", e.target.value)} />
          <div className="mt-2 grid grid-cols-2 gap-2 sm:grid-cols-4">
            <Input aria-label="Camera angle" placeholder="Angle" value={s.camera_angle} onChange={(e) => upd(i, "camera_angle", e.target.value)} />
            <Input aria-label="Framing" placeholder="Framing" value={s.framing} onChange={(e) => upd(i, "framing", e.target.value)} />
            <Input aria-label="Camera movement" placeholder="Movement" value={s.camera_movement} onChange={(e) => upd(i, "camera_movement", e.target.value)} />
            <Input aria-label="Duration in seconds" type="number" min={1} max={20} value={s.duration_sec} onChange={(e) => upd(i, "duration_sec", e.target.value)} />
          </div>
        </div>
      ))}
      <Field label="Lighting"><Input value={lighting} onChange={(e) => setLighting(e.target.value)} /></Field>
      <Field label="Composition"><Input value={composition} onChange={(e) => setComposition(e.target.value)} /></Field>
      <ErrorText error={act.error} />
      <div className="flex justify-end gap-2">
        <Button variant="ghost" onClick={() => onDone()}>Cancel</Button>
        <Button busy={act.busy} onClick={() => act.run(async () => { await api(`/api/storyboards/${sb.id}`, { method: "PATCH", body: { shots, lighting, composition } }); await onDone(); })}>
          Save shots
        </Button>
      </div>
    </div>
  );
}

function SceneBoard({ s, job, maxRegen, onChange }: { s: SceneWithBoard; job?: Job; maxRegen: number; onChange: () => Promise<unknown> }) {
  const [editing, setEditing] = useState(false);
  const act = useAction();
  const sb = s.storyboard;
  const approved = sb?.status === "approved";
  const busy = !!job;
  return (
    <Card className={clsx("overflow-hidden", approved && "border-ok/30")}>
      <div className="grid lg:grid-cols-[minmax(0,1.1fr)_minmax(0,1fr)]">
        <div className="relative bg-night">
          {sb?.image?.url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={sb.image.url} alt={`Storyboard keyframe for scene ${s.scene_number}`} className={clsx("aspect-video w-full object-cover", busy && "opacity-40")} />
          ) : (
            <div className="flex aspect-video items-center justify-center"><Clapperboard className="size-10 text-line" aria-hidden /></div>
          )}
          {approved && (
            <div className="absolute right-3 bottom-3">
              <Badge tone="ok" className="bg-black/70"><Check className="size-3" aria-hidden /> approved</Badge>
            </div>
          )}
          {/* Demo frames carry their own burned-in "DEMO PLACEHOLDER · NOT AI-GENERATED" watermark. */}
          {busy && job && <div className="absolute inset-x-4 bottom-4"><JobProgress job={job} title="Drawing keyframe" /></div>}
        </div>
        <div className="flex flex-col p-5">
          <div className="flex items-start justify-between gap-2">
            <div>
              <h3 className="flex flex-wrap items-center gap-2 font-display text-xl text-paper">
                {s.title}
                <span data-testid="frame-badge"><AssetBadge asset={sb?.image} pending={busy && job?.status !== "FAILED"} failed={job?.status === "FAILED"} /></span>
              </h3>
              <p className="text-xs text-mute">Scene {s.scene_number} · {s.location} · {s.time_of_day} · {duration(s.duration_sec)}</p>
              {sb?.image?.references?.character_references && sb.image.references.character_references.length > 0 && (
                <p className="text-xs text-mute">
                  Character references: {sb.image.references.character_references.join(", ")}
                  {sb.image.references.references_prompt_only?.length ? ` (described only: ${sb.image.references.references_prompt_only.join(", ")})` : ""}
                </p>
              )}
            </div>
            {sb && !editing && <Button variant="ghost" onClick={() => setEditing(true)} aria-label={`Edit shots for scene ${s.scene_number}`}><Pencil className="size-4" /></Button>}
          </div>
          {sb ? (
            editing ? (
              <div className="mt-4"><ShotEditor sb={sb} onDone={async () => { setEditing(false); await onChange(); }} /></div>
            ) : (
              <>
                <ol className="mt-4 space-y-2 text-sm">
                  {sb.shots.map((shot) => (
                    <li key={shot.shot_number} className="flex gap-3">
                      <span className="mt-0.5 flex size-5 shrink-0 items-center justify-center rounded-full border border-line text-[10px] text-mute">{shot.shot_number}</span>
                      <span>
                        <span className="text-soft">{shot.description}</span>
                        <span className="block text-xs text-mute">{[shot.framing, shot.camera_angle, shot.camera_movement].filter(Boolean).join(" · ")} · {shot.duration_sec}s</span>
                      </span>
                    </li>
                  ))}
                </ol>
                {(sb.lighting || sb.composition) && (
                  <p className="mt-3 text-xs text-mute">{sb.lighting && <><span className="text-soft">Lighting:</span> {sb.lighting} </>}{sb.composition && <><span className="text-soft">Composition:</span> {sb.composition}</>}</p>
                )}
                <ErrorText error={act.error} />
                <div className="mt-auto flex flex-wrap items-center gap-2 pt-4">
                  <Button
                    variant="ghost"
                    busy={act.busy}
                    disabled={busy || s.regeneration_count >= maxRegen}
                    onClick={() => act.run(async () => { await api(`/api/scenes/${s.id}/storyboard/regenerate`, { method: "POST" }); await onChange(); })}
                    title={`${maxRegen - s.regeneration_count} regenerations left`}
                  >
                    <RefreshCw className="size-4" aria-hidden /> Regenerate
                  </Button>
                  <span className="text-xs text-mute">{Math.max(0, maxRegen - s.regeneration_count)} left</span>
                  {!approved && (
                    <Button className="ml-auto" busy={act.busy} disabled={busy} onClick={() => act.run(async () => { await api(`/api/scenes/${s.id}/storyboard/approve`, { method: "POST" }); await onChange(); })}>
                      <Check className="size-4" aria-hidden /> Approve
                    </Button>
                  )}
                </div>
              </>
            )
          ) : (
            <p className="mt-4 text-sm text-mute">{busy ? "Drawing…" : "Not storyboarded yet."}</p>
          )}
        </div>
      </div>
    </Card>
  );
}

export default function StoryboardPage() {
  const { project, reload: reloadProject } = useProject();
  const status = useSystemStatus();
  const { data, error, reload } = useResource<Resp>(`/api/movies/${project.id}/storyboard`, {
    pollMs: 2500,
    pollWhile: (r) => r.jobs.some(active),
  });
  const act = useAction();
  const refresh = async () => {
    await reload();
    await reloadProject();
  };
  const runningAll = data?.jobs.find((j) => active(j) && !j.scene_id);
  const generated = data?.scenes.filter((s) => s.storyboard).length ?? 0;
  const approvedCount = data?.scenes.filter((s) => s.storyboard?.status === "approved").length ?? 0;
  const allApproved = !!data && data.scenes.length > 0 && approvedCount === data.scenes.length;
  const failed = data?.jobs[0]?.status === "FAILED" ? data.jobs[0] : null;

  return (
    <Gate ok={project.steps.screenplay === "done"} message="Approve the screenplay before storyboarding." href={`/projects/${project.id}/screenplay`} cta="Go to the screenplay">
      <PageHeader
        eyebrow="Step 6 · Storyboard studio"
        title="Plan every shot"
        description="Keyframes and shot lists guide video generation. Nothing expensive runs until you approve every scene and confirm the cost."
        actions={
          data && (
            <>
              {generated === 0 ? (
                <Button busy={act.busy || !!runningAll} onClick={() => act.run(async () => { await api(`/api/movies/${project.id}/storyboard/generate`, { method: "POST" }); await refresh(); })}>
                  <Clapperboard className="size-4" aria-hidden /> Generate storyboard
                </Button>
              ) : allApproved ? (
                <LinkButton href={`/projects/${project.id}/production`}>Continue to production →</LinkButton>
              ) : (
                <Button busy={act.busy} disabled={generated < data.scenes.length || !!runningAll} onClick={() => act.run(async () => { await api(`/api/movies/${project.id}/storyboard/approve-all`, { method: "POST" }); await refresh(); })}>
                  <CheckCheck className="size-4" aria-hidden /> Approve all scenes
                </Button>
              )}
            </>
          )
        }
      />
      <div className="mb-6 space-y-4">
        <ErrorText error={error || act.error} />
        {runningAll && <JobProgress job={runningAll} />}
        {failed && <JobProgress job={failed} />}
        {data && generated > 0 && (
          <p className="text-sm text-mute">{approvedCount} of {data.scenes.length} scenes approved.</p>
        )}
      </div>
      {!data ? (
        <Skeleton className="h-96" />
      ) : (
        <div className="space-y-5">
          {data.scenes.map((s) => (
            <SceneBoard
              key={s.id}
              s={s}
              job={data.jobs.find((j) => active(j) && (j.scene_id === s.id || (!j.scene_id && !s.storyboard)))}
              maxRegen={status?.limits.max_regenerations_per_scene ?? 3}
              onChange={refresh}
            />
          ))}
          {allApproved && (
            <div className="text-center">
              <Link href={`/projects/${project.id}/production`} className="text-gold hover:underline">All scenes approved — review the production estimate →</Link>
            </div>
          )}
        </div>
      )}
    </Gate>
  );
}
