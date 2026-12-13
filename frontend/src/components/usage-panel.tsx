"use client";

import { Activity, AlertTriangle } from "lucide-react";
import { Badge, Card, ErrorText, Skeleton } from "./ui";
import { credits, JOB_LABEL } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { UsageResponse } from "@/lib/types";

const ASSET_LABEL: Record<string, string> = {
  character_image: "Character portraits",
  storyboard_image: "Storyboard frames",
  video_clip: "Video clips",
  voice: "Voice lines",
  music: "Score",
  sfx: "Sound effects",
  final_video: "Final movie",
  subtitle: "Subtitles",
  poster: "Poster",
  thumbnail: "Thumbnail",
};

/** Per-project usage: what was generated, by which provider, what it cost and what failed. */
export function UsagePanel({ movieId, live = false }: { movieId: string; live?: boolean }) {
  const { data, error } = useResource<UsageResponse>(`/api/movies/${movieId}/usage`, {
    pollMs: 4000,
    pollWhile: (u) => live || u.active_jobs > 0,
  });
  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-48" />;
  const u = data;
  return (
    <div data-testid="usage-panel">
    <Card className="space-y-4 p-6 text-sm">
      <h3 className="flex items-center gap-2 font-display text-lg text-paper"><Activity className="size-4 text-gold" aria-hidden />Usage</h3>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-2">
        <dt className="text-mute">Scenes produced</dt>
        <dd className="text-right text-paper" data-testid="usage-scenes">{u.scenes.produced} / {u.scenes.total}</dd>
        <dt className="text-mute">API calls</dt>
        <dd className="text-right text-paper">{u.api_calls} <span className="text-mute">({u.real_api_calls} paid)</span></dd>
        <dt className="text-mute">Estimated cost</dt>
        <dd className="text-right text-paper">{u.cost.estimated_cents == null ? "—" : credits(u.cost.estimated_cents)}</dd>
        <dt className="text-mute">Actual cost</dt>
        <dd className="text-right text-paper">{credits(u.cost.actual_cents)}</dd>
        <dt className="text-mute">Credits held</dt>
        <dd className="text-right text-paper">{credits(u.credits.held)}</dd>
        <dt className="text-mute">Refunded</dt>
        <dd className="text-right text-paper">{credits(u.credits.refunded)}</dd>
        <dt className="text-mute">Consumed</dt>
        <dd className="text-right font-semibold text-gold" data-testid="usage-consumed">{credits(u.credits.consumed)}</dd>
        <dt className="text-mute">Failed generations</dt>
        <dd className={u.failures.failed_jobs ? "text-right text-bad" : "text-right text-paper"} data-testid="usage-failed">
          {u.failures.failed_jobs}{u.failures.retries ? <span className="text-mute"> · {u.failures.retries} retries</span> : null}
        </dd>
      </dl>

      {u.assets.length > 0 && (
        <div>
          <p className="mb-1.5 text-[11px] uppercase tracking-wider text-mute">Generated assets</p>
          <ul className="space-y-1">
            {u.assets.map((a) => (
              <li key={a.asset_type} className="flex items-center justify-between gap-2">
                <span className="text-soft">{ASSET_LABEL[a.asset_type] ?? a.asset_type}</span>
                <span className="flex gap-1">
                  {a.real > 0 && <Badge tone="ok">{a.real} AI</Badge>}
                  {a.demo > 0 && <Badge tone="demo">{a.demo} demo</Badge>}
                </span>
              </li>
            ))}
          </ul>
        </div>
      )}

      {u.api_usage.length > 0 && (
        <details className="rounded-xl border border-line bg-night p-3">
          <summary className="cursor-pointer text-xs text-soft">Calls by provider</summary>
          <table className="mt-2 w-full text-xs">
            <thead className="text-left text-mute">
              <tr><th className="py-1 font-medium">Provider · step</th><th className="py-1 text-right font-medium">Calls</th><th className="py-1 text-right font-medium">Credits</th></tr>
            </thead>
            <tbody>
              {u.api_usage.map((l) => (
                <tr key={`${l.provider}-${l.operation}`} className="border-t border-line/50">
                  <td className="py-1 text-soft">
                    {l.provider} · {l.operation.replaceAll("_", " ")}
                    {l.simulated_calls === l.calls && <span className="text-mute"> (demo)</span>}
                  </td>
                  <td className="py-1 text-right text-soft">{l.calls}</td>
                  <td className="py-1 text-right text-soft">{l.cost_cents}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </details>
      )}

      {u.failures.recent.length > 0 && (
        <div className="space-y-1.5">
          <p className="flex items-center gap-1.5 text-[11px] uppercase tracking-wider text-bad"><AlertTriangle className="size-3" aria-hidden />Failed steps</p>
          {u.failures.recent.slice(0, 4).map((j) => (
            <p key={j.id} className="text-xs text-soft">
              <span className="text-paper">{JOB_LABEL[j.job_type] ?? j.job_type}:</span> {j.error_message}
            </p>
          ))}
        </div>
      )}
    </Card>
    </div>
  );
}
