"use client";

import clsx from "clsx";
import Link from "next/link";
import { usePathname, useRouter } from "next/navigation";
import { useEffect, useRef, type ReactNode } from "react";
import { Coins, LayoutGrid, LogOut, Plus, Shield, UserRound } from "lucide-react";
import { useAuth } from "@/lib/auth";
import { credits } from "@/lib/format";
import { Logo } from "./brand";
import { DemoBanner } from "./demo-banner";
import { Spinner } from "./ui";

/** Client-side route protection. The API enforces auth and ownership on every request regardless. */
export function AppShell({ children }: { children: ReactNode }) {
  const { user, loading, signOut } = useAuth();
  const router = useRouter();
  const pathname = usePathname();
  const signingOut = useRef(false);

  useEffect(() => {
    if (!loading && !user && !signingOut.current) router.replace(`/login?next=${encodeURIComponent(pathname)}`);
  }, [loading, user, router, pathname]);

  if (loading || !user) {
    return (
      <div className="flex min-h-screen items-center justify-center">
        <Spinner label="Opening your studio…" />
      </div>
    );
  }

  const nav = [
    { href: "/dashboard", label: "Movies", icon: LayoutGrid },
    { href: "/new", label: "New movie", icon: Plus },
    ...(user.role === "admin" ? [{ href: "/admin", label: "Admin", icon: Shield }] : []),
  ];

  return (
    <>
      <DemoBanner />
      <header className="sticky top-0 z-30 border-b border-line/60 bg-ink/80 backdrop-blur-xl">
        <div className="mx-auto flex h-16 max-w-7xl items-center gap-6 px-5">
          <Logo />
          <nav className="flex items-center gap-1" aria-label="Studio">
            {nav.map((n) => {
              const active = pathname === n.href || (n.href !== "/dashboard" && pathname.startsWith(n.href));
              return (
                <Link
                  key={n.href}
                  href={n.href}
                  className={clsx(
                    "inline-flex items-center gap-1.5 rounded-full px-3.5 py-1.5 text-sm transition",
                    active ? "bg-white/10 text-paper" : "text-mute hover:text-paper",
                  )}
                >
                  <n.icon className="size-4" aria-hidden />
                  <span className="hidden sm:inline">{n.label}</span>
                </Link>
              );
            })}
          </nav>
          <div className="ml-auto flex items-center gap-2">
            <span
              className="hidden items-center gap-1.5 rounded-full border border-line px-3 py-1 text-xs text-soft sm:inline-flex"
              title="1 credit = US$0.01"
              data-testid="credit-balance"
            >
              <Coins className="size-3.5 text-gold" aria-hidden />
              {credits(user.credits_balance)}
            </span>
            <Link href="/profile" className="rounded-full p-2 text-mute hover:bg-white/5 hover:text-paper" aria-label="Profile">
              <UserRound className="size-4" />
            </Link>
            <button
              onClick={async () => {
                signingOut.current = true;
                await signOut();
                router.replace("/");
              }}
              className="rounded-full p-2 text-mute hover:bg-white/5 hover:text-paper"
              aria-label="Sign out"
              title="Sign out"
            >
              <LogOut className="size-4" />
            </button>
          </div>
        </div>
      </header>
      <main className="relative z-10 mx-auto w-full max-w-7xl flex-1 px-5 py-10">{children}</main>
    </>
  );
}
