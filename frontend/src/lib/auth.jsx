import { createContext, useCallback, useContext, useEffect, useMemo, useState } from "react";
import { api, tokenStore } from "./api";

const Ctx = createContext(null);
export const useAuth = () => useContext(Ctx);

export function AuthProvider({ children }) {
  const [me, setMe] = useState(null);
  const [loading, setLoading] = useState(!!tokenStore.get());

  const refresh = useCallback(async () => {
    if (!tokenStore.get()) { setMe(null); setLoading(false); return null; }
    try { const m = await api("/api/me"); setMe(m); return m; }
    catch { tokenStore.clear(); setMe(null); return null; }
    finally { setLoading(false); }
  }, []);

  useEffect(() => { refresh(); }, [refresh]);

  const login = useCallback(async (token) => { tokenStore.set(token); setLoading(true); const m = await refresh(); if (!m) throw new Error("That token was not accepted."); return m; }, [refresh]);
  const logout = useCallback(() => { tokenStore.clear(); setMe(null); }, []);
  const value = useMemo(() => ({ me, loading, login, logout, refresh }), [me, loading, login, logout, refresh]);
  return <Ctx.Provider value={value}>{children}</Ctx.Provider>;
}
