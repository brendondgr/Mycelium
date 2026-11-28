"use client";

import { buildApiUrl, getPublicApiBase } from "@/lib/api-url";
import { ensureCsrfCookie, readCsrfToken } from "@/lib/auth-client";

import {
  FulltextError,
  type FulltextDocument,
  type FulltextItem,
  type FulltextRequest,
  type RequestResult,
  type Allowance,
} from "./types";

function url(...segments: string[]): string {
  return buildApiUrl(getPublicApiBase(), "tools", "fulltext", ...segments);
}

async function readJson<T>(response: Response, fallback: string): Promise<T> {
  let body: unknown = null;
  try {
    body = await response.json();
  } catch {
    body = null;
  }
  if (!response.ok) {
    const b = (body && typeof body === "object" ? body : {}) as {
      detail?: unknown;
      code?: unknown;
      fix?: unknown;
    };
    throw new FulltextError(
      typeof b.detail === "string" && b.detail ? b.detail : fallback,
      typeof b.code === "string" ? b.code : "",
      response.status,
      typeof b.fix === "string" ? b.fix : "",
    );
  }
  return body as T;
}

async function post<T>(path: string[], body: unknown, fallback: string): Promise<T> {
  await ensureCsrfCookie();
  const csrfToken = readCsrfToken();
  const response = await fetch(url(...path), {
    method: "POST",
    credentials: "include",
    headers: {
      "Content-Type": "application/json",
      ...(csrfToken ? { "X-CSRFToken": csrfToken } : {}),
    },
    body: JSON.stringify(body ?? {}),
  });
  return readJson<T>(response, fallback);
}

/** One corpus paper: stored, within reach, or why not. `check` asks the
 * resolver (a few seconds); without it only what is stored is reported. */
export async function fetchFulltextItem(
  contentId: string,
  check = true,
): Promise<FulltextItem> {
  const response = await fetch(`${url("items", contentId)}${check ? "" : "?check=0"}`, {
    credentials: "include",
  });
  return readJson(response, "Could not check this paper's full text.");
}

export async function requestFulltext(
  contentIds: string[],
): Promise<{ results: RequestResult[]; allowance: Allowance }> {
  return post(["requests"], { content_ids: contentIds }, "Could not ask for the full text.");
}

export async function fetchFulltextRequest(requestId: string): Promise<FulltextRequest> {
  const response = await fetch(url("requests", requestId), { credentials: "include" });
  return readJson(response, "Could not see where the request stands.");
}

export async function retryFulltextRequest(requestId: string): Promise<FulltextRequest> {
  return post(["requests", requestId, "retry"], {}, "Could not ask again.");
}

export async function fetchFulltextMarkdown(
  documentId: string,
): Promise<{ document: FulltextDocument; markdown: string }> {
  const response = await fetch(url("documents", documentId, "markdown"), {
    credentials: "include",
  });
  return readJson(response, "Could not open the full text.");
}

/** Where the original downloads from (an attachment, same-origin cookie). */
export function fulltextFileUrl(documentId: string): string {
  return url("documents", documentId, "file");
}
