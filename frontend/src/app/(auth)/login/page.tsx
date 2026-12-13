"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorText, Field, Input } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";
import { safeNext } from "@/lib/safe-next";

export default function LoginPage() {
  const { signIn, user, loading } = useAuth();
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const { busy, error, run } = useAction();

  useEffect(() => {
    if (!loading && user) router.replace(next);
  }, [loading, user, next, router]);

  return (
    <>
      <h1 className="font-display text-3xl font-semibold text-paper">Welcome back</h1>
      <p className="mt-1 text-sm text-mute">Sign in to your studio.</p>
      <form
        className="mt-8 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          run(async () => {
            await signIn(email.trim(), password);
            router.replace(next);
          });
        }}
      >
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password">
          <Input type="password" autoComplete="current-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <ErrorText error={error} />
        <Button type="submit" busy={busy} className="w-full">Sign in</Button>
      </form>
      <div className="mt-6 flex justify-between text-sm text-mute">
        <Link href="/forgot-password" className="hover:text-paper">Forgot password?</Link>
        <Link href={`/signup${next !== "/dashboard" ? `?next=${encodeURIComponent(next)}` : ""}`} className="hover:text-paper">
          Create an account
        </Link>
      </div>
    </>
  );
}
