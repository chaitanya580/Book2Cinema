"use client";

import { FlaskConical } from "lucide-react";
import { useSystemStatus } from "@/lib/hooks";

const STAGE_LABEL: Record<string, string> = {
  story: "story analysis & screenplay",
  image: "images",
  video: "video",
  voice: "voices",
  music: "music",
  sfx: "sound effects",
};

/** A persistent, honest notice whenever any pipeline stage runs on a simulated (non-AI) provider. */
export function DemoBanner() {
  const status = useSystemStatus();
  if (!status?.providers.demo_mode) return null;
  const simulated = Object.entries(status.providers.stages)
    .filter(([, v]) => v.simulated)
    .map(([k]) => STAGE_LABEL[k] ?? k);
  return (
    <div role="status" className="relative z-20 border-b border-warn/30 bg-[repeating-linear-gradient(135deg,rgb(233_162_59/0.10)_0_10px,rgb(233_162_59/0.04)_10px_20px)] px-4 py-2 text-center text-xs text-warn">
      <FlaskConical className="mr-1.5 inline size-3.5 -translate-y-px" aria-hidden />
      <strong>Demo mode.</strong> No API key is configured for {simulated.join(", ")}. Those stages use clearly
      labelled placeholder media (not AI-generated). Add the provider keys on the server to enable real generation.
    </div>
  );
}
