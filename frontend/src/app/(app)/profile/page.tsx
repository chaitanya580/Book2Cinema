"use client";

import { useState } from "react";
import { Button, Card, ErrorText, Field, Input, Notice, PageHeader } from "@/components/ui";
import { api } from "@/lib/api";
import { useAuth } from "@/lib/auth";
import { AUTH_MODE } from "@/lib/config";
import { credits } from "@/lib/format";
import { useAction } from "@/lib/hooks";

export default function ProfilePage() {
  const { user, refresh, requestReset } = useAuth();
  const [name, setName] = useState(user?.display_name ?? "");
  const [msg, setMsg] = useState<string | null>(null);
  const act = useAction();
  if (!user) return null;

  return (
    <div className="mx-auto max-w-2xl">
      <PageHeader eyebrow="Account" title="Profile" />
      <Card className="space-y-5 p-6">
        <Field label="Email"><Input value={user.email} disabled /></Field>
        <Field label="Display name"><Input value={name} maxLength={80} onChange={(e) => setName(e.target.value)} /></Field>
        <div className="flex items-center justify-between text-sm">
          <span className="text-mute">Credits</span>
          <span className="text-paper">{credits(user.credits_balance)}</span>
        </div>
        <div className="flex items-center justify-between text-sm">
          <span className="text-mute">Member since</span>
          <span className="text-paper">{new Date(user.created_at).toLocaleDateString()}</span>
        </div>
        <ErrorText error={act.error} />
        {msg && <Notice tone="ok">{msg}</Notice>}
        <div className="flex flex-wrap justify-between gap-2">
          <Button
            variant="ghost"
            onClick={() =>
              act.run(async () => {
                const r = await requestReset(user.email);
                setMsg(r.devResetUrl ? `${r.message} (development link: ${r.devResetUrl})` : r.message);
              })
            }
          >
            Send password reset email
          </Button>
          <Button
            busy={act.busy}
            disabled={!name.trim() || name === user.display_name}
            onClick={() =>
              act.run(async () => {
                await api("/api/me", { method: "PATCH", body: { display_name: name.trim() } });
                await refresh();
                setMsg("Profile saved.");
              })
            }
          >
            Save
          </Button>
        </div>
      </Card>
      <p className="mt-4 text-xs text-mute">Signed in with {AUTH_MODE === "supabase" ? "Supabase Auth" : "Book2Cinema accounts"}.</p>
    </div>
  );
}
