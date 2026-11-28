/** Shapes of `api/tools/fulltext/` (see docs/api-contract.md, "Full text"). */

export type Availability =
  | "stored"
  | "open"
  | "subscription"
  | "unavailable"
  | "unknown"
  | "invalid_identifier"
  | "not_found"
  | "identifier_mismatch"
  | "needs_identifier"
  | string;

export type RequestStatus =
  | "queued"
  | "running"
  | "full_text"
  | "abstract_only"
  | "invalid_identifier"
  | "not_found"
  | "identifier_mismatch"
  | "needs_identifier"
  | "error";

export type Allowance = {
  per_day: number | null;
  used_today: number;
  left_today: number | null;
  resets_at: string;
};

export type FulltextDocument = {
  id: string;
  title: string;
  doi: string;
  pmid: string;
  pmcid: string;
  arxiv_id: string;
  source: string;
  source_url: string;
  licensed: boolean;
  chars: number;
  original_kind: string;
  has_original: boolean;
  content_id: string | null;
  fetched_at: string;
  may_read: boolean;
};

export type FulltextRequest = {
  id: string;
  content_id: string | null;
  status: RequestStatus;
  finished: boolean;
  explanation: string;
  retryable: boolean;
  next_steps: string[];
  document_id: string | null;
  created_at: string;
  finished_at: string | null;
};

export type FulltextItem = {
  content_id: string;
  availability: Availability | null;
  explanation: string;
  document: FulltextDocument | null;
  request: FulltextRequest | null;
  allowance: Allowance;
};

export type RequestResult = {
  content_id: string;
  document?: FulltextDocument;
  request?: FulltextRequest;
  error?: { code: string; detail: string };
};

/** A refusal from the API: `code` says which (`limit_reached`, `licensed_copy`, …). */
export class FulltextError extends Error {
  constructor(
    message: string,
    readonly code: string,
    readonly status: number,
    readonly fix: string = "",
  ) {
    super(message);
    this.name = "FulltextError";
  }
}
