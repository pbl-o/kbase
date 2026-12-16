// @31 Admin screen texts loaded from server/messages/es-CL.yaml
// (docs/plans/specs/beta-2-0/31-client-vista-admin.md).
// Pure module: the server page reads the file and passes its text here.
import { MessagesFormatError, parseMessagesYaml } from "./uiTexts";

// @31 CA10
export const ADMIN_TEXT_KEYS = {
  title: "admin_title",
  forbidden: "admin_forbidden",
  unavailable: "admin_unavailable",
  emptyList: "admin_empty_list",
  invalidLines: "admin_invalid_lines",
  tracesHeading: "admin_traces_heading",
  coverageHeading: "admin_coverage_heading",
  totalsHeading: "admin_totals_heading",
  gapsHeading: "admin_gaps_heading",
  wikiHeading: "admin_wiki_heading",
  indexPresent: "admin_index_present",
  indexMissing: "admin_index_missing",
  pageCount: "admin_page_count",
  skippedHeading: "admin_skipped_heading",
  auditHeading: "admin_audit_heading",
  colTime: "admin_col_time",
  colAccessId: "admin_col_access_id",
  colQuestion: "admin_col_question",
  colCoverage: "admin_col_coverage",
  colPages: "admin_col_pages",
  colMissing: "admin_col_missing",
  colMissingCount: "admin_col_missing_count",
  colProvider: "admin_col_provider",
  colLatency: "admin_col_latency",
  colError: "admin_col_error",
  colPageId: "admin_col_page_id",
  colPath: "admin_col_path",
  colReason: "admin_col_reason",
  colEvent: "admin_col_event",
  colTarget: "admin_col_target",
} as const;

export type AdminTexts = { [K in keyof typeof ADMIN_TEXT_KEYS]: string };

// @31 CA10 API column name -> AdminTexts property
export const COLUMN_TEXTS = {
  ts: "colTime",
  access_id: "colAccessId",
  question: "colQuestion",
  coverage: "colCoverage",
  pages: "colPages",
  missing: "colMissing",
  missing_count: "colMissingCount",
  provider: "colProvider",
  latency_ms: "colLatency",
  error: "colError",
  id: "colPageId",
  path: "colPath",
  reason: "colReason",
  event: "colEvent",
  target: "colTarget",
} as const;

// @31 CA10
export function loadAdminTexts(text: string): AdminTexts {
  const all = parseMessagesYaml(text);
  const texts: Record<string, string> = {};
  for (const prop of Object.keys(ADMIN_TEXT_KEYS) as (keyof AdminTexts)[]) {
    const value = all[ADMIN_TEXT_KEYS[prop]];
    if (typeof value !== "string" || value.trim() === "") {
      throw new MessagesFormatError(null);
    }
    texts[prop] = value;
  }
  return texts as AdminTexts;
}
