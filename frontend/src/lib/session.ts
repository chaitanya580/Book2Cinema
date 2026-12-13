// Token storage for both auth modes. In "supabase" mode supabase-js owns the session;
// in "local" mode (self-hosted / development) the backend issues a signed JWT.
import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { AUTH_MODE, SUPABASE_ANON_KEY, SUPABASE_URL } from "./config";

const LOCAL_KEY = "b2c.session";

let supabase: SupabaseClient | null = null;

export function getSupabase(): SupabaseClient {
  if (!supabase) {
    if (!SUPABASE_URL || !SUPABASE_ANON_KEY) {
      throw new Error("Supabase auth is enabled but NEXT_PUBLIC_SUPABASE_URL / NEXT_PUBLIC_SUPABASE_ANON_KEY are not set.");
    }
    supabase = createClient(SUPABASE_URL, SUPABASE_ANON_KEY, {
      auth: { persistSession: true, autoRefreshToken: true, detectSessionInUrl: true },
    });
  }
  return supabase;
}

interface LocalSession {
  access_token: string;
  expires_at: number;
}

export function readLocalSession(): LocalSession | null {
  if (typeof window === "undefined") return null;
  try {
    const raw = window.localStorage.getItem(LOCAL_KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as LocalSession;
    if (!s.access_token || (s.expires_at && s.expires_at * 1000 < Date.now())) {
      window.localStorage.removeItem(LOCAL_KEY);
      return null;
    }
    return s;
  } catch {
    return null;
  }
}

export function writeLocalSession(s: LocalSession | null) {
  if (typeof window === "undefined") return;
  if (s) window.localStorage.setItem(LOCAL_KEY, JSON.stringify(s));
  else window.localStorage.removeItem(LOCAL_KEY);
}

export async function getAccessToken(): Promise<string | null> {
  if (AUTH_MODE === "supabase") {
    const { data } = await getSupabase().auth.getSession();
    return data.session?.access_token ?? null;
  }
  return readLocalSession()?.access_token ?? null;
}
