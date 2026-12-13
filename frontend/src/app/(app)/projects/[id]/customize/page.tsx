"use client";

import clsx from "clsx";
import Link from "next/link";
import { useState } from "react";
import { Check } from "lucide-react";
import { useProject } from "@/components/project";
import { VoiceSelect } from "@/components/voice-select";
import { Button, Card, ErrorText, Field, Input, Notice, PageHeader, Select, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { duration, STYLES } from "@/lib/format";
import { useAction } from "@/lib/hooks";
import type { MovieSettings } from "@/lib/types";

const MODES = [
  { id: "faithful", label: "Faithful", text: "Follows the book's events and dialogue as closely as runtime allows." },
  { id: "condensed", label: "Condensed", text: "Keeps the essential arc; merges or drops minor scenes and characters." },
  { id: "cinematic", label: "Cinematic", text: "Free to restructure, add visual moments and dramatise for the screen." },
] as const;

const LANGUAGES = ["English", "Spanish", "French", "German", "Italian", "Portuguese", "Hindi", "Japanese"];

function Segmented<T extends string>({ value, options, onChange, name }: { value: T; options: { id: T; label: string }[]; onChange: (v: T) => void; name: string }) {
  return (
    <div className="flex flex-wrap gap-1 rounded-xl border border-line bg-night p-1" role="radiogroup" aria-label={name}>
      {options.map((o) => (
        <button
          type="button"
          key={o.id}
          role="radio"
          aria-checked={value === o.id}
          onClick={() => onChange(o.id)}
          className={clsx("flex-1 rounded-lg px-3 py-1.5 text-sm transition", value === o.id ? "bg-white/10 font-semibold text-paper" : "text-mute hover:text-paper")}
        >
          {o.label}
        </button>
      ))}
    </div>
  );
}

export default function CustomizePage() {
  const { project, reload } = useProject();
  const locked = ["producing", "rendering"].includes(project.status);
  const [title, setTitle] = useState(project.title);
  const [s, setS] = useState<MovieSettings>(project.settings);
  const [saved, setSaved] = useState(false);
  const act = useAction();
  const set = <K extends keyof MovieSettings>(k: K, v: MovieSettings[K]) => {
    setS((p) => ({ ...p, [k]: v }));
    setSaved(false);
  };

  async function save() {
    const { visual_style, adaptation_mode, language, aspect_ratio, narration, dialogue, subtitles, preferred_ending, target_runtime_sec, narrator_voice } = s;
    await api(`/api/movies/${project.id}`, {
      method: "PATCH",
      body: { title: title.trim(), settings: { visual_style, adaptation_mode, language, aspect_ratio, narration, dialogue, subtitles, preferred_ending, target_runtime_sec, narrator_voice: narrator_voice ?? "" } },
    });
    await reload();
    setSaved(true);
  }

  return (
    <>
      <PageHeader eyebrow="Step 4 · Customization studio" title="Direct your adaptation" description="These choices shape the screenplay, the storyboard and the final render." />
      {locked && <Notice tone="warn" className="mb-6">Settings are locked while the movie is in production.</Notice>}
      {project.screenplay && !locked && (
        <Notice className="mb-6">A screenplay already exists. Changes to style, mode or runtime apply when you regenerate the screenplay or storyboard.</Notice>
      )}
      <fieldset disabled={locked} className="grid gap-6 lg:grid-cols-[1fr_360px]">
        <div className="space-y-6">
          <Card className="p-6">
            <h2 className="font-display text-xl text-paper">Visual style</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-2 xl:grid-cols-3">
              {STYLES.map((st) => (
                <button
                  type="button"
                  key={st.id}
                  onClick={() => set("visual_style", st.id)}
                  aria-pressed={s.visual_style === st.id}
                  className={clsx(
                    "relative overflow-hidden rounded-xl border-2 bg-gradient-to-br p-4 text-left transition",
                    st.gradient,
                    s.visual_style === st.id ? "border-gold" : "border-transparent opacity-75 hover:opacity-100",
                  )}
                >
                  {s.visual_style === st.id && <Check className="absolute right-3 top-3 size-4 text-gold" aria-hidden />}
                  <p className="font-display text-lg text-paper">{st.label}</p>
                  <p className="mt-6 text-xs text-paper/70">{st.blurb}</p>
                </button>
              ))}
            </div>
          </Card>

          <Card className="p-6">
            <h2 className="font-display text-xl text-paper">Adaptation mode</h2>
            <div className="mt-4 grid gap-3 sm:grid-cols-3">
              {MODES.map((m) => (
                <button
                  type="button"
                  key={m.id}
                  onClick={() => set("adaptation_mode", m.id)}
                  aria-pressed={s.adaptation_mode === m.id}
                  className={clsx("rounded-xl border p-4 text-left transition", s.adaptation_mode === m.id ? "border-gold/60 bg-gold/5" : "border-line hover:bg-white/[0.02]")}
                >
                  <p className="font-semibold text-paper">{m.label}</p>
                  <p className="mt-1 text-xs text-mute">{m.text}</p>
                </button>
              ))}
            </div>
          </Card>

          <Card className="grid gap-5 p-6 sm:grid-cols-2">
            <div className="sm:col-span-2"><Field label="Movie title"><Input value={title} maxLength={120} onChange={(e) => { setTitle(e.target.value); setSaved(false); }} /></Field></div>
            <Field label="Language">
              <Select value={s.language} onChange={(e) => set("language", e.target.value)}>
                {LANGUAGES.map((l) => <option key={l}>{l}</option>)}
              </Select>
            </Field>
            <Field label={`Target runtime · ${duration(s.target_runtime_sec)}`} hint="Book2Cinema produces 1–10 minute films; 3–5 minutes works best.">
              <input type="range" min={60} max={600} step={10} value={s.target_runtime_sec} onChange={(e) => set("target_runtime_sec", Number(e.target.value))} className="mt-3 w-full accent-[#e3b257]" />
            </Field>
            <Field label="Aspect ratio">
              <Segmented name="Aspect ratio" value={s.aspect_ratio} onChange={(v) => set("aspect_ratio", v)} options={(["16:9", "2.39:1", "4:3", "1:1", "9:16"] as const).map((id) => ({ id, label: id }))} />
            </Field>
            <Field label="Narration">
              <Segmented name="Narration" value={s.narration} onChange={(v) => set("narration", v)} options={[{ id: "none", label: "None" }, { id: "minimal", label: "Minimal" }, { id: "balanced", label: "Balanced" }, { id: "rich", label: "Rich" }]} />
            </Field>
            <Field label="Narrator voice" hint="Character voices are chosen in the character studio.">
              <VoiceSelect value={s.narrator_voice ?? ""} onChange={(v) => set("narrator_voice", v)} emptyLabel="Default narrator" />
            </Field>
            <Field label="Dialogue">
              <Segmented name="Dialogue" value={s.dialogue} onChange={(v) => set("dialogue", v)} options={[{ id: "book", label: "From the book" }, { id: "adapted", label: "Adapted" }, { id: "none", label: "None" }]} />
            </Field>
            <Field label="Subtitles">
              <Segmented name="Subtitles" value={s.subtitles} onChange={(v) => set("subtitles", v)} options={[{ id: "burned", label: "Burned in" }, { id: "soft", label: "Toggleable" }, { id: "off", label: "Off" }]} />
            </Field>
            <div className="sm:col-span-2">
              <Field label="Preferred ending" hint="Optional. Leave empty to keep the book's ending. Used in “cinematic” mode or when the book's ending is open.">
                <Textarea rows={2} maxLength={500} value={s.preferred_ending} onChange={(e) => set("preferred_ending", e.target.value)} />
              </Field>
            </div>
          </Card>
        </div>

        <aside className="lg:sticky lg:top-24 lg:self-start">
          <Card className="space-y-4 p-6">
            <h2 className="font-display text-xl text-paper">Summary</h2>
            <dl className="space-y-2 text-sm">
              {[
                ["Style", STYLES.find((x) => x.id === s.visual_style)?.label],
                ["Mode", s.adaptation_mode],
                ["Runtime", `≈ ${duration(s.target_runtime_sec)}`],
                ["Format", s.aspect_ratio],
                ["Language", s.language],
                ["Narration", s.narration],
                ["Subtitles", s.subtitles],
              ].map(([k, v]) => (
                <div key={k} className="flex justify-between gap-4"><dt className="text-mute">{k}</dt><dd className="capitalize text-paper">{v}</dd></div>
              ))}
            </dl>
            <ErrorText error={act.error} />
            {saved && <Notice tone="ok">Saved.</Notice>}
            <Button className="w-full" busy={act.busy} onClick={() => act.run(save)}>Save customization</Button>
            {project.settings.customized && (
              <Link href={`/projects/${project.id}/screenplay`} className="block text-center text-sm text-gold hover:underline">Continue to screenplay →</Link>
            )}
          </Card>
        </aside>
      </fieldset>
    </>
  );
}
