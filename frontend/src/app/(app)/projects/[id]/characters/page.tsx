"use client";

import clsx from "clsx";
import { useState } from "react";
import { Check, ImagePlus, Pencil, Plus, Trash2, UserRound } from "lucide-react";
import { JobProgress } from "@/components/job-progress";
import { Gate, useProject } from "@/components/project";
import { AssetBadge } from "@/components/status";
import { useVoiceName, VoiceSelect } from "@/components/voice-select";
import { Badge, Button, Card, ErrorText, Field, Input, Notice, PageHeader, Select, Skeleton, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction, useResource } from "@/lib/hooks";
import type { Character, Job } from "@/lib/types";

type Resp = { characters: Character[]; active_jobs: (Job & { character_id: string | null })[] };

const FIELDS: { key: keyof Character; label: string; long?: boolean }[] = [
  { key: "story_role", label: "Role in the story" },
  { key: "age_appearance", label: "Apparent age" },
  { key: "physical_appearance", label: "Physical appearance", long: true },
  { key: "facial_features", label: "Facial features" },
  { key: "hairstyle", label: "Hairstyle" },
  { key: "clothing", label: "Clothing", long: true },
  { key: "body_type", label: "Body type" },
  { key: "personality", label: "Personality", long: true },
  { key: "voice_characteristics", label: "Voice" },
];

function CharacterCard({ c, job, onChange }: { c: Character; job?: Job; onChange: () => Promise<unknown> }) {
  const [editing, setEditing] = useState(false);
  const [draft, setDraft] = useState<Partial<Character>>({});
  const act = useAction();
  const primary = c.references.find((r) => r.is_primary) ?? c.references[0];
  const busyJob = job && (job.status === "PENDING" || job.status === "PROCESSING");
  const voiceName = useVoiceName(c.voice_id);

  return (
    <Card className={clsx("overflow-hidden", c.approved && "border-ok/30")}>
      <div className="grid sm:grid-cols-[200px_1fr]">
        <div className="relative bg-night">
          {primary?.asset?.url ? (
            // eslint-disable-next-line @next/next/no-img-element
            <img src={primary.asset.url} alt={`Reference portrait of ${c.name}`} className="aspect-[3/4] w-full object-cover" />
          ) : (
            <div className="flex aspect-[3/4] w-full flex-col items-center justify-center gap-2 text-mute">
              <UserRound className="size-12 text-line" aria-hidden />
              <span className="text-xs">No reference yet</span>
            </div>
          )}
          {(primary?.asset || busyJob || job?.status === "FAILED") && (
            <span className="absolute bottom-2 left-2" data-testid="portrait-badge">
              <AssetBadge asset={primary?.asset} pending={!!busyJob} failed={!busyJob && job?.status === "FAILED"} />
            </span>
          )}
        </div>
        <div className="flex flex-col p-5">
          <div className="flex flex-wrap items-center gap-2">
            <h3 className="font-display text-2xl text-paper">{c.name}</h3>
            <Badge tone={c.importance === "main" ? "gold" : "neutral"}>{c.importance}</Badge>
            {c.approved && <Badge tone="ok"><Check className="size-3" aria-hidden /> approved</Badge>}
          </div>
          {c.story_role && <p className="mt-1 text-sm text-mute">{c.story_role}</p>}

          {editing ? (
            <div className="mt-4 grid gap-3">
              <div className="grid gap-3 sm:grid-cols-2">
                <Field label="Name"><Input defaultValue={c.name} onChange={(e) => setDraft((d) => ({ ...d, name: e.target.value }))} /></Field>
                <Field label="Importance">
                  <Select defaultValue={c.importance} onChange={(e) => setDraft((d) => ({ ...d, importance: e.target.value as Character["importance"] }))}>
                    <option value="main">Main</option>
                    <option value="supporting">Supporting</option>
                    <option value="minor">Minor</option>
                  </Select>
                </Field>
              </div>
              {FIELDS.map((f) => (
                <Field key={f.key} label={f.label}>
                  {f.long ? (
                    <Textarea rows={2} defaultValue={(c[f.key] as string) ?? ""} onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))} />
                  ) : (
                    <Input defaultValue={(c[f.key] as string) ?? ""} onChange={(e) => setDraft((d) => ({ ...d, [f.key]: e.target.value }))} />
                  )}
                </Field>
              ))}
              <Field label="Character voice">
                <VoiceSelect value={draft.voice_id ?? c.voice_id ?? ""} onChange={(v) => setDraft((d) => ({ ...d, voice_id: v }))} />
              </Field>
              <ErrorText error={act.error} />
              <div className="flex justify-end gap-2">
                <Button variant="ghost" onClick={() => { setEditing(false); setDraft({}); }}>Cancel</Button>
                <Button
                  busy={act.busy}
                  onClick={() =>
                    act.run(async () => {
                      await api(`/api/characters/${c.id}`, { method: "PATCH", body: draft });
                      setEditing(false);
                      setDraft({});
                      await onChange();
                    })
                  }
                >
                  Save changes
                </Button>
              </div>
            </div>
          ) : (
            <>
              <dl className="mt-4 grid gap-x-6 gap-y-2 text-sm sm:grid-cols-2">
                {FIELDS.slice(1).map((f) =>
                  c[f.key] ? (
                    <div key={f.key} className={f.long ? "sm:col-span-2" : ""}>
                      <dt className="text-[11px] uppercase tracking-wider text-mute">{f.label}</dt>
                      <dd className="text-soft">{c[f.key] as string}</dd>
                    </div>
                  ) : null,
                )}
                <div>
                  <dt className="text-[11px] uppercase tracking-wider text-mute">Assigned voice</dt>
                  <dd className="text-soft" data-testid="assigned-voice">{voiceName ?? "Automatic"}</dd>
                </div>
              </dl>

              {c.references.length > 1 && (
                <div className="mt-4">
                  <p className="mb-2 text-[11px] uppercase tracking-wider text-mute">References · click to make primary</p>
                  <div className="flex gap-2">
                    {c.references.map((r) => (
                      <button
                        key={r.id}
                        onClick={() => act.run(async () => { await api(`/api/characters/${c.id}/references/${r.id}/primary`, { method: "POST" }); await onChange(); })}
                        className={clsx("overflow-hidden rounded-lg border-2", r.is_primary ? "border-gold" : "border-transparent opacity-70 hover:opacity-100")}
                        aria-label={r.is_primary ? "Primary reference" : "Use this reference"}
                      >
                        {/* eslint-disable-next-line @next/next/no-img-element */}
                        {r.asset?.url && <img src={r.asset.url} alt="" className="h-16 w-12 object-cover" />}
                      </button>
                    ))}
                  </div>
                </div>
              )}

              {busyJob && job && <div className="mt-4"><JobProgress job={job} title="Painting reference portrait" /></div>}
              <ErrorText error={act.error} />
              <div className="mt-auto flex flex-wrap gap-2 pt-5">
                <Button
                  variant="secondary"
                  busy={act.busy || !!busyJob}
                  onClick={() => act.run(async () => { await api(`/api/characters/${c.id}/images`, { method: "POST", body: {} }); await onChange(); })}
                >
                  <ImagePlus className="size-4" aria-hidden /> {c.references.length ? "New variation" : "Generate reference"}
                </Button>
                <Button variant="ghost" onClick={() => setEditing(true)}><Pencil className="size-4" aria-hidden /> Edit</Button>
                <Button
                  variant="ghost"
                  onClick={() => {
                    if (window.confirm(`Remove ${c.name} from the cast?`))
                      act.run(async () => { await api(`/api/characters/${c.id}`, { method: "DELETE" }); await onChange(); });
                  }}
                  aria-label={`Remove ${c.name}`}
                >
                  <Trash2 className="size-4" aria-hidden />
                </Button>
                {!c.approved && (
                  <Button
                    className="ml-auto"
                    busy={act.busy}
                    onClick={() => act.run(async () => { await api(`/api/characters/${c.id}/approve`, { method: "POST" }); await onChange(); })}
                  >
                    <Check className="size-4" aria-hidden /> Approve
                  </Button>
                )}
              </div>
            </>
          )}
        </div>
      </div>
    </Card>
  );
}

