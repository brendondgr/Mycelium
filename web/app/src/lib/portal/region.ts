/**
 * Where an organisation applies from, read from its two-letter country code —
 * the browser's copy of `region_for_country` in
 * `tools/retrieval/eligibility/region.py`. Keep the two country lists in step:
 * this one only labels the choice, the backend is what hides calls.
 */

export type ApplicantRegion = "us" | "europe" | "";

/** EU member states plus the countries associated to Horizon Europe. */
const HORIZON_COUNTRIES = new Set(
  (
    "AT BE BG HR CY CZ DK EE FI FR DE GR HU IE IT LV LT LU MT NL PL PT RO SK SI ES " +
    "SE NO IS LI GB CH IL TR UA RS MD ME MK AL BA GE AM TN FO"
  ).split(" "),
);

export function regionForCountry(code: string | null | undefined): ApplicantRegion {
  const value = (code ?? "").trim().toUpperCase();
  if (value === "US") return "us";
  if (HORIZON_COUNTRIES.has(value)) return "europe";
  return "";
}

/** What a region does to the feeds, in one line. */
export const REGION_EFFECT: Record<ApplicantRegion, string> = {
  us: "United States: calls open only to applicants in Europe are hidden.",
  europe: "Europe: calls open only to applicants in the United States are hidden.",
  "": "Anywhere: nothing is hidden for its region.",
};
