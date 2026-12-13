"use client";

import { Captions, Download, FlaskConical, ShieldCheck } from "lucide-react";
import { useProject } from "@/components/project";
import { MovieStatusBadge } from "@/components/status";
import { UsagePanel } from "@/components/usage-panel";
import { Badge, Card, ErrorText, LinkButton, Notice, Skeleton } from "@/components/ui";
import { bytes, duration, styleLabel, usd } from "@/lib/format";
import { useResource } from "@/lib/hooks";
import type { Theatre } from "@/lib/types";

const ASSET_LABEL: Record<string, string> = {
  character_image: "Character portraits",
  storyboard_image: "Storyboard keyframes",
  video_clip: "Video clips",
  voice: "Voice lines",
  narration: "Narration",
  music: "Score",
  sfx: "Sound effects",
  final_video: "Final cut",
  subtitle: "Subtitles",
  poster: "Poster",
  thumbnail: "Thumbnail",
};

export default function TheatrePage() {
  const { project } = useProject();
  const ready = project.status === "completed";
  const { data, error } = useResource<Theatre>(ready ? `/api/movies/${project.id}/theatre` : null);

  if (!ready) {
    return (
      <Notice title="Not showing yet">
        This movie has not finished production.{" "}
        <a className="underline" href={`/projects/${project.id}/production`}>See production status</a>.
      </Notice>
    );
  }
  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="aspect-video w-full" />;
  const r = data.render;
  const s = data.movie.settings;

  return (
    <div className="-mx-5 -mt-4">
      <div className="bg-black px-0 py-6 shadow-[0_40px_120px_-40px_rgb(227_178_87/0.25)] md:px-10">
        {r.video_url ? (
          <video
            key={r.id}
            controls
            playsInline
            preload="metadata"
            poster={r.poster_url ?? undefined}
            crossOrigin="anonymous"
            className="mx-auto max-h-[72vh] w-full rounded-lg bg-black"
            data-testid="theatre-video"
          >
            <source src={r.video_url} type="video/mp4" />
            {r.subtitles_url && s.subtitles !== "burned" && (
              <track kind="subtitles" src={r.subtitles_url} srcLang="en" label={s.language} default={s.subtitles === "soft"} />
            )}
            Your browser cannot play this video. Use the download button instead.
          </video>
        ) : (
          <Notice tone="bad">The video file is not available.</Notice>
        )}
      </div>

      <div className="mx-auto grid max-w-6xl gap-8 px-5 pt-10 lg:grid-cols-[1fr_340px]">
        <div>
          <div className="flex flex-wrap items-center gap-2">
            <MovieStatusBadge status={data.movie.status} kind={data.movie.production_kind} />
            {data.genre && <Badge tone="gold">{data.genre}</Badge>}
            <Badge>{styleLabel(s.visual_style)}</Badge>
            <Badge>{s.aspect_ratio}</Badge>
            <Badge>{duration(r.duration_sec)}</Badge>
            {r.includes_simulated && <Badge tone="demo"><FlaskConical className="size-3" aria-hidden /> Demo render</Badge>}
          </div>
          <h1 className="mt-4 font-display text-5xl font-semibold text-paper">{data.movie.title}</h1>
          <p className="mt-2 text-mute">
            Adapted from <span className="italic text-soft">{data.book.title}</span>
            {data.book.author ? ` by ${data.book.author}` : ""}
          </p>
          {data.logline && <p className="mt-6 max-w-2xl text-lg leading-relaxed text-soft">{data.logline}</p>}
          {r.includes_simulated && (
            <Notice tone="warn" className="mt-6" title="This is a demo-mode render">
              Some media in this film are watermarked placeholders produced without AI because the server has no API
              key for those stages. The breakdown on the right shows exactly which.
            </Notice>
          )}
          <div className="mt-8 flex flex-wrap gap-3">
            {r.download_url && (
              <a href={r.download_url} className="inline-flex items-center gap-2 rounded-full bg-gold px-5 py-2.5 text-sm font-semibold text-ink hover:bg-gold-2" data-testid="download-movie">
                <Download className="size-4" aria-hidden /> Download MP4 ({bytes(r.size_bytes)})
              </a>
            )}
            {r.subtitles_url && (
              <a href={r.subtitles_url} className="inline-flex items-center gap-2 rounded-full border border-line px-5 py-2.5 text-sm font-semibold text-paper hover:border-gold/50" download>
                <Captions className="size-4" aria-hidden /> Subtitles (.vtt)
              </a>
            )}
            <LinkButton href={`/projects/${project.id}/storyboard`} variant="ghost">Edit and re-produce</LinkButton>
          </div>
          <p className="mt-4 text-xs text-mute">Private: only you can watch this movie. Links expire after a short time.</p>
        </div>

        <aside className="space-y-4">
          <Card className="space-y-3 p-6 text-sm">
            <h2 className="font-display text-lg text-paper">Production credits</h2>
            <div className="flex justify-between gap-4"><span className="text-mute">Story analysis</span><span className="text-right text-paper">{data.production.analysis_provider}</span></div>
            <div className="flex justify-between gap-4"><span className="text-mute">Screenplay</span><span className="text-right text-paper">{data.production.screenplay_provider}</span></div>
            <div className="flex justify-between gap-4"><span className="text-mute">Scenes</span><span className="text-paper">{data.production.scenes}</span></div>
            <div className="flex justify-between gap-4"><span className="text-mute">Cost</span><span className="text-paper">{data.production.actual_cost_cents ?? 0} credits ({usd(data.production.actual_cost_cents)})</span></div>
          </Card>
          <Card className="p-6 text-sm">
            <h2 className="font-display text-lg text-paper">Generated media</h2>
            <ul className="mt-3 space-y-2.5">
              {Object.entries(data.production.assets)
                .filter(([k]) => !["final_video", "subtitle", "poster", "thumbnail"].includes(k))
                .map(([k, v]) => (
                  <li key={k}>
                    <div className="flex justify-between"><span className="text-soft">{ASSET_LABEL[k] ?? k}</span><span className="text-paper">{v.count}</span></div>
                    <p className="text-xs text-mute">
                      {v.providers.join(", ")}
                      {v.simulated > 0 && <span className="text-warn"> · {v.simulated === v.count ? "all" : v.simulated} demo placeholder{v.simulated === 1 ? "" : "s"}</span>}
                    </p>
                  </li>
                ))}
            </ul>
          </Card>
          <Card className="p-6 text-xs text-mute">
            <p className="flex items-center gap-2 text-sm text-paper"><ShieldCheck className="size-4 text-ok" aria-hidden /> Verified output</p>
            <p className="mt-2">
              Checked {r.verified_at ? new Date(r.verified_at).toLocaleString() : ""}: {r.width}×{r.height}, {duration(r.duration_sec)}, fully decoded without errors.
            </p>
            {r.sha256 && <p className="mt-2 break-all font-mono">sha256 {r.sha256.slice(0, 16)}…</p>}
          </Card>
          <UsagePanel movieId={project.id} />
        </aside>
      </div>
    </div>
  );
}
