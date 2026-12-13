import { LinkButton } from "@/components/ui";

export default function NotFound() {
  return (
    <main className="relative z-10 flex min-h-screen flex-col items-center justify-center px-6 text-center">
      <p className="font-display text-8xl text-gradient-gold">404</p>
      <p className="mt-4 font-display text-2xl text-paper">This reel is missing.</p>
      <p className="mt-2 text-mute">The page does not exist, or you do not have access to it.</p>
      <LinkButton href="/" className="mt-8">Back to the lobby</LinkButton>
    </main>
  );
}
