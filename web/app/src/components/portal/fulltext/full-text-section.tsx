"use client";

import * as React from "react";
import { Download, FileText, RotateCw } from "lucide-react";

import { useDemo } from "@/components/demo/demo-context";
import { DetailSection } from "@/components/portal/feed/parts";
import { AnswerText } from "@/components/portal/mylo/answer";
import { Modal, ModalHeader } from "@/components/portal/primitives/modal";
import { fulltextFileUrl } from "@/lib/portal/fulltext/client";
import {
  useFulltextItem,
  useFulltextMarkdown,
  useRequestFulltext,
  useRetryFulltext,
} from "@/lib/portal/fulltext/hooks";
import {
  FulltextError,
  type Allowance,
  type FulltextDocument,
  type FulltextItem,
} from "@/lib/portal/fulltext/types";

const SOURCES: Record<string, string> = {
  pmc: "PubMed Central",
  europepmc: "Europe PMC",
  arxiv: "arXiv",
  elsevier: "Elsevier",
  springer: "Springer Nature",
  wiley: "Wiley",
  unpaywall: "an open-access copy found by Unpaywall",
  openalex: "an open-access copy found by OpenAlex",
  crossref: "the publisher's link in Crossref",
  core: "CORE",
  semanticscholar: "Semantic Scholar",
};

const ORIGINAL: Record<string, string> = { pdf: "PDF", xml: "XML", jats: "XML", html: "HTML" };

/** The availabilities a request can do something about. */
const ASKABLE = new Set(["open", "subscription", "unknown", "unavailable"]);

const NO_REFS: never[] = [];
const noCite = () => {};

function resetTime(iso: string): string {
  const d = new Date(iso);
  if (Number.isNaN(d.getTime())) return "tomorrow";
  return d.toLocaleString(undefined, { weekday: "short", hour: "numeric", minute: "2-digit" });
}

function errorText(error: unknown): { detail: string; fix: string } {
  if (error instanceof FulltextError) return { detail: error.message, fix: error.fix };
  if (error instanceof Error) return { detail: error.message, fix: "" };
  return { detail: "Something went wrong.", fix: "" };
}

/**
 * "Full text" in an opened paper: whether Mycelium holds the paper or can get
 * it, a button to ask for it, the request while it runs, and Read / Download
 * once it is stored. Not shown in the public demo, which never fetches or
 * hands out papers (the server refuses there too).
 */
export function FullTextSection({ contentId, title }: { contentId: string; title: string }) {
  const demo = useDemo();
  if (demo) return null;
  return (
    <DetailSection title="Full text" icon={<FileText size={13} aria-hidden="true" />}>
      <FullTextBody contentId={contentId} title={title} />
    </DetailSection>
  );
}

function FullTextBody({ contentId, title }: { contentId: string; title: string }) {
  const item = useFulltextItem(contentId);
  const data = item.data;
  const busy = item.isLoading || Boolean(data?.request && !data.request.finished && !data.document);

  return (
    <div className="ws-fulltext" aria-live="polite" aria-busy={busy}>
      {item.isLoading ? (
        <p className="ws-meta-text">Checking whether Mycelium can get this paper…</p>
      ) : item.isError ? (
        <CheckFailed error={item.error} onRetry={() => item.refetch()} />
      ) : data ? (
        <State item={data} contentId={contentId} title={title} />
      ) : null}
    </div>
  );
}

function CheckFailed({ error, onRetry }: { error: unknown; onRetry: () => void }) {
  const { detail, fix } = errorText(error);
  const entitlement = error instanceof FulltextError && error.code === "not_entitled";
  return (
    <>
      <p>{detail}</p>
      {fix ? <p className="ws-meta-text">{fix}</p> : null}
      {entitlement ? null : (
        <div className="ws-fulltext-actions">
          <button type="button" className="ws-btn ws-btn-line ws-btn-sm" onClick={onRetry}>
            <RotateCw size={13} aria-hidden="true" /> Check again
          </button>
        </div>
      )}
    </>
  );
}

