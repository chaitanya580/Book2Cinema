"use client";

import clsx from "clsx";
import { useState } from "react";
import { Activity, AlertOctagon, Database, Film, HardDrive, Users } from "lucide-react";
import { JobStatusBadge } from "@/components/status";
import { Badge, Button, Card, EmptyState, ErrorText, Input, PageHeader, Select, Skeleton } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { bytes, credits, JOB_LABEL, relativeTime } from "@/lib/format";
import { useAction, useResource } from "@/lib/hooks";
import type { Job, Profile, ProviderCheck, ProvidersStatus } from "@/lib/types";

interface Overview {
  users: number;
  books: number;
  movies: number;
  movies_completed: number;
  active_jobs: number;
  failed_jobs: number;
  renders_verified: number;
  estimated_cost_cents: number;
  storage_bytes: number;
  open_copyright_reports: number;
  usage: {
    provider: string; operation: string; calls: number; real_calls: number; demo_calls: number; failed_calls: number;
    cost_cents: number; avg_latency_ms: number; cost_source: "reported" | "estimated" | "none";
  }[];
  real_call_success: { provider: string; succeeded: number; failed: number; success_rate: number | null }[];
  movies_by_kind: Record<string, number>;
  provider_performance: { job_type: string; total: number; failed: number; completed: number; success_rate: number }[];
  providers: ProvidersStatus;
}
type AdminUser = Profile & { is_disabled: boolean; books: number; movies: number; spend_cents: number };
type AdminJob = Job & { user_email: string | null };
interface Report {
  id: string;
  reporter_name: string;
  reporter_email: string;
  work_title: string;
  content_reference: string;
  description: string;
  status: string;
  resolution_notes: string | null;
  created_at: string;
}

const TABS = ["Overview", "Jobs", "Users", "Copyright"] as const;

function Stat({ icon: Icon, label, value, tone }: { icon: typeof Users; label: string; value: string | number; tone?: "bad" | "warn" }) {
  return (
    <Card className="p-5">
      <Icon className={clsx("size-5", tone === "bad" ? "text-bad" : tone === "warn" ? "text-warn" : "text-gold")} aria-hidden />
      <p className="mt-3 font-display text-3xl text-paper">{value}</p>
      <p className="text-xs uppercase tracking-wider text-mute">{label}</p>
    </Card>
  );
}

function ProviderCheckPanel() {
  const act = useAction();
  const [checks, setChecks] = useState<Record<string, ProviderCheck> | null>(null);
  return (
    <div className="mt-4 border-t border-line pt-4">
      <Button
        variant="secondary"
        busy={act.busy}
        onClick={() => act.run(async () => setChecks((await api<{ checks: Record<string, ProviderCheck> }>("/api/admin/providers/check", { method: "POST" })).checks))}
      >
        Test provider keys
      </Button>
      <p className="mt-1 text-xs text-mute">Makes one authenticated request per provider. Nothing is generated or billed.</p>
      <ErrorText error={act.error} />
      {checks && (
        <ul className="mt-3 space-y-1.5 text-xs" data-testid="provider-checks">
          {Object.entries(checks).map(([k, c]) => (
            <li key={k} className="flex items-start gap-2">
              <Badge tone={c.ok === true ? "ok" : c.ok === false ? "bad" : "neutral"}>{c.ok === true ? "ok" : c.ok === false ? "failed" : "not set"}</Badge>
              <span><span className="capitalize text-paper">{k}</span> <span className="text-mute">{c.detail}</span></span>
            </li>
          ))}
        </ul>
      )}
    </div>
  );
}

