import type { VisualStyle } from "./types";

export function credits(cents: number | null | undefined): string {
  const n = cents ?? 0;
  return `${n.toLocaleString("en-US")} credit${n === 1 ? "" : "s"}`;
}

export function usd(cents: number | null | undefined): string {
  return `$${((cents ?? 0) / 100).toFixed(2)}`;
}

export function duration(sec: number | null | undefined): string {
  const s = Math.max(0, Math.round(sec ?? 0));
  const m = Math.floor(s / 60);
  return `${m}:${String(s % 60).padStart(2, "0")}`;
}

export function bytes(n: number | null | undefined): string {
  const v = n ?? 0;
  if (v < 1024) return `${v} B`;
  if (v < 1024 * 1024) return `${(v / 1024).toFixed(1)} KB`;
  if (v < 1024 ** 3) return `${(v / 1024 / 1024).toFixed(1)} MB`;
  return `${(v / 1024 ** 3).toFixed(2)} GB`;
}

export function relativeTime(iso: string | null | undefined): string {
  if (!iso) return "";
  const diff = (Date.now() - new Date(iso).getTime()) / 1000;
  if (diff < 60) return "just now";
  if (diff < 3600) return `${Math.floor(diff / 60)} min ago`;
  if (diff < 86400) return `${Math.floor(diff / 3600)} h ago`;
  return new Date(iso).toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });
}

export const STYLES: { id: VisualStyle; label: string; blurb: string; gradient: string }[] = [
  { id: "cinematic_live_action", label: "Cinematic live-action", blurb: "Photoreal frames, anamorphic light, film grain.", gradient: "from-amber-900 via-stone-900 to-slate-950" },
  { id: "anime", label: "Anime", blurb: "Clean linework, painted skies, expressive faces.", gradient: "from-sky-800 via-indigo-900 to-fuchsia-950" },
  { id: "3d_animation", label: "3D animation", blurb: "Soft global illumination and stylised characters.", gradient: "from-orange-700 via-rose-900 to-violet-950" },
  { id: "illustrated_storybook", label: "Illustrated storybook", blurb: "Gouache textures and warm, hand-painted pages.", gradient: "from-yellow-800 via-amber-950 to-stone-950" },
  { id: "fantasy_cinema", label: "Fantasy cinema", blurb: "Epic vistas, volumetric light, mythic scale.", gradient: "from-emerald-800 via-teal-950 to-slate-950" },
  { id: "realistic_drama", label: "Realistic drama", blurb: "Naturalistic colour and intimate handheld framing.", gradient: "from-zinc-700 via-neutral-900 to-black" },
];

export function styleLabel(id: string | null | undefined): string {
  return STYLES.find((s) => s.id === id)?.label ?? (id || "");
}

export const STATUS_LABEL: Record<string, string> = {
  draft: "Draft",
  screenplay: "Screenplay",
  storyboard: "Storyboard",
  ready: "Ready to produce",
  producing: "In production",
  rendering: "Rendering",
  completed: "Completed",
  failed: "Failed",
  cancelled: "Cancelled",
};

export const JOB_LABEL: Record<string, string> = {
  extract_book: "Reading the book",
  analyze_story: "Analysing the story",
  generate_character_image: "Painting a character reference",
  generate_screenplay: "Writing the screenplay",
  generate_storyboard: "Drawing the storyboard",
  produce_movie: "Starting production",
  produce_scene: "Producing scene",
  generate_music: "Composing the score",
  assemble_movie: "Assembling the final cut",
};
