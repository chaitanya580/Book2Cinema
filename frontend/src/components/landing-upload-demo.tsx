"use client";

import { useRouter } from "next/navigation";
import { useRef, useState } from "react";
import { FileText, UploadCloud } from "lucide-react";
import { useAuth } from "@/lib/auth";

const OK = [".pdf", ".epub", ".docx"];

/** A real drop zone: it checks the file type locally, then hands off to sign-up or the upload page. */
export function LandingUploadDemo() {
  const { user } = useAuth();
  const router = useRouter();
  const [file, setFile] = useState<File | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [over, setOver] = useState(false);
  const input = useRef<HTMLInputElement>(null);

  function pick(f: File | undefined) {
    if (!f) return;
    const ok = OK.some((ext) => f.name.toLowerCase().endsWith(ext));
    setError(ok ? null : "Book2Cinema reads PDF, EPUB and DOCX files.");
    setFile(ok ? f : null);
  }

  return (
    <div className="relative rounded-3xl border border-line bg-panel/70 p-2 shadow-2xl shadow-black/60 backdrop-blur">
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
        className={`flex flex-col items-center rounded-2xl border-2 border-dashed px-6 py-10 text-center transition ${
          over ? "border-gold bg-gold/5" : "border-line"
        }`}
      >
        {file ? (
          <>
            <FileText className="size-10 text-gold" aria-hidden />
            <p className="mt-3 font-medium text-paper">{file.name}</p>
            <p className="mt-1 text-sm text-mute">
              Looks good. {user ? "Continue to upload it to your studio." : "Create a free account to upload it."}
            </p>
            <button
              onClick={() => router.push(user ? "/new" : "/signup?next=/new")}
              className="mt-5 rounded-full bg-gold px-5 py-2.5 text-sm font-semibold text-ink hover:bg-gold-2"
            >
              {user ? "Continue to upload" : "Create account to continue"}
            </button>
          </>
        ) : (
          <>
            <UploadCloud className="size-10 text-gold" aria-hidden />
            <p className="mt-3 font-medium text-paper">Drop your book here</p>
            <p className="mt-1 text-sm text-mute">PDF, EPUB or DOCX · only works you have the right to adapt</p>
            <button
              onClick={() => input.current?.click()}
              className="mt-5 rounded-full border border-line bg-panel-2 px-5 py-2.5 text-sm font-semibold text-paper hover:border-gold/50"
            >
              Choose a file
            </button>
            <input
              ref={input}
              type="file"
              accept=".pdf,.epub,.docx"
              className="sr-only"
              aria-label="Choose a book file"
              onChange={(e) => pick(e.target.files?.[0])}
            />
          </>
        )}
        {error && <p className="mt-3 text-sm text-bad">{error}</p>}
      </div>
    </div>
  );
}
