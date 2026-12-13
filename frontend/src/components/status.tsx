import { Badge } from "./ui";
import { STATUS_LABEL } from "@/lib/format";

export function MovieStatusBadge({ status }: { status: string }) {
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