export default function CharactersPage() {
  const { project, reload: reloadProject } = useProject();
  const { data, error, reload } = useResource<Resp>(`/api/books/${project.book_id}/characters`, {
    pollMs: 2500,
    pollWhile: (r) => r.active_jobs.length > 0,
  });
  const [adding, setAdding] = useState(false);
  const [name, setName] = useState("");
  const act = useAction();

  const refresh = async () => {
    await reload();
    await reloadProject();
  };

  const unapproved = data?.characters.filter((c) => !c.approved) ?? [];

  return (
    <Gate ok={!!project.analysis} message="Characters appear once the story has been analysed." href={`/projects/${project.id}`} cta="Back to the book">
      <PageHeader
        eyebrow="Step 3 · Character studio"
        title="Cast your characters"
        description="Each profile and primary reference portrait keeps a character consistent across every scene. Approve the cast to continue; main characters are required."
        actions={
          <>
            <Button variant="secondary" onClick={() => setAdding((v) => !v)}><Plus className="size-4" aria-hidden /> Add character</Button>
            {unapproved.length > 0 && (
              <Button
                busy={act.busy}
                onClick={() =>
                  act.run(async () => {
                    for (const c of unapproved) await api(`/api/characters/${c.id}/approve`, { method: "POST" });
                    await refresh();
                  })
                }
              >
                <Check className="size-4" aria-hidden /> Approve all ({unapproved.length})
              </Button>
            )}
          </>
        }
      />
      <ErrorText error={error || act.error} />
      {adding && (
        <Card className="mb-6 flex flex-wrap items-end gap-3 p-5">
          <div className="min-w-60 flex-1"><Field label="Character name"><Input value={name} onChange={(e) => setName(e.target.value)} maxLength={80} /></Field></div>
          <Button
            busy={act.busy}
            disabled={!name.trim()}
            onClick={() =>
              act.run(async () => {
                await api(`/api/books/${project.book_id}/characters`, { body: { name: name.trim(), importance: "supporting" } });
                setName("");
                setAdding(false);
                await refresh();
              })
            }
          >
            Add
          </Button>
        </Card>
      )}
      {project.characters.main_unapproved.length > 0 && (
        <Notice tone="warn" className="mb-6">Approve the main characters before writing the screenplay: {project.characters.main_unapproved.join(", ")}.</Notice>
      )}
      {!data ? (
        <Skeleton className="h-96" />
      ) : (
        <div className="grid gap-5 xl:grid-cols-2">
          {data.characters.map((c) => (
            <CharacterCard key={c.id} c={c} job={data.active_jobs.find((j) => j.character_id === c.id)} onChange={refresh} />
          ))}
        </div>
      )}
    </Gate>
  );
}

