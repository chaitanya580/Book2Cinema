import type { Metadata } from "next";
import Link from "next/link";
import { Prose } from "@/components/prose";

export const metadata: Metadata = { title: "Terms of use" };

export default function TermsPage() {
  return (
    <Prose title="Terms of use" updated="13 December 2026">
      <p>These terms are a starting template for the operator of this deployment and should be reviewed by counsel.</p>
      <h2>Your content and adaptation rights</h2>
      <p>
        You may upload only works you have the legal right to adapt into an audiovisual work: works in the public
        domain in your jurisdiction, works you own, or works you are licensed or authorised to adapt.
        <strong> Owning a copy of a book, physical or digital, does not grant film adaptation rights.</strong> You
        confirm your rights basis with every upload, and we record that declaration.
      </p>
      <h2>Generated movies</h2>
      <p>
        Movies are private to your account and are not published by Book2Cinema. You are responsible for how you use
        or share them. AI-generated output may be imperfect or resemble existing material, so review it before any
        use.
      </p>
      <h2>Demo mode</h2>
      <p>
        When a stage has no AI provider configured, it uses clearly labelled placeholder media. Such movies are marked
        as demo renders and are not presented as AI-generated.
      </p>
      <h2>Credits</h2>
      <p>
        Production costs are estimated in credits before you confirm. Credits are held when production starts and
        unused credits are refunded. Credits have no cash value.
      </p>
      <h2>Takedowns</h2>
      <p>
        We respond to good-faith copyright reports and may disable books and movies that infringe. File a report at{" "}
        <Link className="underline" href="/copyright">/copyright</Link>.
      </p>
    </Prose>
  );
}