function OverviewTab() {
  const { data, error } = useResource<Overview>("/api/admin/overview");
  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-96" />;
  return (
    <div className="space-y-6">
      <div className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
        <Stat icon={Users} label="Users" value={data.users} />
        <Stat icon={Film} label={`Movies · ${data.movies_completed} completed`} value={data.movies} />
        <Stat icon={Activity} label="Active jobs" value={data.active_jobs} />
        <Stat icon={AlertOctagon} label="Failed jobs" value={data.failed_jobs} tone={data.failed_jobs ? "bad" : undefined} />
        <Stat icon={Database} label="Books" value={data.books} />
        <Stat icon={HardDrive} label="Storage used" value={bytes(data.storage_bytes)} />
        <Stat icon={Activity} label="Real provider spend" value={credits(data.estimated_cost_cents)} />
        <Stat icon={AlertOctagon} label="Open copyright reports" value={data.open_copyright_reports} tone={data.open_copyright_reports ? "warn" : undefined} />
      </div>
      <div className="grid gap-6 lg:grid-cols-2">
        <Card className="p-6">
          <h3 className="font-display text-lg text-paper">Providers</h3>
          <ul className="mt-3 space-y-2 text-sm">
            {Object.entries(data.providers.stages).map(([k, v]) => (
              <li key={k} className="flex items-center justify-between gap-3">
                <span className="capitalize text-soft">{k}</span>
                <span className="text-right text-xs text-mute">
                  {v.provider}
                  {v.model ? ` · ${v.model}` : ""}{" "}
                  {v.simulated ? <Badge tone="demo">demo · needs {v.requires}</Badge> : <Badge tone="ok">live</Badge>}
                </span>
              </li>
            ))}
          </ul>
          <ProviderCheckPanel />
        </Card>
        <Card className="p-6">
          <div data-testid="real-call-success">
            <h3 className="font-display text-lg text-paper">Real provider calls</h3>
            {data.real_call_success.length === 0 ? (
              <p className="mt-3 text-sm text-mute">No real provider calls yet — every call so far used a demo provider, so there is no real success rate to show.</p>
            ) : (
              <ul className="mt-3 space-y-2.5 text-sm">
                {data.real_call_success.map((p) => (
                  <li key={p.provider}>
                    <div className="flex justify-between"><span className="text-soft">{p.provider}</span><span className="text-paper">{p.success_rate === null ? "—" : `${p.success_rate}%`}</span></div>
                    <p className="text-xs text-mute">{p.succeeded} succeeded · {p.failed} failed</p>
                  </li>
                ))}
              </ul>
            )}
            <h3 className="mt-6 font-display text-lg text-paper">Finished movies</h3>
            <ul className="mt-3 space-y-1.5 text-sm">
              {Object.keys(KIND_LABEL).map((k) => (
                <li key={k} className="flex justify-between"><span className="text-soft">{KIND_LABEL[k]}</span><span className="text-paper">{data.movies_by_kind[k] ?? 0}</span></li>
              ))}
            </ul>
          </div>
        </Card>
        <Card className="p-6">
          <h3 className="font-display text-lg text-paper">Pipeline step success rate</h3>
          <p className="mt-1 text-xs text-mute">All jobs, real and demo.</p>
          {data.provider_performance.length === 0 ? (
            <p className="mt-3 text-sm text-mute">No jobs yet.</p>
          ) : (
            <ul className="mt-3 space-y-2.5 text-sm">
              {data.provider_performance.map((p) => (
                <li key={p.job_type}>
                  <div className="flex justify-between"><span className="text-soft">{JOB_LABEL[p.job_type] ?? p.job_type}</span><span className="text-paper">{p.success_rate}%</span></div>
                  <p className="text-xs text-mute">{p.completed} completed · {p.failed} failed · {p.total} total</p>
                </li>
              ))}
            </ul>
          )}
        </Card>
      </div>
      <Card className="overflow-x-auto">
        <table className="w-full text-sm">
          <thead className="text-left text-[11px] uppercase tracking-wider text-mute">
            <tr className="border-b border-line">
              <th className="px-6 py-3">Provider</th><th className="px-3 py-3">Operation</th><th className="px-3 py-3 text-right">Real</th><th className="px-3 py-3 text-right">Demo</th><th className="px-3 py-3 text-right">Failed</th><th className="px-3 py-3 text-right">Avg latency</th><th className="px-6 py-3 text-right">Cost (real calls)</th>
            </tr>
          </thead>
          <tbody className="divide-y divide-line/60">
            {data.usage.length === 0 && <tr><td colSpan={7} className="px-6 py-4 text-mute">No provider usage recorded yet.</td></tr>}
            {data.usage.map((u) => (
              <tr key={u.provider + u.operation}>
                <td className="px-6 py-2.5 text-paper">{u.provider}</td><td className="px-3 py-2.5 text-soft">{u.operation}</td>
                <td className="px-3 py-2.5 text-right">{u.real_calls}</td><td className="px-3 py-2.5 text-right text-mute">{u.demo_calls}</td>
                <td className={`px-3 py-2.5 text-right ${u.failed_calls ? "text-bad" : "text-mute"}`}>{u.failed_calls}</td>
                <td className="px-3 py-2.5 text-right text-mute">{u.avg_latency_ms} ms</td>
                <td className="px-6 py-2.5 text-right">
                  {u.real_calls ? credits(u.cost_cents) : "—"}
                  {u.real_calls > 0 && u.cost_source !== "none" && (
                    <span className="ml-1.5 text-[10px] uppercase tracking-wider text-mute">{u.cost_source === "reported" ? "reported" : "estimated"}</span>
                  )}
                </td>
              </tr>
            ))}
          </tbody>
        </table>
      </Card>
    </div>
  );
}

