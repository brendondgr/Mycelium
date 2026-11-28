"use client";

import { useMutation, useQuery, useQueryClient } from "@tanstack/react-query";

import {
  fetchFulltextItem,
  fetchFulltextMarkdown,
  requestFulltext,
  retryFulltextRequest,
} from "./client";
import type { FulltextItem } from "./types";

const itemKey = (contentId: string) => ["fulltext", "item", contentId] as const;

/** How often a running request is looked at again. */
const POLL_MS = 4000;

function running(item: FulltextItem | undefined): boolean {
  const r = item?.request;
  return Boolean(r && !r.finished && !item?.document);
}

/**
 * One paper's full-text state. While a request is running it is polled; a
 * person may leave and come back, because the request lives on the server.
 */
export function useFulltextItem(contentId: string, enabled = true) {
  return useQuery({
    queryKey: itemKey(contentId),
    queryFn: () => fetchFulltextItem(contentId, true),
    enabled,
    staleTime: 5 * 60 * 1000,
    retry: false,
    refetchInterval: (query) => (running(query.state.data) ? POLL_MS : false),
  });
}

export function useRequestFulltext(contentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: () => requestFulltext([contentId]),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: itemKey(contentId) }),
  });
}

export function useRetryFulltext(contentId: string) {
  const queryClient = useQueryClient();
  return useMutation({
    mutationFn: (requestId: string) => retryFulltextRequest(requestId),
    onSuccess: () => queryClient.invalidateQueries({ queryKey: itemKey(contentId) }),
  });
}

export function useFulltextMarkdown(documentId: string | null) {
  return useQuery({
    queryKey: ["fulltext", "markdown", documentId],
    queryFn: () => fetchFulltextMarkdown(documentId as string),
    enabled: Boolean(documentId),
    staleTime: Infinity,
    retry: false,
  });
}
