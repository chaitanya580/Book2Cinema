"use client";

import clsx from "clsx";
import { useState } from "react";
import { Ban, CheckCircle2, Clapperboard, Coins, Play, RotateCcw } from "lucide-react";
import { useProject } from "@/components/project";
import { JobStatusBadge } from "@/components/status";
import { Badge, Button, Card, ErrorText, LinkButton, Notice, PageHeader, ProgressBar, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { credits, duration, JOB_LABEL, usd } from "@/lib/format";
import { useAction, useResource } from "@/lib/hooks";
import type { EstimateResponse, ProductionStatus } from "@/lib/types";

const STAGE_NAMES: Record<string, string> = { image: "Images", video: "Video", voice: "Voices", music: "Music", sfx: "Sound effects" };

function Estimate({ onStarted }: { onStarted: () => Promise<unknown> }) {
  const { project } = useProject();
  const { refresh: refreshUser } = useAuth();
  const { data, error, reload } = useResource<EstimateResponse>(`/api/movies/${project.id}/production/estimate`);
  const [accept, setAccept] = useState(false);
  const act = useAction();
  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-80" />;
  const e = data.estimate;
  const blocked = data.blockers.length > 0;

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_360px]">
      <Card className="overflow-hidden">
        <div className="border-b border-line px-6 py-4">
          <h2 className="font-display text-xl text-paper">Itemised estimate</h2>
          <p className="text-xs text-mute">Based on your approved storyboard · runtime ≈ {duration(e.runtime_sec)} including titles</p>
        </div>
        <div className="overflow-x-auto">
          <table className="w-full text-sm">
            <thead className="text-left text-[11px] uppercase tracking-wider text-mute">
              <tr className="border-b border-line">
                <th className="px-6 py-2 font-semibold">Scene</th>
                <th className="px-3 py-2 text-right font-semibold">Length</th>
                <th className="px-3 py-2 text-right font-semibold">Video</th>
                <th className="px-3 py-2 text-right font-semibold">Voice</th>
                <th className="px-3 py-2 text-right font-semibold">SFX</th>
                <th className="px-6 py-2 text-right font-semibold">Total</th>
              </tr>
            </thead>
            <tbody className="divide-y divide-line/60">
              {e.scenes.map((s) => (
                <tr key={s.scene_id}>
                  <td className="px-6 py-2.5 text-paper">{s.scene_number}. {s.title}</td>
                  <td className="px-3 py-2.5 text-right text-mute">{duration(s.duration_sec)}</td>
                  <td className="px-3 py-2.5 text-right text-soft">{s.video_cents}</td>
                  <td className="px-3 py-2.5 text-right text-soft">{s.voice_cents}</td>
                  <td className="px-3 py-2.5 text-right text-soft">{s.sfx_cents}</td>
                  <td className="px-6 py-2.5 text-right text-paper">{s.total_cents}</td>
                </tr>
              ))}
              <tr>
                <td className="px-6 py-2.5 text-paper">Score</td>
                <td colSpan={4} />
                <td className="px-6 py-2.5 text-right text-paper">{e.music_cents}</td>
              </tr>
              <tr>
                <td className="px-6 py-2.5 text-paper">Assembly &amp; verification</td>
                <td colSpan={4} />
                <td className="px-6 py-2.5 text-right text-paper">{e.assembly_cents}</td>
              </tr>
            </tbody>
            <tfoot>
              <tr className="border-t border-line bg-white/[0.02]">
                <td className="px-6 py-3 font-semibold text-paper" colSpan={5}>Estimated total</td>
                <td className="px-6 py-3 text-right font-display text-xl text-gold" data-testid="estimate-total">{credits(e.total_cents)}</td>
              </tr>
            </tfoot>
          </table>
        </div>
        <p className="px-6 py-3 text-xs text-mute">Amounts in credits (1 credit = US$0.01 · total {usd(e.total_cents)}). Estimates use provider list prices.</p>
      </Card>

      <aside className="space-y-4">
        {e.simulated_stages.length > 0 && (
          <Notice tone="warn" title="Demo mode for some stages">
            {e.simulated_stages.map((s) => STAGE_NAMES[s] ?? s).join(", ")} will use watermarked placeholder media
            (not AI-generated) because no provider key is configured. These stages cost 0 credits, and the finished
            movie will be labelled as a demo.
          </Notice>
        )}
        {blocked && (
          <Notice tone="bad" title="Not ready yet">
            <ul className="list-disc pl-4">{data.blockers.map((b) => <li key={b}>{b}</li>)}</ul>
          </Notice>
        )}
        <Card className="space-y-4 p-6">
          <div className="flex justify-between text-sm"><span className="text-mute">Your balance</span><span className="text-paper">{credits(data.balance_cents)}</span></div>
          <div className="flex justify-between text-sm"><span className="text-mute">Will be held now</span><span className="text-paper">{credits(e.total_cents)}</span></div>
          {!data.can_afford && <Notice tone="bad">You need {credits(e.total_cents - data.balance_cents)} more. Ask an administrator for credits.</Notice>}
          <label className="flex items-start gap-3 rounded-xl border border-line bg-night p-3 text-sm text-soft">
            <input type="checkbox" className="mt-1 accent-[#e3b257]" checked={accept} onChange={(ev) => setAccept(ev.target.checked)} disabled={blocked || !data.can_afford} />
            <span>I approve this estimate. Credits are held when production starts; anything unused is refunded automatically.</span>
          </label>
          <ErrorText error={act.error} />
          <Button
            className="w-full"
            busy={act.busy}
            disabled={!accept || blocked || !data.can_afford}
            onClick={() =>
              act.run(async () => {
                try {
                  await api(`/api/movies/${project.id}/production`, { body: { confirm_token: data.confirm_token, accept_cost: true } });
                } catch (err) {
                  await reload(); // the estimate may have changed: show the fresh one
                  setAccept(false);
                  throw err;
                }
                await refreshUser();
                await onStarted();
              })
            }
          >
            <Clapperboard className="size-4" aria-hidden /> Start production
          </Button>
        </Card>
      </aside>
    </div>
  );
}

