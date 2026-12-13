import { SiteFooter } from "@/components/brand";
import { SiteHeader } from "@/components/site-header";

export default function SiteLayout({ children }: { children: React.ReactNode }) {
  return (
    <>
      <SiteHeader />
      <main className="relative z-10 mx-auto w-full max-w-3xl px-6 py-16">{children}</main>
      <SiteFooter />
    </>
  );
}
