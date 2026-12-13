"use client";

import Link from "next/link";
import { useSearchParams } from "next/navigation";
import { useState } from "react";
import { Button, ErrorText, Field, Input, Notice } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";
import { passwordProblem } from "@/lib/validation";

export default function ResetPasswordPage() {
  const { resetPassword } = useAuth();
  const token = useSearchParams().get("token");
  const [password, setPassword] = useState("");
  const [confirm, setConfirm] = useState("");
  const [done, setDone] = useState(false);
  const { busy, error, run, setError } = useAction();

  if (done) {
    return (
      <>
        <Notice tone="ok" title="Password updated">You have been signed out everywhere. Sign in with your new password.</Notice>
        <Link href="/login" className="mt-6 block text-center text-sm text-gold hover:underline">Go to sign in</Link>
      </>
    );
  }

  return (
    <>
      <h1 className="font-display text-3xl font-semibold text-paper">Choose a new password</h1>
      <form
        className="mt-8 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const p = passwordProblem(password);
          if (p) return setError(p);
          if (password !== confirm) return setError("The passwords do not match.");
          run(async () => {
            await resetPassword(token, password);
            setDone(true);
          });
        }}
      >
        <Field label="New password" hint="At least 8 characters, mixing letters with numbers or symbols.">
          <Input type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <Field label="Confirm password">
          <Input type="password" autoComplete="new-password" required value={confirm} onChange={(e) => setConfirm(e.target.value)} />
        </Field>
        <ErrorText error={error} />
        <Button type="submit" busy={busy} className="w-full">Update password</Button>
      </form>
    </>
  );
}
