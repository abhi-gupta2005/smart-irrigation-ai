"use client";

import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, tokens } from "./api";
import type { SystemStatus, User } from "./types";

interface AuthState {
  user: User | null;
  loading: boolean;
  system: SystemStatus | null;
  login: (email: string, password: string) => Promise<void>;
  logout: () => Promise<void>;
  setSession: (access: string, refresh: string, user: User) => void;
  refreshUser: () => Promise<void>;
}

const AuthContext = createContext<AuthState | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [system, setSystem] = useState<SystemStatus | null>(null);

  const refreshUser = useCallback(async () => {
    if (!tokens.access) {
      setUser(null);
      return;
    }
    try {
      setUser(await api.get<User>("/auth/me"));
    } catch {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    refreshUser().finally(() => setLoading(false));
    api.get<SystemStatus>("/system/status", false).then(setSystem).catch(() => setSystem(null));
    const onLogout = () => setUser(null);
    window.addEventListener("si:logout", onLogout);
    return () => window.removeEventListener("si:logout", onLogout);
  }, [refreshUser]);

  const setSession = useCallback((access: string, refresh: string, nextUser: User) => {
    tokens.set(access, refresh);
    setUser(nextUser);
  }, []);

  const login = useCallback(async (email: string, password: string) => {
    const body = await api.post<{ access_token: string; refresh_token: string; user: User }>(
      "/auth/login", { email, password }, false);
    setSession(body.access_token, body.refresh_token, body.user);
  }, [setSession]);

  const logout = useCallback(async () => {
    try {
      await api.post("/auth/logout", { refresh_token: tokens.refresh });
    } catch { /* the session is cleared locally either way */ }
    tokens.clear();
    setUser(null);
  }, []);

  const value = useMemo(() => ({ user, loading, system, login, logout, setSession, refreshUser }),
    [user, loading, system, login, logout, setSession, refreshUser]);
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthState {
  const ctx = useContext(AuthContext);
  if (!ctx) throw new Error("useAuth must be used inside <AuthProvider>");
  return ctx;
}
