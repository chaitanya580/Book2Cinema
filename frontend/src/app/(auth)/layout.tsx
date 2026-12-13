import { Suspense } from "react";
import { Logo } from "@/components/brand";
import { Spinner } from "@/components/ui";

export default function AuthLayout({ children }: { children: React.ReactNode }) {
  return (
    <main className="relative z-10 flex min-h-screen flex-col items-center justify-center px-4 py-16">
      <Logo className="mb-10" />
      <div className="w-full max-w-md rounded-3xl border border-line bg-panel/80 p-8 shadow-2xl shadow-black/50 backdrop-blur">
        <Suspense fallback={<Spinner label="Loading…" />}>{children}</Suspense>
      </div>
    </main>
  );
}
