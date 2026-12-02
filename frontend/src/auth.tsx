import { createContext, useCallback, useContext, useMemo, useState, type ReactNode } from "react";
import { ApiError, api } from "./api";

const KEY = "stp.session";

interface Session {
  token: string;
  username: string;
  expiresAt: number; // epoch ms
}

function load(): Session | null {
  try {
    const raw = localStorage.getItem(KEY);
    if (!raw) return null;
    const s = JSON.parse(raw) as Session;
    return s.token && s.expiresAt > Date.now() ? s : null;
  } catch {
    return null;
  }
}

function save(s: Session | null) {
  try {
    if (s) localStorage.setItem(KEY, JSON.stringify(s));
    else localStorage.removeItem(KEY);
  } catch {
    /* storage unavailable (private mode): session lasts for this tab only */
  }
}

interface AuthValue {
  session: Session | null;
  notice: string | null;
  login: (username: string, password: string) => Promise<void>;
  register: (username: string, password: string) => Promise<void>;
  logout: (notice?: string) => void;
  /** Runs an authenticated API call; a 401 ends the session and sends the user to login. */
  call: <T>(fn: (token: string) => Promise<T>) => Promise<T>;
}

const AuthContext = createContext<AuthValue | null>(null);

export function AuthProvider({ children }: { children: ReactNode }) {
  const [session, setSession] = useState<Session | null>(load);
  const [notice, setNotice] = useState<string | null>(null);

  const logout = useCallback((msg?: string) => {
    save(null);
    setSession(null);
    setNotice(msg ?? null);
  }, []);

  const login = useCallback(async (username: string, password: string) => {
    const t = await api.login(username, password);
    const s = { token: t.access_token, username, expiresAt: Date.now() + t.expires_in * 1000 };
    save(s);
    setSession(s);
    setNotice(null);
  }, []);

  const register = useCallback(
    async (username: string, password: string) => {
      await api.register(username, password);
      await login(username, password);
    },
    [login],
  );

  const call = useCallback(
    async <T,>(fn: (token: string) => Promise<T>): Promise<T> => {
      const current = session ?? load();
      if (!current) {
        logout("Please log in.");
        throw new ApiError(401, "Not logged in");
      }
      try {
        return await fn(current.token);
      } catch (e) {
        if (e instanceof ApiError && e.status === 401) logout("Your session expired. Please log in again.");
        throw e;
      }
    },
    [session, logout],
  );

  const value = useMemo(
    () => ({ session, notice, login, register, logout, call }),
    [session, notice, login, register, logout, call],
  );
  return <AuthContext.Provider value={value}>{children}</AuthContext.Provider>;
}

export function useAuth(): AuthValue {
  const v = useContext(AuthContext);
  if (!v) throw new Error("useAuth outside AuthProvider");
  return v;
}
