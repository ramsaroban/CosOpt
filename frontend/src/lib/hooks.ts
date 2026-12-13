import { useCallback, useEffect, useRef, useState } from "react";

export function useApi<T>(loader: () => Promise<T>, deps: unknown[] = []) {
  const [data, setData] = useState<T | null>(null);
  const [error, setError] = useState<string | null>(null);
  const [loading, setLoading] = useState(true);
  const loaderRef = useRef(loader);
  loaderRef.current = loader;

  const reload = useCallback(async () => {
    setLoading(true);
    try {
      setData(await loaderRef.current());
      setError(null);
    } catch (err) {
      setError(err instanceof Error ? err.message : String(err));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void reload();
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, deps);

  return { data, error, loading, reload, setData };
}

export function useHashRoute(): [string, string | null, (page: string, param?: string | number | null) => void] {
  const parse = () => {
    const [page, param] = window.location.hash.replace(/^#\/?/, "").split("/");
    return [page || "overview", param ?? null] as const;
  };
  const [route, setRoute] = useState(parse);
  useEffect(() => {
    const onChange = () => setRoute(parse());
    window.addEventListener("hashchange", onChange);
    return () => window.removeEventListener("hashchange", onChange);
  }, []);
  const navigate = useCallback((page: string, param?: string | number | null) => {
    window.location.hash = `/${page}${param !== undefined && param !== null ? `/${param}` : ""}`;
  }, []);
  return [route[0], route[1], navigate];
}
