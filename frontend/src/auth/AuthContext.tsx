import { createContext, useCallback, useContext, useEffect, useMemo, useState, type ReactNode } from "react";
import { Navigate, useLocation } from "react-router-dom";
import { api, setUnauthorizedHandler, tokenStore } from "../api/client";

export type Role = "ADMIN" | "FACULTY" | "STUDENT" | "STAFF";
export type Portal = "admin" | "staff" | "hod" | "faculty" | "student";
export interface Me {
  id: number; name: string; email: string; role: Role; department: string | null;
  is_hod: boolean; is_dean: boolean; is_phd: boolean; is_principal: boolean; usn?: string | null; srn?: string | null;
}
interface Ctx {
  user: Me | null; loading: boolean;
  login: (email: string, password: string, portal?: Portal) => Promise<string>;
  logout: () => void;
}
const AuthCtx = createContext<Ctx | null>(null);
export const homeFor = (role: Role): string => ({ ADMIN: "/admin", FACULTY: "/faculty", STUDENT: "/student", STAFF: "/staff" })[role];

export function AuthProvider({ children }: { children: ReactNode }) {
  const [user, setUser] = useState<Me | null>(null);
  const [loading, setLoading] = useState<boolean>(!!tokenStore.get());

  const logout = useCallback(() => { tokenStore.clear(); setUser(null); }, []);
  useEffect(() => { setUnauthorizedHandler(logout); }, [logout]);
  useEffect(() => {
    if (!tokenStore.get()) return;
    api<Me>("/auth/me").then(setUser).catch(logout).finally(() => setLoading(false));
  }, [logout]);

  const login = useCallback(async (email: string, password: string, portal?: Portal) => {
    const out = await api<{ access_token: string; redirect: string }>("/auth/login", { method: "POST", json: { email, password, ...(portal ? { portal } : {}) } });
    tokenStore.set(out.access_token);
    setUser(await api<Me>("/auth/me"));
    return out.redirect;
  }, []);

  const value = useMemo(() => ({ user, loading, login, logout }), [user, loading, login, logout]);
  return <AuthCtx.Provider value={value}>{children}</AuthCtx.Provider>;
}

export function useAuth(): Ctx {
  const c = useContext(AuthCtx);
  if (!c) throw new Error("useAuth outside AuthProvider");
  return c;
}

/** Route guard: must be logged in; optional role whitelist (wrong role is sent to its own home). */
export function RequireAuth({ roles, children }: { roles?: Role[]; children: ReactNode }) {
  const { user, loading } = useAuth();
  const loc = useLocation();
  if (loading) return <p role="status" className="p-6 text-ink-muted">Loading…</p>;
  if (!user) return <Navigate to={loc.pathname.startsWith("/admin") ? "/admin-login" : "/login"} replace state={{ from: loc.pathname }} />;
  if (roles && !roles.includes(user.role)) return <Navigate to={homeFor(user.role)} replace />;
  return <>{children}</>;
}
