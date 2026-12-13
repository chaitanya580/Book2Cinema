/** Mirrors the backend's password rule (backend/app/api/auth.py: SignupIn). */
export function passwordProblem(pw: string): string | null {
  if (pw.length < 8) return "Use at least 8 characters.";
  if (pw.length > 128) return "Use at most 128 characters.";
  if (/^\d+$/.test(pw) || /^[A-Za-z]+$/.test(pw) || ["password", "password1", "12345678"].includes(pw.toLowerCase()))
    return "Mix letters with numbers or symbols.";
  return null;
}

export const ACCEPTED_EXT = [".pdf", ".epub", ".docx"] as const;

export function bookFileProblem(file: File, maxMb: number): string | null {
  const name = file.name.toLowerCase();
  if (!ACCEPTED_EXT.some((e) => name.endsWith(e))) return "Upload a PDF, EPUB or DOCX file.";
  if (file.size === 0) return "This file is empty.";
  if (file.size > maxMb * 1024 * 1024) return `This file is larger than ${maxMb} MB.`;
  return null;
}
