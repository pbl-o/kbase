// @31 Read-only Admin data for the client: /v1/admin/* requests and their projection
// (docs/plans/specs/beta-2-0/31-client-vista-admin.md).
// Pure module: every network call receives fetchImpl. The server authorizes (rule 10);
// the role comes from /v1/me and is never sent (rule 11).
import { fetchMe } from "./session";
import type { MeResult, SessionState } from "./session";

// @31 CA1 CA3 200 = MAX_LIMIT in server/logreader.py (D1)
export const ADMIN_PATHS = {
  traces: "/v1/admin/traces",
  coverage: "/v1/admin/retrieval/coverage",
  wiki: "/v1/admin/wiki",
  audit: "/v1/admin/audit?limit=200",
} as const;

// @31 CA5
export const TRACE_COLUMNS = [
  "ts",
  "access_id",
  "question",
  "coverage",
  "pages",
  "missing_count",
  "provider",
  "latency_ms",
  "error",
] as const;
// @31 CA6 missing can be null with pending topics, so missing_count is shown too
export const GAP_COLUMNS = [
  "ts",
  "access_id",
  "question",
  "coverage",
  "pages",
  "missing",
  "missing_count",
] as const;
export const WIKI_PAGE_COLUMNS = ["id", "path"] as const; // @31 CA7
export const SKIPPED_COLUMNS = ["path", "reason"] as const; // @31 CA7
export const AUDIT_COLUMNS = ["ts", "event", "access_id", "target"] as const; // @31 CA14

export type AdminResult<T> =
  | { kind: "ok"; data: T }
  | { kind: "session_required" }
  | { kind: "forbidden" }
  | { kind: "unavailable" };
export type TracesData = { rows: string[][]; invalidLines: number };
export type CoverageData = {
  totals: { full: number; partial: number; none: number; error: number };
  rows: string[][];
  invalidLines: number;
};
export type WikiStatusData = {
  indexPresent: boolean;
  pageCount: number;
  pages: string[][];
  skipped: string[][];
};
export type AuditData = { rows: string[][] };
export type Section<T> = { kind: "ok"; data: T } | { kind: "unavailable" };
export type AdminScreenModel =
  | { kind: "redirect_login" }
  | { kind: "forbidden" }
  | { kind: "unavailable" }
  | {
      kind: "ready";
      traces: Section<TracesData>;
      coverage: Section<CoverageData>;
      wiki: Section<WikiStatusData>;
      audit: Section<AuditData>;
    };

const UNAVAILABLE = { kind: "unavailable" } as const;
const ADMIN_ROLE = "admin";

// @31 CA2 CA12 Header entry; it only shows or hides, the server authorizes (rule 10).
export function headerAdminLink(
  state: SessionState,
  text: string,
): { href: "/admin"; text: string } | null {
  return state.kind === "ok" && state.me.roles.includes(ADMIN_ROLE)
    ? { href: "/admin", text }
    : null;
}

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

function isCount(value: unknown): value is number {
  return typeof value === "number" && Number.isInteger(value) && value >= 0;
}

// @31 CA5 Plain text of one cell; untrusted strings stay literal.
export function toCell(value: unknown): string {
  if (typeof value === "string") return value;
  if (typeof value === "number") {
    return Number.isFinite(value) ? String(value) : "";
  }
  if (Array.isArray(value)) {
    return value.filter((item) => typeof item === "string").join(", ");
  }
  return "";
}

// @31 CA5 Keeps only the listed columns; any other key is dropped.
function toRows(items: unknown[], columns: readonly string[]): string[][] {
  return items
    .filter(isRecord)
    .map((item) => columns.map((column) => toCell(item[column])));
}

// @31 CA3 CA4 One GET; never rejects. `project` returns null for an invalid body.
async function fetchAdmin<T>(
  fetchImpl: typeof fetch,
  path: string,
  project: (body: Record<string, unknown>) => T | null,
): Promise<AdminResult<T>> {
  try {
    const response = await fetchImpl(path, {
      method: "GET",
      credentials: "same-origin",
    });
    if (response.status === 401) return { kind: "session_required" };
    if (response.status === 403) return { kind: "forbidden" };
    if (response.status !== 200) return UNAVAILABLE;
    const body: unknown = await response.json();
    const data = isRecord(body) ? project(body) : null;
    return data === null ? UNAVAILABLE : { kind: "ok", data };
  } catch {
    return UNAVAILABLE;
  }
}

