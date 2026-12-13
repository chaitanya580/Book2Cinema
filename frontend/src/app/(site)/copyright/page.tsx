"use client";

import { useState } from "react";
import { Button, Card, ErrorText, Field, Input, Notice, Textarea } from "@/components/ui";
import { api } from "@/lib/api";
import { useAction } from "@/lib/hooks";

export default function CopyrightPage() {
  const [f, setF] = useState({ reporter_name: "", reporter_email: "", work_title: "", content_reference: "", description: "" });
  const [sworn, setSworn] = useState(false);
  const [done, setDone] = useState<string | null>(null);
  const act = useAction();
  const s = (k: keyof typeof f) => (e: { target: { value: string } }) => setF((p) => ({ ...p, [k]: e.target.value }));

  return (
    <>
      <h1 className="font-display text-4xl font-semibold text-paper">Copyright &amp; takedown</h1>
      <p className="mt-3 text-soft">
        Book2Cinema requires users to confirm they hold adaptation rights for every upload. If you believe content
        processed on this service infringes your rights, tell us below. We review every report and can disable the
        book and every movie made from it.
      </p>
      {done ? (
        <Notice tone="ok" className="mt-8" title="Report received">{done}</Notice>
      ) : (
        <Card className="mt-8 space-y-4 p-6">
          <div className="grid gap-4 sm:grid-cols-2">
            <Field label="Your name"><Input value={f.reporter_name} onChange={s("reporter_name")} required /></Field>
            <Field label="Email"><Input type="email" value={f.reporter_email} onChange={s("reporter_email")} required /></Field>
          </div>
          <Field label="Copyrighted work" hint="Title, author and your relationship to it"><Input value={f.work_title} onChange={s("work_title")} required /></Field>
          <Field label="Infringing content" hint="A movie title, a shared link, or any identifier you have"><Input value={f.content_reference} onChange={s("content_reference")} required /></Field>
          <Field label="Description"><Textarea rows={5} value={f.description} onChange={s("description")} required /></Field>
          <label className="flex items-start gap-3 text-sm text-soft">
            <input type="checkbox" className="mt-1 accent-[#e3b257]" checked={sworn} onChange={(e) => setSworn(e.target.checked)} />
            <span>I have a good-faith belief that this use is not authorised by the rights owner, its agent or the law, and the information in this report is accurate.</span>
          </label>
          <ErrorText error={act.error} />
          <Button
            busy={act.busy}
            onClick={() =>
              act.run(async () => {
                if (!sworn) throw new Error("Please confirm the good-faith statement.");
                const r = await api<{ message: string }>("/api/copyright/reports", { body: { ...f, sworn_statement: true }, auth: false });
                setDone(r.message);
              })
            }
          >
            Submit report
          </Button>
        </Card>
      )}
    </>
  );
}
