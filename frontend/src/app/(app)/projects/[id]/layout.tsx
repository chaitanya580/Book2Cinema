import { ProjectProvider } from "@/components/project";

export default function ProjectLayout({ children }: { children: React.ReactNode }) {
  return <ProjectProvider>{children}</ProjectProvider>;
}
