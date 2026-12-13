"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { api, UNAUTHORIZED_EVENT } from "./api";
import { AUTH_MODE } from "./config";
import { getSupabase, readLocalSession, writeLocalSession } from "./session";
import type { Profile } from "./types";

interface LocalAuthResponse {
  access_token: string;
  expires_at: number;
  user: Profile;
}

interface AuthCtx {
  user: Profile | null;
  loading: boolean;
  signIn(email: string, password: string): Promise<void>;
  signUp(email: string, password: string, displayName: string): Promise<{ needsConfirmation: boolean }>;
  signOut(): Promise<void>;
  requestReset(email: string): Promise<{ message: string; devResetUrl?: string }>;
  resetPassword(token: string | null, password: string): Promise<void>;
  refresh(): Promise<void>;
}

const Ctx = createContext<AuthCtx | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Profile | null>(null);
  const [loading, setLoading] = useState(true);

  const refresh = useCallback(async () => {
    try {
      setUser(await api<Profile>("/api/me"));
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    (async () => {
      const hasSession =
        AUTH_MODE === "supabase" ? !!(await getSupabase().auth.getSession()).data.session : !!readLocalSession();
      if (hasSession) await refresh();
      if (active) setLoading(false);
    })();
    const onUnauthorized = () => {
      writeLocalSession(null);
      setUser(null);
    };
    window.addEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
    let unsub: (() => void) | undefined;
    if (AUTH_MODE === "supabase") {
      const { data } = getSupabase().auth.onAuthStateChange((event) => {
        if (event === "SIGNED_OUT") setUser(null);
      });
      unsub = () => data.subscription.unsubscribe();
    }
    return () => {
      active = false;
      window.removeEventListener(UNAUTHORIZED_EVENT, onUnauthorized);
      unsub?.();
    };
  }, [refresh]);

  const value = useMemo<AuthCtx>(
    () => ({
      user,
      loading,
      refresh,
      async signIn(email, password) {
        if (AUTH_MODE === "supabase") {
          const { error } = await getSupabase().auth.signInWithPassword({ email, password });
          if (error) throw new Error(error.message);
        } else {
          const r = await api<LocalAuthResponse>("/api/auth/login", { body: { email, password }, auth: false });
          writeLocalSession({ access_token: r.access_token, expires_at: r.expires_at });
        }
        await refresh();
      },
      async signUp(email, password, displayName) {
        if (AUTH_MODE === "supabase") {
          const { data, error } = await getSupabase().auth.signUp({
            email,
            password,
            options: { data: { display_name: displayName }, emailRedirectTo: `${window.location.origin}/login` },
          });
          if (error) throw new Error(error.message);
          if (!data.session) return { needsConfirmation: true };
        } else {
          const r = await api<LocalAuthResponse>("/api/auth/signup", {
            body: { email, password, display_name: displayName },
            auth: false,
          });
          writeLocalSession({ access_token: r.access_token, expires_at: r.expires_at });
        }
        await refresh();
        return { needsConfirmation: false };
      },
      async signOut() {
        try {
          await api("/api/auth/logout", { method: "POST" });
        } catch {
          /* the token may already be invalid */
        }
        if (AUTH_MODE === "supabase") await getSupabase().auth.signOut();
        writeLocalSession(null);
        setUser(null);
      },
      async requestReset(email) {
        if (AUTH_MODE === "supabase") {
          const { error } = await getSupabase().auth.resetPasswordForEmail(email, {
            redirectTo: `${window.location.origin}/reset-password`,
          });
          if (error) throw new Error(error.message);
          return { message: "If an account exists for that email, a reset link has been sent." };
        }
        const r = await api<{ message: string; dev_reset_url?: string }>("/api/auth/forgot-password", {
          body: { email },
          auth: false,
        });
        return { message: r.message, devResetUrl: r.dev_reset_url };
      },
      async resetPassword(token, password) {
        if (AUTH_MODE === "supabase") {
          // supabase-js has already exchanged the recovery link for a session (detectSessionInUrl).
          const { error } = await getSupabase().auth.updateUser({ password });
          if (error) throw new Error(error.message);
          return;
        }
        if (!token) throw new Error("This reset link is missing its token.");
        await api("/api/auth/reset-password", { body: { token, password }, auth: false });
      },
    }),
    [user, loading, refresh],
  );

  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}

export function useAuth(): AuthCtx {
  const v = useContext(Ctx);
  if (!v) throw new Error("useAuth must be used inside <AuthProvider>");
  return v;
}
