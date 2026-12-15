"use client";
import { useInfiniteQuery, useQuery } from "@tanstack/react-query";
import { api } from "./api";
import type { Page } from "./types";

export function useResource<T>(path: string, poll = true, enabled = true) {
  return useQuery({
    queryKey: [path],
    queryFn: ({ signal }) => api<T>(path, { signal }),
    refetchInterval: poll ? 30_000 : false,
    refetchIntervalInBackground: false,
    refetchOnWindowFocus: poll,
    enabled,
  });
}
export function usePages<T>(path: string) {
  return useInfiniteQuery({
    queryKey: [path],
    initialPageParam: "",
    queryFn: async ({ pageParam, signal }) =>
      (
        await api<Page<T>>(
          `${path}${path.includes("?") ? "&" : "?"}limit=20${pageParam ? `&cursor=${encodeURIComponent(pageParam)}` : ""}`,
          { signal },
        )
      ).data,
    getNextPageParam: (page) => page.nextCursor || undefined,
    refetchInterval: 30_000,
    refetchIntervalInBackground: false,
  });
}
