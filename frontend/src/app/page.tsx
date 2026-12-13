import Image from "next/image";
import Link from "next/link";
import {
  BookOpenText,
  Clapperboard,
  Film,
  Layers,
  Mic2,
  Music4,
  ShieldCheck,
  Sparkles,
  UsersRound,
  Wand2,
} from "lucide-react";
import { SiteFooter } from "@/components/brand";
import { DemoBanner } from "@/components/demo-banner";
import { LandingUploadDemo } from "@/components/landing-upload-demo";
import { SiteHeader } from "@/components/site-header";
import { LinkButton } from "@/components/ui";
import { STYLES } from "@/lib/format";

const STEPS = [
  {
    icon: BookOpenText,
    title: "Upload your book",
    text: "PDF, EPUB or DOCX. We read every chapter, not just the title, and map the characters, places and timeline.",
  },
  {
    icon: Wand2,
    title: "Customize your movie",
    text: "Pick a visual style, how faithful the adaptation should be, the aspect ratio, narration and subtitles. Review the cast, script and storyboard.",
  },
  {
    icon: Film,
    title: "Watch your story",
    text: "Production starts only after you approve the storyboard and the cost. You get a verified MP4 with subtitles to watch or download.",
  },
];

const FEATURES = [
  { icon: Layers, title: "Whole-book understanding", text: "Chapter-by-chapter analysis feeds a global story bible: plot, themes, timeline, locations and key dialogue." },
  { icon: UsersRound, title: "Consistent characters", text: "Each character gets a written profile and a reference portrait that guides every shot they appear in." },
  { icon: Clapperboard, title: "Editable screenplay & storyboard", text: "Every scene cites its source chapters. Edit dialogue, narration and shots, then approve scene by scene." },
  { icon: Mic2, title: "Voices, narration & subtitles", text: "Character voices and a narrator, with burned-in or side-car subtitles generated from the final timing." },
  { icon: Music4, title: "Score & sound design", text: "An original music bed, ducked under dialogue, plus ambient sound effects per scene." },
  { icon: ShieldCheck, title: "Private by default", text: "Your books and films are visible only to you. Nothing is published, and nothing expensive runs without your confirmation." },
];

const FAQ = [
  {
    q: "Can I upload any book I own?",
    a: "No. Owning a copy of a book does not give you the right to adapt it into a film. Upload only works that are in the public domain, that you wrote, or that you hold an adaptation licence for. You confirm this with every upload, and rights holders can report misuse.",
  },
  {
    q: "How long are the movies?",
    a: "Book2Cinema produces short adaptations of about 3–5 minutes. A full novel is condensed into its essential arc. Pick “faithful”, “condensed” or “cinematic” to control how strictly the film follows the text.",
  },
  {
    q: "What does it cost?",
    a: "You see an itemised estimate (video, voices, music, sound) before production and must confirm it. Credits are held when production starts, and anything unused is refunded automatically, including when a step fails.",
  },
  {
    q: "What is demo mode?",
    a: "When a server has no API key for a stage (for example video), that stage uses placeholder media that is clearly watermarked “DEMO PLACEHOLDER · NOT AI-GENERATED”, and the movie is labelled as a demo. We never present simulated media as AI-generated.",
  },
  {
    q: "Who can see my movies?",
    a: "Only you. Uploaded books and generated films are stored privately and served through short-lived signed links.",
  },
];

