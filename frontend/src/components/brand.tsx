import Link from "next/link";
import { CONTACT_EMAIL } from "@/lib/config";

export function Logo({ className = "" }: { className?: string }) {
  return (
    <Link href="/" className={`group inline-flex items-center gap-2.5 ${className}`} aria-label="Book2Cinema home">
      <svg viewBox="0 0 32 32" className="size-7" aria-hidden>
        <defs>
          <linearGradient id="lg" x1="0" x2="1" y1="0" y2="1">
            <stop offset="0" stopColor="#f4d394" />
            <stop offset="1" stopColor="#d9653b" />
          </linearGradient>
        </defs>
        <path d="M4 7.5c3.5-1.6 7-1.6 11 .6v17c-4-2.2-7.5-2.2-11-.6z" fill="url(#lg)" opacity=".9" />
        <path d="M17 8.1c2.2-1.2 4.3-1.7 6.4-1.6V24c-2.1-.1-4.2.4-6.4 1.6z" fill="#e3b257" opacity=".45" />
        <path d="m22.5 12.5 6.5-3.5v14l-6.5-3.5z" fill="#f3efe6" />
      </svg>
      <span className="font-display text-lg font-semibold tracking-tight text-paper">
        Book<span className="text-gold">2</span>Cinema
      </span>
    </Link>
  );
}

export function SiteFooter() {
  return (
    <footer className="relative z-10 mt-24 border-t border-line/70 bg-night/60">
      <div className="mx-auto grid max-w-6xl gap-10 px-6 py-12 md:grid-cols-4">
        <div className="md:col-span-2">
          <Logo />
          <p className="mt-3 max-w-sm text-sm text-mute">Your imagination deserves a screen.</p>
          <p className="mt-6 text-xs text-mute">
            Book2Cinema only adapts works you have the right to adapt. Owning a copy of a book does not grant film
            adaptation rights.
          </p>
        </div>
        <div className="text-sm">
          <p className="mb-3 font-semibold text-paper">Product</p>
          <ul className="space-y-2 text-mute">
            <li><Link className="hover:text-paper" href="/#how-it-works">How it works</Link></li>
            <li><Link className="hover:text-paper" href="/#pricing">Pricing</Link></li>
            <li><Link className="hover:text-paper" href="/#faq">FAQ</Link></li>
            <li><Link className="hover:text-paper" href="/signup">Create an account</Link></li>
          </ul>
        </div>
        <div className="text-sm">
          <p className="mb-3 font-semibold text-paper">Legal</p>
          <ul className="space-y-2 text-mute">
            <li><Link className="hover:text-paper" href="/copyright">Copyright &amp; takedown</Link></li>
            <li><Link className="hover:text-paper" href="/privacy">Privacy policy</Link></li>
            <li><Link className="hover:text-paper" href="/terms">Terms of use</Link></li>
            <li><a className="hover:text-paper" href={`mailto:${CONTACT_EMAIL}`}>Contact</a></li>
          </ul>
        </div>
      </div>
      <div className="border-t border-line/60 py-5 text-center text-xs text-mute">
        © {2026} Book2Cinema. All rights reserved.
      </div>
    </footer>
  );
}
