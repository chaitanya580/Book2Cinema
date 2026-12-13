import { render, screen, waitFor } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";
import { JobProgress } from "@/components/job-progress";
import { AssetBadge, MovieStatusBadge } from "@/components/status";
import { ProgressBar } from "@/components/ui";
import type { Job } from "@/lib/types";

const job = (over: Partial<Job>): Job => ({
  id: "j", job_type: "analyze_story", stage: "s", status: "PROCESSING", progress: 40, message: "Reading chapter 2",
  error_message: null, retry_count: 0, max_retries: 3, book_id: null, movie_id: null, scene_id: null, parent_job_id: null,
  result: null, created_at: "", started_at: null, completed_at: null, ...over,
});

afterEach(() => vi.unstubAllGlobals());

describe("ProgressBar", () => {
  it("clamps and exposes the value", () => {
    render(<ProgressBar value={140} />);
    expect(screen.getByRole("progressbar")).toHaveAttribute("aria-valuenow", "100");
  });
});

describe("JobProgress", () => {
  it("shows progress and message", () => {
    render(<JobProgress job={job({})} />);
    expect(screen.getByText("Analysing the story")).toBeInTheDocument();
    expect(screen.getByText("40%")).toBeInTheDocument();
    expect(screen.getByText("Reading chapter 2")).toBeInTheDocument();
  });
  it("shows the error for failed jobs", () => {
    render(<JobProgress job={job({ status: "FAILED", error_message: "Provider quota exceeded" })} />);
    expect(screen.getByRole("alert")).toHaveTextContent("Provider quota exceeded");
  });
});

describe("DemoBanner", () => {
  it("names every simulated stage honestly", async () => {
    const stages = Object.fromEntries(
      ["story", "image", "video", "voice", "music", "sfx"].map((k) => [k, { provider: "x", model: null, simulated: k !== "story", requires: null }]),
    );
    vi.stubGlobal("fetch", vi.fn(async () => new Response(JSON.stringify({ auth_mode: "local", storage_backend: "local", ffmpeg: true, limits: {}, providers: { demo_mode: true, stages } }))));
    const { DemoBanner } = await import("@/components/demo-banner");
    render(<DemoBanner />);
    await waitFor(() => expect(screen.getByText(/Demo mode/)).toBeInTheDocument());
    expect(screen.getByRole("status")).toHaveTextContent("Demo mode");
    expect(document.body.textContent).toContain("video");
    expect(document.body.textContent).not.toContain("story analysis");
    expect(document.body.textContent).toContain("not AI-generated");
  });
});

describe("AssetBadge", () => {
  it("never labels a demo placeholder as AI-generated", () => {
    const { container, rerender } = render(<AssetBadge asset={{ is_simulated: true, provider: "demo" }} />);
    expect(container.textContent).toBe("Demo placeholder");
    rerender(<AssetBadge asset={{ is_simulated: false, provider: "replicate", model: "flux" }} />);
    expect(container.textContent).toBe("AI-generated · replicate");
    rerender(<AssetBadge asset={{ is_simulated: false, provider: "replicate" }} pending />);
    expect(container.textContent).toBe("Generating…");
    rerender(<AssetBadge asset={null} failed />);
    expect(container.textContent).toBe("Generation failed");
  });
});

describe("MovieStatusBadge", () => {
  it("says what kind of production a finished movie really is", () => {
    const { container, rerender } = render(<MovieStatusBadge status="completed" kind={{ kind: "demo_completed" }} />);
    expect(container.textContent).toBe("Demo completed");
    rerender(<MovieStatusBadge status="completed" kind={{ kind: "mixed_completed" }} />);
    expect(container.textContent).toBe("Completed · partly AI");
    rerender(<MovieStatusBadge status="completed" kind={{ kind: "ai_completed" }} />);
    expect(container.textContent).toBe("AI production completed");
    rerender(<MovieStatusBadge status="failed" kind={{ kind: "partially_completed" }} />);
    expect(container.textContent).toBe("Partially completed");
    // not finished: the plain pipeline status is shown
    rerender(<MovieStatusBadge status="producing" kind={{ kind: "in_progress" }} />);
    expect(container.textContent).not.toMatch(/completed/i);
  });
});