export default function LandingPage() {
  return (
    <>
      <DemoBanner />
      <SiteHeader />
      <main className="relative z-10">
        {/* Hero */}
        <section className="mx-auto grid max-w-6xl items-center gap-14 px-6 pb-20 pt-16 md:grid-cols-[1.15fr_1fr] md:pt-24">
          <div className="animate-rise">
            <p className="mb-5 inline-flex items-center gap-2 rounded-full border border-gold/30 bg-gold/5 px-3 py-1 text-xs font-semibold uppercase tracking-[0.18em] text-gold">
              <Sparkles className="size-3.5" aria-hidden /> Your imagination deserves a screen.
            </p>
            <h1 className="font-display text-5xl font-semibold leading-[1.02] text-paper md:text-7xl">
              Your favourite stories.{" "}
              <span className="italic text-gradient-gold">Reimagined as cinema.</span>
            </h1>
            <p className="mt-6 max-w-xl text-lg leading-relaxed text-soft">
              Upload a book you have the rights to adapt. Book2Cinema reads it cover to cover, casts the characters,
              writes the screenplay, storyboards every scene and produces a short film you can watch tonight.
            </p>
            <div className="mt-9 flex flex-wrap items-center gap-3">
              <LinkButton href="/signup?next=/new" className="px-7 py-3 text-base">
                <Clapperboard className="size-5" aria-hidden /> Create Your Movie
              </LinkButton>
              <LinkButton href="#how-it-works" variant="ghost">See how it works</LinkButton>
            </div>
          </div>
          <div className="animate-rise [animation-delay:150ms]">
            <LandingUploadDemo />
          </div>
        </section>

        {/* How it works */}
        <section id="how-it-works" className="scroll-mt-20 border-y border-line/60 bg-night/60 py-20">
          <div className="mx-auto max-w-6xl px-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">How it works</p>
            <h2 className="mt-2 font-display text-4xl font-semibold text-paper">From page to premiere in three acts.</h2>
            <ol className="mt-12 grid gap-6 md:grid-cols-3">
              {STEPS.map((s, i) => (
                <li key={s.title} className="relative rounded-2xl border border-line bg-panel/70 p-7">
                  <span className="absolute right-6 top-5 font-display text-6xl font-bold text-white/[0.04]">{i + 1}</span>
                  <s.icon className="size-7 text-gold" aria-hidden />
                  <h3 className="mt-5 font-display text-2xl text-paper">{s.title}</h3>
                  <p className="mt-2 text-sm leading-relaxed text-soft">{s.text}</p>
                </li>
              ))}
            </ol>
          </div>
        </section>

        {/* Example */}
        <section className="mx-auto max-w-6xl px-6 py-20">
          <div className="flex flex-col justify-between gap-4 md:flex-row md:items-end">
            <div>
              <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">Example</p>
              <h2 className="mt-2 font-display text-4xl font-semibold text-paper">The Elves and the Shoemaker</h2>
              <p className="mt-2 max-w-2xl text-soft">
                A public-domain fairy tale bundled with every account so you can try the full pipeline. These frames
                come from a <strong className="text-warn">demo-mode</strong> render: placeholder art, not
                AI-generated. With provider keys configured, the same storyboard drives real image and video models.
              </p>
            </div>
            <LinkButton href="/signup?next=/dashboard" variant="secondary">Try the demo project</LinkButton>
          </div>
          <div className="mt-10 grid gap-4 md:grid-cols-3">
            {[1, 2, 3].map((n) => (
              <figure key={n} className="overflow-hidden rounded-2xl border border-line bg-panel">
                <Image
                  src={`/examples/elves-${n}.jpg`}
                  alt={`Demo-mode storyboard frame ${n} from The Elves and the Shoemaker`}
                  width={640}
                  height={360}
                  className="aspect-video w-full object-cover"
                />
                <figcaption className="flex items-center justify-between px-4 py-3 text-xs text-mute">
                  <span>Scene {["1 · The Last Piece of Leather", "5 · Behind the Curtain", "7 · Christmas Eve"][n - 1]}</span>
                  <span className="rounded-full border border-warn/40 px-2 py-0.5 text-[10px] font-semibold uppercase tracking-wider text-warn">Demo</span>
                </figcaption>
              </figure>
            ))}
          </div>
        </section>

        {/* Styles */}
        <section id="styles" className="scroll-mt-20 border-y border-line/60 bg-night/60 py-20">
          <div className="mx-auto max-w-6xl px-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">Visual styles</p>
            <h2 className="mt-2 font-display text-4xl font-semibold text-paper">Six ways to see your story.</h2>
            <div className="mt-10 grid gap-4 sm:grid-cols-2 lg:grid-cols-3">
              {STYLES.map((s) => (
                <div key={s.id} className={`group relative overflow-hidden rounded-2xl border border-line bg-gradient-to-br ${s.gradient} p-6`}>
                  <div className="absolute inset-0 bg-[radial-gradient(circle_at_80%_10%,rgb(255_255_255/0.12),transparent_50%)]" />
                  <div className="relative">
                    <h3 className="font-display text-2xl text-paper">{s.label}</h3>
                    <p className="mt-2 text-sm text-paper/75">{s.blurb}</p>
                  </div>
                  <div className="relative mt-16 h-1 w-12 rounded-full bg-paper/40 transition-all group-hover:w-24" />
                </div>
              ))}
            </div>
          </div>
        </section>

        {/* Features */}
        <section className="mx-auto max-w-6xl px-6 py-20">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">Features</p>
          <h2 className="mt-2 font-display text-4xl font-semibold text-paper">A film crew that has read the whole book.</h2>
          <div className="mt-10 grid gap-x-10 gap-y-10 md:grid-cols-3">
            {FEATURES.map((f) => (
              <div key={f.title}>
                <f.icon className="size-6 text-gold" aria-hidden />
                <h3 className="mt-4 text-lg font-semibold text-paper">{f.title}</h3>
                <p className="mt-1.5 text-sm leading-relaxed text-soft">{f.text}</p>
              </div>
            ))}
          </div>
        </section>

        {/* Pricing */}
        <section id="pricing" className="scroll-mt-20 border-y border-line/60 bg-night/60 py-20">
          <div className="mx-auto max-w-6xl px-6">
            <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">Pricing</p>
            <h2 className="mt-2 font-display text-4xl font-semibold text-paper">Pay for what is generated. Nothing more.</h2>
            <p className="mt-3 max-w-2xl text-soft">
              Book2Cinema uses credits: 1 credit = US$0.01. Every production shows an itemised estimate before it
              starts. Unused credits are refunded automatically.
            </p>
            <div className="mt-10 grid gap-5 md:grid-cols-3">
              <div className="rounded-2xl border border-line bg-panel p-7">
                <h3 className="font-display text-2xl text-paper">Starter</h3>
                <p className="mt-1 text-sm text-mute">Every new account</p>
                <p className="mt-6 font-display text-5xl text-paper">500 <span className="text-lg text-mute">credits</span></p>
                <ul className="mt-6 space-y-2 text-sm text-soft">
                  <li>· Story analysis, cast and screenplay</li>
                  <li>· The bundled public-domain demo project</li>
                  <li>· Demo-mode productions are free</li>
                </ul>
              </div>
              <div className="rounded-2xl border border-gold/50 bg-gradient-to-b from-gold/10 to-panel p-7 shadow-[0_0_60px_-20px_rgb(227_178_87/0.5)]">
                <h3 className="font-display text-2xl text-paper">Per film</h3>
                <p className="mt-1 text-sm text-mute">Typical 4-minute adaptation</p>
                <p className="mt-6 font-display text-5xl text-paper">≈ 2,000–2,500 <span className="text-lg text-mute">credits</span></p>
                <ul className="mt-6 space-y-2 text-sm text-soft">
                  <li>· Image-to-video: 6 credits / second of footage</li>
                  <li>· Voices: 30 credits / 1,000 characters</li>
                  <li>· Score: 2 credits / second · Sound: 1 credit / second</li>
                </ul>
              </div>
              <div className="rounded-2xl border border-line bg-panel p-7">
                <h3 className="font-display text-2xl text-paper">Studios &amp; publishers</h3>
                <p className="mt-1 text-sm text-mute">Catalogue adaptations</p>
                <p className="mt-6 font-display text-5xl text-paper">Custom</p>
                <ul className="mt-6 space-y-2 text-sm text-soft">
                  <li>· Volume credit allocations</li>
                  <li>· Rights-holder verification</li>
                  <li>· Self-hosted provider contracts</li>
                </ul>
              </div>
            </div>
            <p className="mt-6 text-xs text-mute">
              Online payments are not enabled yet. Credits beyond the starter allowance are granted by an
              administrator. Estimates use provider list prices and may differ from your provider invoice.
            </p>
          </div>
        </section>

        {/* FAQ */}
        <section id="faq" className="mx-auto max-w-3xl scroll-mt-20 px-6 py-20">
          <p className="text-xs font-semibold uppercase tracking-[0.2em] text-gold">FAQ</p>
          <h2 className="mt-2 font-display text-4xl font-semibold text-paper">Questions, answered.</h2>
          <div className="mt-8 divide-y divide-line rounded-2xl border border-line bg-panel/60">
            {FAQ.map((f) => (
              <details key={f.q} className="group px-6 py-5">
                <summary className="flex cursor-pointer list-none items-center justify-between font-medium text-paper">
                  {f.q}
                  <span className="ml-4 text-gold transition group-open:rotate-45">+</span>
                </summary>
                <p className="mt-3 text-sm leading-relaxed text-soft">{f.a}</p>
              </details>
            ))}
          </div>
          <div className="mt-14 text-center">
            <LinkButton href="/signup?next=/new" className="px-7 py-3 text-base">Create Your Movie</LinkButton>
            <p className="mt-3 text-xs text-mute">
              Rights holder? <Link href="/copyright" className="underline hover:text-paper">Report a copyright concern</Link>.
            </p>
          </div>
        </section>
      </main>
      <SiteFooter />
    </>
  );
}