// @31 CA3 CA4 CA5
export function fetchTraces(
  fetchImpl: typeof fetch,
): Promise<AdminResult<TracesData>> {
  return fetchAdmin(fetchImpl, ADMIN_PATHS.traces, (body) => {
    const { traces, invalid_lines: invalidLines } = body;
    if (!Array.isArray(traces) || !isCount(invalidLines)) return null;
    return { rows: toRows(traces, TRACE_COLUMNS), invalidLines };
  });
}

// @31 CA3 CA4 CA6
export function fetchCoverage(
  fetchImpl: typeof fetch,
): Promise<AdminResult<CoverageData>> {
  return fetchAdmin(fetchImpl, ADMIN_PATHS.coverage, (body) => {
    const { totals, gaps, invalid_lines: invalidLines } = body;
    if (!isRecord(totals) || !Array.isArray(gaps) || !isCount(invalidLines)) {
      return null;
    }
    const { full, partial, none, error } = totals;
    if (
      !isCount(full) ||
      !isCount(partial) ||
      !isCount(none) ||
      !isCount(error)
    ) {
      return null;
    }
    return {
      totals: { full, partial, none, error },
      rows: toRows(gaps, GAP_COLUMNS),
      invalidLines,
    };
  });
}

// @31 CA3 CA4 CA7
export function fetchWikiStatus(
  fetchImpl: typeof fetch,
): Promise<AdminResult<WikiStatusData>> {
  return fetchAdmin(fetchImpl, ADMIN_PATHS.wiki, (body) => {
    const {
      index_present: indexPresent,
      page_count: pageCount,
      pages,
      skipped,
    } = body;
    if (
      typeof indexPresent !== "boolean" ||
      !isCount(pageCount) ||
      !Array.isArray(pages) ||
      !Array.isArray(skipped)
    ) {
      return null;
    }
    return {
      indexPresent,
      pageCount,
      pages: toRows(pages, WIKI_PAGE_COLUMNS),
      skipped: toRows(skipped, SKIPPED_COLUMNS),
    };
  });
}

// @31 CA3 CA4 CA14 admin_view events are kept (D2)
export function fetchAudit(
  fetchImpl: typeof fetch,
): Promise<AdminResult<AuditData>> {
  return fetchAdmin(fetchImpl, ADMIN_PATHS.audit, (body) =>
    Array.isArray(body.events)
      ? { rows: toRows(body.events, AUDIT_COLUMNS) }
      : null,
  );
}

// @31 CA8 CA9 Never rejects. Any 401 wins over any 403, and any 403 hides all the data.
// @31 CA15 `me` reuses the /v1/me result of SessionGate; without it, it is requested here.
export async function loadAdminScreen(
  fetchImpl: typeof fetch,
  me?: MeResult,
): Promise<AdminScreenModel> {
  const result = me ?? (await fetchMe(fetchImpl));
  if (result.kind === "anonymous") return { kind: "redirect_login" };
  if (result.kind === "unavailable") return UNAVAILABLE;
  if (!result.me.roles.includes(ADMIN_ROLE)) return { kind: "forbidden" };

  const [traces, coverage, wiki, audit] = await Promise.all([
    fetchTraces(fetchImpl),
    fetchCoverage(fetchImpl),
    fetchWikiStatus(fetchImpl),
    fetchAudit(fetchImpl),
  ]);
  const kinds = [traces.kind, coverage.kind, wiki.kind, audit.kind];
  if (kinds.includes("session_required")) return { kind: "redirect_login" };
  if (kinds.includes("forbidden")) return { kind: "forbidden" };
  return {
    kind: "ready",
    traces: toSection(traces),
    coverage: toSection(coverage),
    wiki: toSection(wiki),
    audit: toSection(audit),
  };
}

function toSection<T>(result: AdminResult<T>): Section<T> {
  return result.kind === "ok" ? result : UNAVAILABLE;
}
