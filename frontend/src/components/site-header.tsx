"use client";

import Link from "next/link";
import { useAuth } from "@/lib/auth";
import { Logo } from "./brand";
import { LinkButton } from "./ui";

export function SiteHeader() {
  const { user, loading } = useAuth();
  return (
    <header className="sticky top-0 z-30 border-b border-line/50 bg-ink/70 backdrop-blur-xl">
      <div className="mx-auto flex h-16 max-w-6xl items-center justify-between px-6">
        <Logo />
        <nav className="hidden items-center gap-7 text-sm text-soft md:flex" aria-label="Main">
          <Link href="/#how-it-works" className="hover:text-paper">How it works</Link>
          <Link href="/#styles" className="hover:text-paper">Styles</Link>
          <Link href="/#pricing" className="hover:text-paper">Pricing</Link>
          <Link href="/#faq" className="hover:text-paper">FAQ</Link>
        </nav>
        <div className="flex items-center gap-2">
          {loading ? (
            <span className="h-9 w-28" />
          ) : user ? (
            <LinkButton href="/dashboard">Open studio</LinkButton>
          ) : (
            <>
              <Link href="/login" className="px-3 text-sm font-medium text-soft hover:text-paper">Sign in</Link>
              <LinkButton href="/signup">Get started</LinkButton>
            </>
          )}
        </div>
      </div>
    </header>
  );
}
