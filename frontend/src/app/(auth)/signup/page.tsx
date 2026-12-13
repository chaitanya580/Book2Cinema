"use client";

import Link from "next/link";
import { useRouter, useSearchParams } from "next/navigation";
import { useEffect, useState } from "react";
import { Button, ErrorText, Field, Input, Notice } from "@/components/ui";
import { useAuth } from "@/lib/auth";
import { useAction } from "@/lib/hooks";
import { safeNext } from "@/lib/safe-next";
import { passwordProblem } from "@/lib/validation";

export default function SignupPage() {
  const { signUp, user, loading } = useAuth();
  const router = useRouter();
  const next = safeNext(useSearchParams().get("next"));
  const [name, setName] = useState("");
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [terms, setTerms] = useState(false);
  const [confirmEmail, setConfirmEmail] = useState(false);
  const { busy, error, run, setError } = useAction();

  useEffect(() => {
    if (!loading && user) router.replace(next);
  }, [loading, user, next, router]);

  if (confirmEmail) {
    return (
      <Notice tone="ok" title="Check your inbox">
        We sent a confirmation link to {email}. Open it, then sign in.
      </Notice>
    );
  }

  return (
    <>
      <h1 className="font-display text-3xl font-semibold text-paper">Create your studio</h1>
      <p className="mt-1 text-sm text-mute">New accounts start with 500 credits.</p>
      <form
        className="mt-8 space-y-4"
        onSubmit={(e) => {
          e.preventDefault();
          const problem = passwordProblem(password);
          if (problem) return setError(problem);
          if (!terms) return setError("Please accept the terms and the content rights policy.");
          run(async () => {
            const r = await signUp(email.trim(), password, name.trim());
            if (r.needsConfirmation) setConfirmEmail(true);
            else router.replace(next);
          });
        }}
      >
        <Field label="Your name">
          <Input autoComplete="name" required maxLength={80} value={name} onChange={(e) => setName(e.target.value)} />
        </Field>
        <Field label="Email">
          <Input type="email" autoComplete="email" required value={email} onChange={(e) => setEmail(e.target.value)} />
        </Field>
        <Field label="Password" hint="At least 8 characters, mixing letters with numbers or symbols.">
          <Input type="password" autoComplete="new-password" required value={password} onChange={(e) => setPassword(e.target.value)} />
        </Field>
        <label className="flex items-start gap-3 text-sm text-soft">
          <input type="checkbox" className="mt-1 accent-[#e3b257]" checked={terms} onChange={(e) => setTerms(e.target.checked)} />
          <span>
            I agree to the <Link href="/terms" className="underline">terms</Link> and will only upload works I have the
            right to adapt.
          </span>
        </label>
        <ErrorText error={error} />
        <Button type="submit" busy={busy} className="w-full">Create account</Button>
      </form>
      <p className="mt-6 text-center text-sm text-mute">
        Already have an account?{" "}
        <Link href={`/login${next !== "/dashboard" ? `?next=${encodeURIComponent(next)}` : ""}`} className="text-paper hover:underline">
          Sign in
        </Link>
      </p>
    </>
  );
}