const KIND_LABEL: Record<string, string> = {
  ai_completed: "AI production completed",
  mixed_completed: "Completed (partly AI)",
  demo_completed: "Demo completed",
  partially_completed: "Partially completed",
  failed: "Failed",
};

function JobsTab() {
  const [status, setStatus] = useState("");
  const { data, error, reload } = useResource<AdminJob[]>(`/api/admin/jobs?limit=200${status ? `&status=${status}` : ""}`);
  return (
    <Card className="overflow-hidden">
      <div className="flex items-center gap-3 border-b border-line p-4">
        <Select value={status} onChange={(e) => setStatus(e.target.value)} className="w-48" aria-label="Filter by status">
          <option value="">All statuses</option>
          {["PENDING", "PROCESSING", "COMPLETED", "FAILED", "CANCELLED"].map((s) => <option key={s}>{s}</option>)}
        </Select>
        <Button variant="ghost" onClick={() => reload()}>Refresh</Button>
      </div>
      <ErrorText error={error} />
      <div className="max-h-[70vh] overflow-auto">
        <table className="w-full text-sm">
          <thead className="sticky top-0 bg-panel text-left text-[11px] uppercase tracking-wider text-mute">
            <tr><th className="px-4 py-2">Job</th><th className="px-3 py-2">User</th><th className="px-3 py-2">Status</th><th className="px-3 py-2">Retries</th><th className="px-4 py-2">Created</th></tr>
          </thead>
          <tbody className="divide-y divide-line/60">
            {data?.map((j) => (
              <tr key={j.id} className="align-top">
                <td className="px-4 py-2.5">
                  <p className="text-paper">{j.job_type}</p>
                  <p className="max-w-md truncate text-xs text-mute" title={j.error_message ?? j.message ?? ""}>{j.error_message ?? j.message}</p>
                </td>
                <td className="px-3 py-2.5 text-xs text-mute">{j.user_email}</td>
                <td className="px-3 py-2.5"><JobStatusBadge status={j.status} /></td>
                <td className="px-3 py-2.5 text-mute">{j.retry_count}/{j.max_retries}</td>
                <td className="px-4 py-2.5 text-xs text-mute">{relativeTime(j.created_at)}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
    </Card>
  );
}

function UserRow({ u, onChange, me }: { u: AdminUser; onChange: () => Promise<unknown>; me: string }) {
  const [amount, setAmount] = useState("1000");
  const act = useAction();
  return (
    <tr className="align-top">
      <td className="px-4 py-3">
        <p className="text-paper">{u.display_name || "—"} {u.role === "admin" && <Badge tone="gold">admin</Badge>} {u.is_disabled && <Badge tone="bad">disabled</Badge>}</p>
        <p className="text-xs text-mute">{u.email}</p>
      </td>
      <td className="px-3 py-3 text-right">{u.books}</td>
      <td className="px-3 py-3 text-right">{u.movies}</td>
      <td className="px-3 py-3 text-right">{credits(u.spend_cents)}</td>
      <td className="px-3 py-3 text-right">{credits(u.credits_balance)}</td>
      <td className="px-4 py-3">
        <div className="flex items-center justify-end gap-2">
          <Input className="w-24 py-1.5" type="number" min={1} value={amount} onChange={(e) => setAmount(e.target.value)} aria-label={`Credits to grant ${u.email}`} />
          <Button variant="secondary" className="px-3 py-1.5" busy={act.busy} onClick={() => act.run(async () => { await api(`/api/admin/users/${u.id}/credits`, { body: { amount: Number(amount), reason: "Admin grant from dashboard" } }); await onChange(); })}>
            Grant
          </Button>
          {u.id !== me && (
            <Button variant={u.is_disabled ? "secondary" : "danger"} className="px-3 py-1.5" busy={act.busy} onClick={() => act.run(async () => { await api(`/api/admin/users/${u.id}/disable`, { body: { disabled: !u.is_disabled } }); await onChange(); })}>
              {u.is_disabled ? "Enable" : "Disable"}
            </Button>
          )}
        </div>
        {act.error && <p className="mt-1 text-right text-xs text-bad">{act.error}</p>}
      </td>
    </tr>
  );
}

function UsersTab() {
  const { user } = useAuth();
  const { data, error, reload } = useResource<AdminUser[]>("/api/admin/users");
  return (
    <Card className="overflow-x-auto">
      <ErrorText error={error} />
      <table className="w-full text-sm">
        <thead className="text-left text-[11px] uppercase tracking-wider text-mute">
          <tr className="border-b border-line"><th className="px-4 py-3">User</th><th className="px-3 py-3 text-right">Books</th><th className="px-3 py-3 text-right">Movies</th><th className="px-3 py-3 text-right">Spend</th><th className="px-3 py-3 text-right">Balance</th><th className="px-4 py-3" /></tr>
        </thead>
        <tbody className="divide-y divide-line/60">
          {data?.map((u) => <UserRow key={u.id} u={u} me={user?.id ?? ""} onChange={reload} />)}
        </tbody>
      </table>
    </Card>
  );
}

function ReportRow({ r, onChange }: { r: Report; onChange: () => Promise<unknown> }) {
  const [notes, setNotes] = useState(r.resolution_notes ?? "");
  const [bookId, setBookId] = useState("");
  const act = useAction();
  const update = (status: string, takedown = false) =>
    act.run(async () => {
      await api(`/api/admin/copyright-reports/${r.id}`, { method: "PATCH", body: { status, resolution_notes: notes || null, disable_book_id: takedown ? bookId.trim() : null } });
      await onChange();
    });
  return (
    <Card className="space-y-3 p-5 text-sm">
      <div className="flex flex-wrap items-center justify-between gap-2">
        <p className="font-semibold text-paper">{r.work_title}</p>
        <Badge tone={r.status === "open" ? "warn" : r.status === "actioned" ? "ok" : "neutral"}>{r.status}</Badge>
      </div>
      <p className="text-xs text-mute">From {r.reporter_name} &lt;{r.reporter_email}&gt; · {relativeTime(r.created_at)}</p>
      <p className="text-soft"><span className="text-mute">Content: </span>{r.content_reference}</p>
      <p className="whitespace-pre-line text-soft">{r.description}</p>
      <Input placeholder="Resolution notes" value={notes} onChange={(e) => setNotes(e.target.value)} />
      <div className="flex flex-wrap items-center gap-2">
        <Button variant="secondary" className="px-3 py-1.5" busy={act.busy} onClick={() => update("reviewing")}>Mark reviewing</Button>
        <Button variant="ghost" className="px-3 py-1.5" busy={act.busy} onClick={() => update("rejected")}>Reject</Button>
        <Input className="w-80 py-1.5" placeholder="Book ID to take down" value={bookId} onChange={(e) => setBookId(e.target.value)} />
        <Button variant="danger" className="px-3 py-1.5" busy={act.busy} disabled={!bookId.trim()} onClick={() => window.confirm("Disable this book and remove every movie made from it?") && update("actioned", true)}>
          Take down
        </Button>
      </div>
      <ErrorText error={act.error} />
    </Card>
  );
}

function CopyrightTab() {
  const { data, error, reload } = useResource<Report[]>("/api/admin/copyright-reports");
  if (!data) return error ? <ErrorText error={error} /> : <Skeleton className="h-64" />;
  if (data.length === 0) return <EmptyState title="No copyright reports">Reports filed at /copyright appear here.</EmptyState>;
  return <div className="space-y-4">{data.map((r) => <ReportRow key={r.id} r={r} onChange={reload} />)}</div>;
}

export default function AdminPage() {
  const { user } = useAuth();
  const [tab, setTab] = useState<(typeof TABS)[number]>("Overview");
  if (user?.role !== "admin") return <EmptyState title="Administrators only">You do not have access to this page.</EmptyState>;
  return (
    <>
      <PageHeader eyebrow="Operations" title="Admin dashboard" description="Users, jobs, provider health, costs and copyright reports." />
      <div className="mb-6 flex w-fit gap-1 rounded-full border border-line bg-panel/60 p-1 text-sm" role="tablist">
        {TABS.map((t) => (
          <button key={t} role="tab" aria-selected={tab === t} onClick={() => setTab(t)} className={clsx("rounded-full px-4 py-1.5", tab === t ? "bg-gold font-semibold text-ink" : "text-mute hover:text-paper")}>
            {t}
          </button>
        ))}
      </div>
      {tab === "Overview" && <OverviewTab />}
      {tab === "Jobs" && <JobsTab />}
      {tab === "Users" && <UsersTab />}
      {tab === "Copyright" && <CopyrightTab />}
    </>
  );
}