function State({ item, contentId, title }: { item: FulltextItem; contentId: string; title: string }) {
  const ask = useRequestFulltext(contentId);
  const retry = useRetryFulltext(contentId);
  const req = item.request;

  if (item.document) return <Stored doc={item.document} title={title} />;

  if (req && !req.finished) {
    return (
      <>
        <p>
          <span className="ws-fulltext-spinner" aria-hidden="true" />
          Getting the full text. This can take a minute; you can leave this page and come back.
        </p>
      </>
    );
  }

  const failed = req && req.finished && req.status !== "full_text";
  const mutationError = ask.error ?? retry.error;

  if (failed) {
    return (
      <>
        <p>{req.explanation || "Mycelium could not get the full text."}</p>
        {req.retryable ? (
          <>
            <div className="ws-fulltext-actions">
              <button
                type="button"
                className="ws-btn ws-btn-line ws-btn-sm"
                disabled={retry.isPending || isSpent(item.allowance)}
                onClick={() => retry.mutate(req.id)}
              >
                <RotateCw size={13} aria-hidden="true" />
                {retry.isPending ? "Asking again…" : "Try again"}
              </button>
            </div>
            <AllowanceLine allowance={item.allowance} />
          </>
        ) : null}
        {mutationError ? <MutationError error={mutationError} /> : null}
      </>
    );
  }

  const availability = item.availability ?? "unknown";
  if (!ASKABLE.has(availability)) {
    return (
      <p>
        {item.explanation || "Mycelium cannot look this paper up."}
      </p>
    );
  }

  const label =
    availability === "unavailable" ? "Try anyway" : "Get full text";
  return (
    <>
      {item.explanation ? <p className="ws-meta-text">{item.explanation}</p> : null}
      <div className="ws-fulltext-actions">
        <button
          type="button"
          className={availability === "unavailable" ? "ws-btn ws-btn-line ws-btn-sm" : "ws-btn ws-btn-solid ws-btn-sm"}
          disabled={ask.isPending || isSpent(item.allowance)}
          onClick={() => ask.mutate()}
        >
          <Download size={13} aria-hidden="true" />
          {ask.isPending ? "Asking…" : label}
        </button>
      </div>
      <AllowanceLine allowance={item.allowance} />
      {ask.error ? <MutationError error={ask.error} /> : null}
    </>
  );
}

function isSpent(a: Allowance | undefined): boolean {
  return Boolean(a && a.left_today !== null && a.left_today <= 0);
}

function AllowanceLine({ allowance }: { allowance: Allowance | undefined }) {
  if (!allowance || allowance.per_day === null || allowance.left_today === null) return null;
  if (allowance.left_today <= 0) {
    return (
      <p className="ws-meta-text">
        You have used today&apos;s {allowance.per_day} paper requests. More from{" "}
        {resetTime(allowance.resets_at)}.
      </p>
    );
  }
  return (
    <p className="ws-meta-text">
      {allowance.left_today} of {allowance.per_day} paper requests left today.
    </p>
  );
}

function MutationError({ error }: { error: unknown }) {
  const { detail, fix } = errorText(error);
  return (
    <p className="ws-fulltext-error" role="alert">
      {detail}
      {fix ? <span className="ws-meta-text"> {fix}</span> : null}
    </p>
  );
}

function Stored({ doc, title }: { doc: FulltextDocument; title: string }) {
  const [reading, setReading] = React.useState(false);
  const source = SOURCES[doc.source] ?? doc.source;
  const fetched = new Date(doc.fetched_at);
  const when = Number.isNaN(fetched.getTime())
    ? ""
    : fetched.toLocaleDateString(undefined, { month: "short", day: "numeric", year: "numeric" });

  if (!doc.may_read) {
    return (
      <p>
        Mycelium holds this paper through a publisher subscription, so only accounts verified at
        a subscribing institution can read or download it.
      </p>
    );
  }

  const kind = ORIGINAL[(doc.original_kind || "").toLowerCase()] ?? "original";
  return (
    <>
      <p className="ws-meta-text">
        From {source}
        {when ? ` · retrieved ${when}` : ""}
        {doc.licensed ? (
          <>
            {" · "}
            <span className="ws-pill">Subscription copy</span>
          </>
        ) : null}
      </p>
      <div className="ws-fulltext-actions">
        <button type="button" className="ws-btn ws-btn-solid ws-btn-sm" onClick={() => setReading(true)}>
          <FileText size={13} aria-hidden="true" /> Read full text
        </button>
        {doc.has_original ? (
          <a className="ws-btn ws-btn-line ws-btn-sm" href={fulltextFileUrl(doc.id)} download>
            <Download size={13} aria-hidden="true" /> Download {kind}
          </a>
        ) : null}
      </div>
      {doc.licensed ? (
        <p className="ws-meta-text">
          A subscription copy is for your own research; please don&apos;t share it outside your
          institution.
        </p>
      ) : null}
      {reading ? <Reader doc={doc} title={title} onClose={() => setReading(false)} /> : null}
    </>
  );
}

function Reader({
  doc,
  title,
  onClose,
}: {
  doc: FulltextDocument;
  title: string;
  onClose: () => void;
}) {
  const text = useFulltextMarkdown(doc.id);
  return (
    <Modal onClose={onClose} label={`Full text: ${title}`} width="side">
      <ModalHeader eyebrow="Full text" title={title} onClose={onClose} />
      <div className="ws-fulltext-reader">
        {text.isLoading ? (
          <p className="ws-meta-text">Opening the paper…</p>
        ) : text.isError ? (
          <MutationError error={text.error} />
        ) : text.data ? (
          <>
            <p className="ws-meta-text ws-fulltext-note">
              Converted from the {doc.original_kind ? doc.original_kind.toUpperCase() : "original"}{" "}
              for reading; figures and some tables are not shown.
              {doc.has_original ? (
                <>
                  {" "}
                  <a className="ws-link" href={fulltextFileUrl(doc.id)} download>
                    Download the original
                  </a>
                </>
              ) : null}
            </p>
            <AnswerText text={text.data.markdown} references={NO_REFS} onCite={noCite} />
          </>
        ) : null}
      </div>
    </Modal>
  );
}