function Progress({ st, onChange }: { st: ProductionStatus; onChange: () => Promise<unknown> }) {
  const { project } = useProject();
  const { refresh: refreshUser } = useAuth();
  const act = useAction();
  const m = st.movie;
  const live = ["producing", "rendering"].includes(m.status);

  return (
    <div className="grid gap-6 lg:grid-cols-[1fr_340px]">
      <div className="space-y-4">
        <Card className="p-6">
          <div className="flex items-end justify-between">
            <div>
              <p className="text-xs font-semibold uppercase tracking-wider text-mute">Run {st.run}</p>
              <p className="font-display text-5xl text-paper" data-testid="overall-progress">{st.overall_progress}%</p>
            </div>
            <Badge tone={m.status === "completed" ? "ok" : m.status === "failed" ? "bad" : m.status === "cancelled" ? "warn" : "gold"}>{m.status}</Badge>
          </div>
          <ProgressBar value={st.overall_progress} className="mt-4 h-2" />
          {m.status === "failed" && <Notice tone="bad" className="mt-4" title="Production failed">{m.error_message || "A step failed after several retries."} Unused credits were refunded. Retry to resume from where it stopped; finished scenes are reused, not regenerated.</Notice>}
          {m.status === "cancelled" && <Notice tone="warn" className="mt-4">Production was cancelled. Unused credits were refunded.</Notice>}
          {m.status === "completed" && st.render?.status === "verified" && (
            <Notice tone="ok" className="mt-4" title="Your movie is ready">
              The final file was verified ({duration(st.render.duration_sec)}, {st.render.width}×{st.render.height}).
            </Notice>
          )}
        </Card>
        <Card className="divide-y divide-line/60">
          {st.jobs.length === 0 && <p className="p-6 text-sm text-mute">Preparing the production plan…</p>}
          {st.jobs.map((j) => (
            <div key={j.id} className="flex items-center gap-4 px-6 py-3.5">
              <div className="min-w-0 flex-1">
                <p className="truncate text-sm text-paper">
                  {j.job_type === "produce_scene" ? `Scene ${j.scene_number}: ${j.scene_title}` : JOB_LABEL[j.job_type] ?? j.job_type}
                </p>
                <p className={clsx("truncate text-xs", j.status === "FAILED" ? "text-bad" : "text-mute")}>
                  {j.status === "FAILED" ? j.error_message : j.message || (j.status === "PENDING" ? "Waiting in queue" : "")}
                  {j.retry_count > 0 && j.status !== "FAILED" ? ` · retry ${j.retry_count}` : ""}
                </p>
                {j.status === "PROCESSING" && <ProgressBar value={j.progress} className="mt-2" />}
              </div>
              <JobStatusBadge status={j.status} />
            </div>
          ))}
        </Card>
      </div>
      <aside className="space-y-4">
        <Card className="space-y-3 p-6 text-sm">
          <h3 className="flex items-center gap-2 font-display text-lg text-paper"><Coins className="size-4 text-gold" aria-hidden />Cost</h3>
          <div className="flex justify-between"><span className="text-mute">Estimated</span><span className="text-paper">{credits(st.cost.estimated_cents)}</span></div>
          <div className="flex justify-between"><span className="text-mute">Spent so far</span><span className="text-paper">{credits(st.cost.actual_cents)}</span></div>
          {st.cost.simulated_calls > 0 && <p className="text-xs text-warn">{st.cost.simulated_calls} steps used demo placeholders (free).</p>}
        </Card>
        <ErrorText error={act.error} />
        {live && (
          <Button
            variant="danger"
            className="w-full"
            busy={act.busy}
            onClick={() =>
              window.confirm("Cancel production? Work in progress stops and unused credits are refunded.") &&
              act.run(async () => {
                await api(`/api/movies/${project.id}/production/cancel`, { method: "POST" });
                await refreshUser();
                await onChange();
              })
            }
          >
            <Ban className="size-4" aria-hidden /> Cancel production
          </Button>
        )}
        {(m.status === "failed" || m.status === "cancelled") && (
          <Button
            className="w-full"
            busy={act.busy}
            onClick={() =>
              act.run(async () => {
                await api(`/api/movies/${project.id}/production/retry`, { method: "POST" });
                await refreshUser();
                await onChange();
              })
            }
          >
            <RotateCcw className="size-4" aria-hidden /> Retry failed steps
          </Button>
        )}
        {m.status === "completed" && (
          <LinkButton href={`/projects/${project.id}/theatre`} className="w-full"><Play className="size-4" aria-hidden /> Watch in the theatre</LinkButton>
        )}
      </aside>
    </div>
  );
}

