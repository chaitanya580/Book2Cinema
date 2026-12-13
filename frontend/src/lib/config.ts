// Public configuration only. Never put provider API keys in NEXT_PUBLIC_* variables:
// every generation call happens on the backend.
export const API_URL = (process.env.NEXT_PUBLIC_API_URL || "http://localhost:8000").replace(/\/$/, "");
export const AUTH_MODE: "local" | "supabase" =
  process.env.NEXT_PUBLIC_AUTH_MODE === "supabase" ? "supabase" : "local";
export const SUPABASE_URL = process.env.NEXT_PUBLIC_SUPABASE_URL || "";
export const SUPABASE_ANON_KEY = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY || "";
export const CONTACT_EMAIL = process.env.NEXT_PUBLIC_CONTACT_EMAIL || "support@book2cinema.app";
