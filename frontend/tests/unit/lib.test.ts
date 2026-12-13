import { describe, expect, it } from "vitest";
import { bytes, credits, duration, styleLabel } from "@/lib/format";
import { safeNext } from "@/lib/safe-next";
import { bookFileProblem, passwordProblem } from "@/lib/validation";

describe("safeNext", () => {
  it("allows same-site paths", () => expect(safeNext("/projects/1")).toBe("/projects/1"));
  it.each(["https://evil.example", "//evil.example", "/\\evil", "", null])("rejects %s", (v) => expect(safeNext(v)).toBe("/dashboard"));
});

describe("passwordProblem", () => {
  it("accepts mixed passwords", () => expect(passwordProblem("cinema-2026")).toBeNull());
  it.each(["short1", "12345678", "onlyletters", "Password1".toLowerCase()])("rejects %s", (p) => expect(passwordProblem(p)).not.toBeNull());
});

describe("bookFileProblem", () => {
  const f = (name: string, size: number) => new File([new Uint8Array(size)], name);
  it("accepts pdf/epub/docx", () => {
    for (const n of ["a.pdf", "b.EPUB", "c.docx"]) expect(bookFileProblem(f(n, 10), 25)).toBeNull();
  });
  it("rejects other types, empty and oversized files", () => {
    expect(bookFileProblem(f("a.txt", 10), 25)).toMatch(/PDF, EPUB or DOCX/);
    expect(bookFileProblem(f("a.pdf", 0), 25)).toMatch(/empty/);
    expect(bookFileProblem(f("a.pdf", 2 * 1024 * 1024 + 1), 2)).toMatch(/larger/);
  });
});

describe("format", () => {
  it("formats values", () => {
    expect(credits(1)).toBe("1 credit");
    expect(credits(2500)).toBe("2,500 credits");
    expect(duration(200.6)).toBe("3:21");
    expect(bytes(1536)).toBe("1.5 KB");
    expect(styleLabel("anime")).toBe("Anime");
  });
});
