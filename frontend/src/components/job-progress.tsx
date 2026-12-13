import type { Job } from "@/lib/types";
import { JOB_LABEL } from "@/lib/format";
import { Notice, ProgressBar } from "./ui";

export function JobProgress({ job, title }: { job: Job; title?: string }) {
  if (job.status === "FAILED") {
    return (
      <Notice tone="bad" title={`${JOB_LABEL[job.job_type] ?? job.job_type} failed`}>
        {job.error_message || "An unexpected error occurred."}
      </Notice>
    );
  }
  return (
    <div className="rounded-xl border border-gold/30 bg-gold/5 p-4" data-testid="job-progress">
      <div className="mb-2 flex items-center justify-between text-sm">
        <span className="font-medium text-paper">{title ?? JOB_LABEL[job.job_type] ?? job.job_type}</span>
        <span className="text-xs text-mute">{job.status === "PENDING" ? "Queued" : `${job.progress}%`}</span>
      </div>
      <ProgressBar value={job.status === "PENDING" ? 2 : job.progress} />
      {job.message && <p className="mt-2 text-xs text-mute">{job.message}</p>}
      {job.retry_count > 0 && <p className="mt-1 text-xs text-warn">Retrying after a temporary error (attempt {job.retry_count + 1}).</p>}
    </div>
  );
}
