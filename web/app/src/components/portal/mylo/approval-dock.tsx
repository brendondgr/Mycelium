"use client";

import type { TurnApproval } from "@/lib/portal/agent/turns";

import { MyloHead } from "./mylo-head";

/**
 * Mylo is waiting for the person's OK before it reaches outside Mycelium
 * (fetching a paper's full text): what it would do, what it costs, and
 * Fetch / Not now. Nothing runs until the person says yes; typing a new
 * message below counts as "not now". Only the person who asked is ever
 * shown this (the server refuses anyone else).
 */
export function ApprovalDock({
  approval,
  onAnswer,
  busy,
}: {
  approval: TurnApproval;
  onAnswer: (yes: boolean) => void;
  busy: boolean;
}) {
  return (
    <section className="ws-mylo-dock" aria-label="Mylo is asking for your OK">
      <div className="ws-mylo-dock-q">
        <MyloHead size={20} />
        <p>{approval.summary}?</p>
      </div>
      {approval.detail ? <p className="ws-mylo-dock-detail">{approval.detail}</p> : null}
      <div className="ws-mylo-dock-options">
        <button
          type="button"
          className="ws-btn ws-btn-solid ws-btn-sm"
          disabled={busy}
          onClick={() => onAnswer(true)}
        >
          Fetch
        </button>
        <button
          type="button"
          className="ws-btn ws-btn-line ws-btn-sm"
          disabled={busy}
          onClick={() => onAnswer(false)}
        >
          Not now
        </button>
      </div>
      <p className="ws-mylo-dock-hint">
        Nothing is fetched unless you say yes. Or ask something else below.
      </p>
    </section>
  );
}

/** How a card ended, as a quiet line in the turn. */
export function approvalLine(approval: TurnApproval): string {
  switch (approval.reply) {
    case "approved":
      return `You said yes: ${approval.summary}.`;
    case "declined":
      return "You said not now, so nothing was fetched.";
    case "expired":
      return "Mylo's request expired, so nothing was fetched.";
    case "superseded":
      return "You moved on, so nothing was fetched.";
    default:
      return "";
  }
}
