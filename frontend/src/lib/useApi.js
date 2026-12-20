import { useCallback, useEffect, useState } from "react";
import { api } from "./api";

/** Load a GET endpoint. Returns { data, error, loading, reload }. */
export function useApi(path, deps = []) {
  const [state, setState] = useState({ data: null, error: null, loading: true });
  const load = useCallback(async () => {
    if (!path) { setState({ data: null, error: null, loading: false }); return; }   // null path = do not fetch
    setState((s) => ({ ...s, loading: true, error: null }));
    try { setState({ data: await api(path), error: null, loading: false }); }
    catch (e) { setState({ data: null, error: e, loading: false }); }
  }, [path]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => { load(); }, [load, ...deps]); // eslint-disable-line react-hooks/exhaustive-deps
  useEffect(() => {                                   // refetch when another page changes stored data
    window.addEventListener("flowpilot:data", load);
    return () => window.removeEventListener("flowpilot:data", load);
  }, [load]);
  return { ...state, reload: load };
}
