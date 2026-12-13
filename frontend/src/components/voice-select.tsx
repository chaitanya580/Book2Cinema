"use client";

import { Select } from "./ui";
import { useResource } from "@/lib/hooks";
import type { VoicesResponse } from "@/lib/types";

/** Voice picker backed by the configured voice provider (ElevenLabs library, or the offline demo voices). */
export function VoiceSelect({
  value,
  onChange,
  emptyLabel = "Automatic (picked from the description)",
  id,
}: {
  value: string;
  onChange: (v: string) => void;
  emptyLabel?: string;
  id?: string;
}) {
  const { data, error } = useResource<VoicesResponse>("/api/voices");
  const voices = data?.voices ?? [];
  const known = voices.some((v) => v.id === value);
  return (
    <div className="space-y-1">
      <Select id={id} value={value} onChange={(e) => onChange(e.target.value)} disabled={!data && !error}>
        <option value="">{emptyLabel}</option>
        {value && !known && <option value={value}>{value} (not in the current voice library)</option>}
        {voices.map((v) => (
          <option key={v.id} value={v.id}>
            {v.name}{v.description ? ` — ${v.description}` : ""}
          </option>
        ))}
      </Select>
      {data?.simulated && <p className="text-xs text-warn">Demo voices (offline speech synthesis). Add an ElevenLabs key for real character voices.</p>}
      {error && <p className="text-xs text-bad">Could not load voices: {error}</p>}
    </div>
  );
}

export function useVoiceName(id: string | null | undefined): string | null {
  const { data } = useResource<VoicesResponse>(id ? "/api/voices" : null);
  if (!id) return null;
  return data?.voices.find((v) => v.id === id)?.name ?? id;
}
