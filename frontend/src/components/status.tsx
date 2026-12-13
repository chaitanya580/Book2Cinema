import { Badge } from "./ui";
import { STATUS_LABEL } from "@/lib/format";

const KIND_BADGE: Record<string, { label: string; tone: "ok" | "demo" | "warn" | "bad" }> = {
  ai_completed: { label: "AI production completed", tone: "ok" },
  demo_completed: { label: "Demo completed", tone: "demo" },
  mixed_completed: { label: "Completed · partly AI", tone: "warn" },
  partially_completed: { label: "Partially completed", tone: "warn" },
  failed: { label: "Failed", tone: "bad" },
};

/** Status of a movie. When the API says what kind of production a finished movie is (real AI, demo,
 * mixed, partial), that is shown instead of a bare "completed"/"failed". */
export function MovieStatusBadge({ status, kind }: { status: string; kind?: { kind: string } | null }) {
  const k = kind ? KIND_BADGE[kind.kind] : undefined;
  if (k) return <span data-testid="production-kind"><Badge tone={k.tone}>{k.label}</Badge></span>;
  const tone =
    status === "completed" ? "ok" : status === "failed" ? "bad" : ["producing", "rendering"].includes(status) ? "gold" : status === "cancelled" ? "warn" : "neutral";
  return <Badge tone={tone}>{STATUS_LABEL[status] ?? status}</Badge>;
}

export function JobStatusBadge({ status }: { status: string }) {
  const tone = status === "COMPLETED" ? "ok" : status === "FAILED" ? "bad" : status === "PROCESSING" ? "gold" : status === "CANCELLED" ? "warn" : "neutral";
  return <Badge tone={tone}>{status.toLowerCase()}</Badge>;
}

export function SimulatedBadge({ simulated, what = "Demo placeholder" }: { simulated: boolean | undefined; what?: string }) {
  if (!simulated) return null;
  return (
    <Badge tone="demo" className="whitespace-nowrap">
      {what}
    </Badge>
  );
}

/** One label vocabulary for every generated asset: real AI output, demo placeholder, failed or pending. */
export function AssetBadge({
  asset,
  pending,
  failed,
}: {
  asset?: { is_simulated: boolean; provider: string; model?: string | null } | null;
  pending?: boolean;
  failed?: boolean;
}) {
  if (failed) return <Badge tone="bad" className="whitespace-nowrap">Generation failed</Badge>;
  if (pending) return <Badge tone="gold" className="whitespace-nowrap">Generating…</Badge>;
  if (!asset) return null;
  if (asset.is_simulated) return <Badge tone="demo" className="whitespace-nowrap" title="Placeholder made without an AI provider">Demo placeholder</Badge>;
  return (
    <Badge tone="ok" className="whitespace-nowrap" title={asset.model ? `${asset.provider} · ${asset.model}` : asset.provider}>
      AI-generated · {asset.provider}
    </Badge>
  );
}