export default function ProductionPage() {
  const { project, reload: reloadProject } = useProject();
  const { refresh: refreshUser } = useAuth();
  const { data, error, reload } = useResource<ProductionStatus>(`/api/movies/${project.id}/production`, {
    pollMs: 2500,
    pollWhile: (s) => ["producing", "rendering"].includes(s.movie.status),
  });
  const [showEstimate, setShowEstimate] = useState(false);
  const refresh = async () => {
    const d = await reload();
    await reloadProject();
    if (d && !["producing", "rendering"].includes(d.movie.status)) await refreshUser();
    setShowEstimate(false);
  };

  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-96" />;
  const started = data.run > 0 && !!data.root;
  const canRestart = ["failed", "cancelled", "completed"].includes(data.movie.status) || project.status === "ready";

  return (
    <>
      <PageHeader
        eyebrow="Step 7 · Production"
        title={started && !showEstimate ? "Production" : "Approve the budget"}
        description={started && !showEstimate ? "Scenes are produced in parallel and assembled into a verified MP4." : "Review the cost before anything expensive runs. You can cancel at any time."}
        actions={
          started && canRestart && !["producing", "rendering"].includes(data.movie.status) && (
            <Button variant="ghost" onClick={() => setShowEstimate((v) => !v)}>
              {showEstimate ? "Back to last run" : <><CheckCircle2 className="size-4" aria-hidden /> New production run</>}
            </Button>
          )
        }
      />
      {started && !showEstimate ? <Progress st={data} onChange={refresh} /> : <Estimate onStarted={refresh} />}
    </>
  );
}
