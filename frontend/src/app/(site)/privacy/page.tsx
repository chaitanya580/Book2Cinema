import type { Metadata } from "next";
import { Prose } from "@/components/prose";
import { CONTACT_EMAIL } from "@/lib/config";

export const metadata: Metadata = { title: "Privacy policy" };

export default function PrivacyPage() {
  return (
    <Prose title="Privacy policy" updated="13 December 2026">
      <p>
        This policy explains what Book2Cinema stores, why, and who can see it. It is a template for the operator of
        this deployment. Have it reviewed by counsel before a public launch.
      </p>
      <h2>What we store</h2>
      <ul>
        <li><strong>Account data:</strong> your email, display name, role and credit balance.</li>
        <li><strong>Uploaded books:</strong> the original file and the extracted text, split into chapters.</li>
        <li><strong>Generated material:</strong> analyses, character profiles, screenplays, storyboards, media files and final movies.</li>
        <li><strong>Operational records:</strong> background-job status, provider usage and costs, and a hashed IP address with each rights declaration.</li>
      </ul>
      <h2>Who can see it</h2>
      <p>
        Your books and movies are private to your account. Files sit in private storage and are served only through
        short-lived signed links. Movies are never published by default. Administrators can see operational metadata
        (job status, costs, errors) to run the service and respond to copyright reports.
      </p>
      <h2>AI providers</h2>
      <p>
        To produce your movie, relevant excerpts of your book and the prompts derived from them are sent to the AI
        providers configured by the operator (for example Anthropic for text, Replicate for images and video, and
        ElevenLabs for audio). Each provider processes the data under its own terms. Application logs record job
        identifiers and errors, not book contents.
      </p>
      <h2>Deletion</h2>
      <p>Deleting a project removes the book, its text and every generated file from storage.</p>
      <h2>Contact</h2>
      <p>Questions: <a className="underline" href={`mailto:${CONTACT_EMAIL}`}>{CONTACT_EMAIL}</a>.</p>
    </Prose>
  );
}
