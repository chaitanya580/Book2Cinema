"use client";

import clsx from "clsx";
import Link from "next/link";
import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { FileText, ShieldAlert, UploadCloud, X } from "lucide-react";
import { Button, Card, ErrorText, Field, Input, PageHeader, ProgressBar } from "@/components/ui";
import { errorMessage, uploadWithProgress } from "@/lib/api";
import { bytes } from "@/lib/format";
import { useSystemStatus } from "@/lib/hooks";
import type { Book, Movie } from "@/lib/types";
import { bookFileProblem } from "@/lib/validation";

const RIGHTS = [
  { id: "public_domain", label: "It is in the public domain", hint: "For example, most works published before 1930 in the US." },
  { id: "original_work", label: "I wrote it and own the copyright", hint: "Your own manuscript or published work." },
  { id: "licensed", label: "I hold an adaptation licence", hint: "A written licence covering audiovisual adaptation." },
  { id: "other_authorized", label: "The rights holder authorised me", hint: "Written permission from the author or publisher." },
] as const;

export default function NewMoviePage() {
  const router = useRouter();
  const status = useSystemStatus();
  const maxMb = status?.limits.max_upload_mb ?? 25;
  const [file, setFile] = useState<File | null>(null);
  const [title, setTitle] = useState("");
  const [basis, setBasis] = useState<string>("");
  const [confirmed, setConfirmed] = useState(false);
  const [over, setOver] = useState(false);
  const [progress, setProgress] = useState<number | null>(null);
  const [error, setError] = useState<string | null>(null);
  const input = useRef<HTMLInputElement>(null);

  function pick(f: File | undefined) {
    if (!f) return;
    const problem = bookFileProblem(f, maxMb);
    setError(problem);
    if (problem) return;
    setFile(f);
    if (!title) setTitle(f.name.replace(/\.[^.]+$/, "").replace(/[_-]+/g, " "));
  }

  async function submit() {
    if (!file) return setError("Choose a book file first.");
    if (!basis) return setError("Tell us why you are allowed to adapt this work.");
    if (!confirmed) return setError("Please confirm the rights declaration.");
    setError(null);
    setProgress(0);
    const form = new FormData();
    form.append("file", file);
    form.append("title", title.trim());
    form.append("rights_basis", basis);
    form.append("rights_confirmed", "true");
    try {
      const r = await uploadWithProgress<{ book: Book; movie: Movie }>("/api/books", form, setProgress);
      router.push(`/projects/${r.movie.id}`);
    } catch (e) {
      setProgress(null);
      setError(errorMessage(e));
    }
  }

  const uploading = progress !== null;

  return (
    <div className="mx-auto max-w-3xl">
      <PageHeader eyebrow="New movie" title="Upload a book" description="We read the full text, chapter by chapter. A filename alone is never enough to adapt a story." />

      <Card className="p-6">
        {file ? (
          <div className="flex items-center gap-4 rounded-xl border border-line bg-night p-4">
            <FileText className="size-8 shrink-0 text-gold" aria-hidden />
            <div className="min-w-0 flex-1">
              <p className="truncate font-medium text-paper">{file.name}</p>
              <p className="text-xs text-mute">{bytes(file.size)}</p>
            </div>
            {!uploading && (
              <button onClick={() => setFile(null)} className="rounded-full p-1.5 text-mute hover:bg-white/5 hover:text-paper" aria-label="Remove file">
                <X className="size-4" />
              </button>
            )}
          </div>
        ) : (
          <div
            onDragOver={(e) => {
              e.preventDefault();
              setOver(true);
            }}
            onDragLeave={() => setOver(false)}
            onDrop={(e) => {
              e.preventDefault();
              setOver(false);
              pick(e.dataTransfer.files[0]);
            }}
            onClick={() => input.current?.click()}
            className={clsx(
              "flex cursor-pointer flex-col items-center rounded-xl border-2 border-dashed px-6 py-14 text-center transition",
              over ? "border-gold bg-gold/5" : "border-line hover:border-gold/40",
            )}
          >
            <UploadCloud className="size-10 text-gold" aria-hidden />
            <p className="mt-3 font-medium text-paper">Drag and drop your book</p>
            <p className="mt-1 text-sm text-mute">or click to browse · PDF, EPUB or DOCX · up to {maxMb} MB</p>
          </div>
        )}
        <input
          ref={input}
          type="file"
          accept=".pdf,.epub,.docx,application/pdf,application/epub+zip,application/vnd.openxmlformats-officedocument.wordprocessingml.document"
          className="sr-only"
          aria-label="Book file"
          data-testid="book-file-input"
          onChange={(e) => pick(e.target.files?.[0])}
        />

        <div className="mt-6">
          <Field label="Movie title">
            <Input value={title} maxLength={120} onChange={(e) => setTitle(e.target.value)} placeholder="Defaults to the file name" />
          </Field>
        </div>

        <fieldset className="mt-8">
          <legend className="flex items-center gap-2 text-sm font-semibold text-paper">
            <ShieldAlert className="size-4 text-gold" aria-hidden /> Adaptation rights
          </legend>
          <p className="mt-1 text-sm text-mute">
            Owning a copy of a book (or a PDF of it) does <strong className="text-soft">not</strong> give you the right
            to adapt it into a film. Choose the basis for your rights:
          </p>
          <div className="mt-4 grid gap-2 sm:grid-cols-2">
            {RIGHTS.map((r) => (
              <label
                key={r.id}
                className={clsx(
                  "cursor-pointer rounded-xl border p-3.5 transition",
                  basis === r.id ? "border-gold/60 bg-gold/5" : "border-line hover:border-line/80 hover:bg-white/[0.02]",
                )}
              >
                <input type="radio" name="rights" value={r.id} checked={basis === r.id} onChange={() => setBasis(r.id)} className="sr-only" />
                <span className="block text-sm font-medium text-paper">{r.label}</span>
                <span className="mt-0.5 block text-xs text-mute">{r.hint}</span>
              </label>
            ))}
          </div>
          <label className="mt-4 flex items-start gap-3 rounded-xl border border-line bg-night p-4 text-sm text-soft">
            <input type="checkbox" className="mt-1 accent-[#e3b257]" checked={confirmed} onChange={(e) => setConfirmed(e.target.checked)} />
            <span>
              I confirm that I have the legal right to create an audiovisual adaptation of this work, and I understand
              that Book2Cinema may disable content in response to a valid{" "}
              <Link href="/copyright" className="underline" target="_blank">copyright report</Link>.
            </span>
          </label>
        </fieldset>

        <div className="mt-6 space-y-4">
          <ErrorText error={error} />
          {uploading && (
            <div>
              <div className="mb-1.5 flex justify-between text-xs text-mute">
                <span>{progress < 100 ? "Uploading…" : "Checking the file…"}</span>
                <span>{progress}%</span>
              </div>
              <ProgressBar value={progress} />
            </div>
          )}
          <div className="flex justify-end">
            <Button onClick={submit} busy={uploading} disabled={!file}>Upload and analyse</Button>
          </div>
        </div>
      </Card>
      <p className="mt-4 text-center text-xs text-mute">
        Your file is stored privately. Analysis uses the text only; nothing is published.
      </p>
    </div>
  );
}
