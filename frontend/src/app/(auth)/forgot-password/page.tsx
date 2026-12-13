"use client";

import Link from "next/link";
import { useState } from "react";
import { Button, ErrorText, Field, Input, Notice } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";

export default function ForgotPasswordPage() {
  const { requestReset } = useAuth();
  const [email, setEmail] = useState("");
  const [result, setResult] = useState<{ message: string; devResetUrl?: string } | null>(null);
  const { busy, error, run } = useAction();

  return (
    <>
      <h1 className="font-display text-3xl font-semibold text-paper">Reset your password</h1>
      <p className="mt-1 text-sm text-mute">We will email you a link to choose a new one.</p>
      {result ? (
        <div className="mt-8 space-y-4">
          <Notice tone="ok">{result.message}</Notice>
          {result.devResetUrl && (
            <Notice tone="warn" title="Development mode">
              No email service is configured on this server, so here is the link directly:{" "}
              <a href={new URL(result.devResetUrl).pathname + new URL(result.devResetUrl).search} className="break-all underline">
                open reset link
              </a>
            </Notice>
          )}
        </div>
      ) : (
        <form
          className="mt-8 space-y-4"
          onSubmit={(e) => {
            e.preventDefault();
            run(async () => setResult(await requestReset(email.trim())));
          }}
        >
          <Field label="Email">
            <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
          </Field>
          <ErrorText error={error} />
          <Button type="submit" busy={busy} className="w-full">Send reset link</Button>
        </form>
      )}
      <p className="mt-6 text-center text-sm text-mute">
        <Link href="/login" className="hover:text-paper">Back to sign in</Link>
      </p>
    </>
  );
}
