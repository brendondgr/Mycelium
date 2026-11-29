"use client";

import * as React from "react";

import { Card } from "@/components/portal/primitives/card";
import {
  useDeptProfile,
  useLabProfile,
  useUpdateDeptProfile,
  useUpdateLabProfile,
} from "@/lib/portal/hooks";
import { REGION_EFFECT, regionForCountry } from "@/lib/portal/region";
import type { LabProfileData } from "@/lib/portal/types";

const INSTITUTIONS = [
  ["", "Not said"],
  ["higher_ed", "University or college"],
  ["nonprofit", "Non-profit research institute"],
  ["government", "Government lab or agency"],
  ["company", "Company"],
] as const;

type InstitutionType = NonNullable<LabProfileData["institution_type"]>;

const FIELD =
  "min-h-[44px] w-full rounded-[10px] border border-border bg-surface px-3 text-[14px] text-[var(--text-primary)] focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-60";
const BUTTON =
  "inline-flex min-h-[44px] items-center gap-[7px] rounded-full border border-border bg-surface px-4 text-[13px] font-semibold text-[var(--text-secondary)] transition-colors hover:bg-surface-alt focus-visible:outline-none focus-visible:ring-2 focus-visible:ring-ring disabled:opacity-50";

type Saver = {
  mutate: (
    payload: { institution_type: InstitutionType; country: string },
    options: { onSuccess: () => void },
  ) => void;
  isPending: boolean;
  isError: boolean;
  error: unknown;
};

/**
 * Who applies for a lab or department: its institution type and country. The
 * "Can we use this?" checks read both, and the country sets the region its
 * feeds apply from — grants and fellowships open only to the other region are
 * hidden from every feed, report and announcement of this lab or department.
 */
export function WhoAppliesCard(
  props: ({ kind: "lab"; slug: string } | { kind: "department"; id: string }) & {
    canEdit: boolean;
  },
) {
  return props.kind === "lab" ? (
    <LabWhoApplies slug={props.slug} canEdit={props.canEdit} />
  ) : (
    <DeptWhoApplies id={props.id} canEdit={props.canEdit} />
  );
}

function LabWhoApplies({ slug, canEdit }: { slug: string; canEdit: boolean }) {
  const profile = useLabProfile(slug);
  const update = useUpdateLabProfile(slug);
  return <WhoAppliesForm noun="lab" profile={profile.data} save={update} canEdit={canEdit} />;
}

function DeptWhoApplies({ id, canEdit }: { id: string; canEdit: boolean }) {
  const profile = useDeptProfile(id);
  const update = useUpdateDeptProfile(id);
  return (
    <WhoAppliesForm noun="department" profile={profile.data} save={update} canEdit={canEdit} />
  );
}

function WhoAppliesForm({
  noun,
  profile,
  save,
  canEdit,
}: {
  noun: "lab" | "department";
  profile: LabProfileData | undefined;
  save: Saver;
  canEdit: boolean;
}) {
  const [type, setType] = React.useState<InstitutionType | null>(null);
  const [country, setCountry] = React.useState<string | null>(null);
  if (!profile) return null;
  const typeValue = type ?? profile.institution_type ?? "";
  const countryValue = country ?? profile.country ?? "";
  const changed = type !== null || country !== null;
  const region = regionForCountry(countryValue);
  const helpId = `who-applies-${noun}-help`;

  return (
    <Card className="p-5">
      <h2 className="mb-1 text-[11px] font-semibold uppercase tracking-[0.06em] text-[var(--text-secondary)]">
        Who applies
      </h2>
      <p className="m-0 mb-3 text-[13px] leading-5 text-[var(--text-secondary)]">
        Where this {noun} applies from. The country decides which grants and fellowships
        it can lead: calls open only to the United States or only to Europe are hidden
        when the {noun} is in the other region. Each call&apos;s applicant types and
        countries are also checked against these on its card.
      </p>
      <div className="grid gap-3 sm:grid-cols-[1fr_140px_auto] sm:items-end">
        <label className="flex flex-col gap-1.5 text-[14px] font-medium">
          Institution
          <select
            className={FIELD}
            value={typeValue}
            disabled={!canEdit}
            onChange={(e) => setType(e.target.value as InstitutionType)}
          >
            {INSTITUTIONS.map(([value, label]) => (
              <option key={value} value={value}>
                {label}
              </option>
            ))}
          </select>
        </label>
        <label className="flex flex-col gap-1.5 text-[14px] font-medium">
          Country
          <input
            className={FIELD}
            value={countryValue}
            maxLength={2}
            placeholder="e.g. US"
            disabled={!canEdit}
            onChange={(e) => setCountry(e.target.value.toUpperCase())}
            aria-describedby={helpId}
          />
        </label>
        {canEdit ? (
          <button
            type="button"
            className={BUTTON}
            disabled={!changed || save.isPending}
            onClick={() =>
              save.mutate(
                { institution_type: typeValue, country: countryValue },
                {
                  onSuccess: () => {
                    setType(null);
                    setCountry(null);
                  },
                },
              )
            }
          >
            {save.isPending ? "Saving…" : "Save"}
          </button>
        ) : null}
      </div>
      <p id={helpId} className="m-0 mt-2.5 text-[13px] text-[var(--text-primary)]" aria-live="polite">
        <span className="font-semibold">Region</span> · {REGION_EFFECT[region]}
      </p>
      {save.isError ? (
        <p role="alert" className="m-0 mt-2 text-[12.5px] text-clay">
          {save.error instanceof Error ? save.error.message : "Couldn't save."}
        </p>
      ) : null}
    </Card>
  );
}
