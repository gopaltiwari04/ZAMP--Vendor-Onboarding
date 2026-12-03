"use client";

import {
  createContext,
  useCallback,
  useContext,
  useEffect,
  useState,
} from "react";
import { authLogout, fetchHealth, fetchMe } from "@/lib/api";
import type { HealthResponse, UserOut } from "@/lib/types";

interface AuthContextValue {
  user: UserOut | null;
  setUser: (user: UserOut | null) => void;
  loading: boolean;
  health: HealthResponse | null;
  healthErr: string | null;
  refreshAuth: () => Promise<UserOut | null>;
  logout: () => Promise<void>;
}

const AuthContext = createContext<AuthContextValue | null>(null);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<UserOut | null>(null);
  const [loading, setLoading] = useState(true);
  const [health, setHealth] = useState<HealthResponse | null>(null);
  const [healthErr, setHealthErr] = useState<string | null>(null);

  const refreshAuth = useCallback(async (): Promise<UserOut | null> => {
    try {
      const me = await fetchMe();
      setUser(me);
      return me;
    } catch {
      setUser(null);
      return null;
    }
  }, []);

  const logout = useCallback(async () => {
    try {
      await authLogout();
    } finally {
      setUser(null);
    }
  }, []);

  useEffect(() => {
    let active = true;
    const init = async () => {
      try {
        const [me, h] = await Promise.all([
          fetchMe().catch(() => null),
          fetchHealth().catch((err) => {
            if (active) {
              setHealthErr(err instanceof Error ? err.message : "Backend offline");
            }
            return null;
          }),
        ]);
        if (!active) return;
        setUser(me);
        if (h) {
          setHealth(h);
          setHealthErr(null);
        }
      } finally {
        if (active) setLoading(false);
      }
    };
    init();

    const pollHealth = async () => {
      try {
        const res = await fetchHealth();
        if (active) {
          setHealth(res);
          setHealthErr(null);
        }
      } catch (err) {
        if (active) {
          setHealthErr(err instanceof Error ? err.message : "Backend offline");
        }
      }
    };
    const id = setInterval(pollHealth, 15000);
    return () => {
      active = false;
      clearInterval(id);
    };
  }, []);

  return (
    <AuthContext.Provider
      value={{
        user,
        setUser,
        loading,
        health,
        healthErr,
        refreshAuth,
        logout,
      }}
    >
      {children}
    </AuthContext.Provider>
  );
}

export function useAuth(): AuthContextValue {
  const ctx = useContext(AuthContext);
  if (!ctx) {
    throw new Error("useAuth must be used within AuthProvider");
  }
  return ctx;
}
