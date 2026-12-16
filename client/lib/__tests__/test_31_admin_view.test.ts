// @31 CA1 CA2 CA3 CA4 CA5 CA6 CA7 CA8 CA9 CA10 CA11 CA12 CA14 CA15
// Tests de la vista de Admin: client/lib/admin.ts, client/lib/adminTexts.ts,
// client/app/admin/page.tsx, client/app/AdminScreen.tsx y el enlace de client/app/Header.tsx
// (docs/plans/specs/beta-2-0/31-client-vista-admin.md).
// Entorno node, sin red ni DOM: todos los `fetch` son dobles; datos sintéticos.
// CA2, CA12 y CA15 son de la parte 2 (al final). CA13 es de conjunto, sin código.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  ADMIN_PATHS,
  AUDIT_COLUMNS,
  GAP_COLUMNS,
  SKIPPED_COLUMNS,
  TRACE_COLUMNS,
  WIKI_PAGE_COLUMNS,
  fetchAudit,
  fetchCoverage,
  fetchTraces,
  fetchWikiStatus,
  headerAdminLink,
  loadAdminScreen,
  toCell,
} from "../admin";
import { ADMIN_TEXT_KEYS, COLUMN_TEXTS, loadAdminTexts } from "../adminTexts";
import type { AdminTexts } from "../adminTexts";
import { HEADER_TEXT_KEYS, loadHeaderTexts } from "../headerTexts";
import type { MeResult, SessionState } from "../session";
import { MessagesFormatError, parseMessagesYaml } from "../uiTexts";

const here = (relative: string): string =>
  fileURLToPath(new URL(relative, import.meta.url));
const ADMIN_MODULE_PATH = here("../admin.ts");
const PAGE_PATH = here("../../app/admin/page.tsx");
const SCREEN_PATH = here("../../app/AdminScreen.tsx");
const HEADER_PATH = here("../../app/Header.tsx");
const MESSAGES_PATH = here("../../../server/messages/es-CL.yaml");

const read = (file: string): string => readFileSync(file, "utf8");
const count = (text: string, needle: string): number =>
  text.split(needle).length - 1;

// ---------------------------------------------------------------------------
// Dobles de red
// ---------------------------------------------------------------------------

type FetchCall = { url: string; init: RequestInit | undefined };
type Reply = {
  status: number;
  body: string | null;
  turns?: number; // turnos de microtareas antes de responder: fija el orden de llegada
};
type Fake = { impl: typeof fetch; calls: FetchCall[] };

const json = (value: unknown): string => JSON.stringify(value);

// Responde según la URL; una URL sin respuesta definida falla como error de red.
function fakeRoutes(routes: Record<string, Reply>): Fake {
  const calls: FetchCall[] = [];
  const impl = async (
    url: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    calls.push({ url: String(url), init });
    const reply = routes[String(url)];
    if (reply === undefined) throw new TypeError("network down");
    for (let i = 0; i < (reply.turns ?? 0); i++) await Promise.resolve();
    return new Response(reply.body, {
      status: reply.status,
      headers: { "Content-Type": "application/json" },
    });
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

// ---------------------------------------------------------------------------
// Las cuatro rutas, con un cuerpo válido y el `data` esperado
// ---------------------------------------------------------------------------

const PATHS = {
  traces: "/v1/admin/traces",
  coverage: "/v1/admin/retrieval/coverage",
  wiki: "/v1/admin/wiki",
  audit: "/v1/admin/audit?limit=200",
};
type Name = keyof typeof PATHS;
const NAMES = Object.keys(PATHS) as Name[];

const FETCHERS: Record<Name, (f: typeof fetch) => Promise<unknown>> = {
  traces: fetchTraces,
  coverage: fetchCoverage,
  wiki: fetchWikiStatus,
  audit: fetchAudit,
};

const TOTALS = { full: 4, partial: 3, none: 2, error: 1 };

const VALID_BODY: Record<Name, Record<string, unknown>> = {
  traces: {
    traces: [
      {
        ts: "2026-01-02T03:04:05Z",
        access_id: "acc-1",
        question: "pregunta uno",
        coverage: "partial",
        pages: ["a/uno.md", "b/dos.md"],
        missing_count: 1,
        provider: "prov-x",
        latency_ms: 120,
        error: null,
      },
    ],
    invalid_lines: 0,
  },
  coverage: {
    totals: TOTALS,
    gaps: [
      {
        ts: "2026-01-02T03:04:05Z",
        access_id: "acc-1",
        question: "pregunta dos",
        coverage: "none",
        pages: [],
        missing: ["tema a", "tema b"],
        missing_count: 2,
      },
    ],
    invalid_lines: 0,
  },
  wiki: {
    index_present: true,
    page_count: 1,
    pages: [{ id: "pag-1", path: "a/uno.md" }],
    skipped: [{ path: "b/mala.md", reason: "bad_yaml" }],
  },
  audit: {
    events: [
      {
        ts: "2026-01-02T03:04:05Z",
        event: "login_ok",
        access_id: "acc-1",
        target: "acc-1",
      },
    ],
  },
};

const VALID_DATA: Record<Name, unknown> = {
  traces: {
    rows: [
      [
        "2026-01-02T03:04:05Z",
        "acc-1",
        "pregunta uno",
        "partial",
        "a/uno.md, b/dos.md",
        "1",
        "prov-x",
        "120",
        "",
      ],
    ],
    invalidLines: 0,
  },
  coverage: {
    totals: TOTALS,
    rows: [
      [
        "2026-01-02T03:04:05Z",
        "acc-1",
        "pregunta dos",
        "none",
        "",
        "tema a, tema b",
        "2",
      ],
    ],
    invalidLines: 0,
  },
  wiki: {
    indexPresent: true,
    pageCount: 1,
    pages: [["pag-1", "a/uno.md"]],
    skipped: [["b/mala.md", "bad_yaml"]],
  },
  audit: { rows: [["2026-01-02T03:04:05Z", "login_ok", "acc-1", "acc-1"]] },
};

const UNAVAILABLE = { kind: "unavailable" };

async function run(name: Name, status: number, body: string | null) {
  return FETCHERS[name](fakeRoutes({ [PATHS[name]]: { status, body } }).impl);
}

const run200 = (name: Name, body: unknown) => run(name, 200, json(body));

async function expectInvalid(name: Name, bodies: unknown[]): Promise<void> {
  for (const body of bodies) {
    expect(await run200(name, body), json(body)).toStrictEqual(UNAVAILABLE);
  }
}

// Copia del cuerpo válido con una clave cambiada o quitada.
function variant(name: Name, key: string, value?: unknown) {
  const body = { ...VALID_BODY[name] };
  if (value === undefined) delete body[key];
  else body[key] = value;
  return body;
}

const NOT_OBJECTS: unknown[] = [null, [], "texto", 3, true];
const NOT_COUNTS: unknown[] = [undefined, null, -1, 1.5, "0", true, []];
const NOT_ARRAYS: unknown[] = [undefined, null, {}, "texto", 3];
const MARK = "MARCA-UNICA-31";

// ---------------------------------------------------------------------------
// CA1
// ---------------------------------------------------------------------------

describe("@31 CA1 admin.ts puro y ADMIN_PATHS", () => {
  it("test_31_ca1_admin_module_pure_and_paths", () => {
    const text = read(ADMIN_MODULE_PATH);
    expect(text).toContain("// @31");

    // Solo importa de "./session".
    const specifiers = [
      ...text.matchAll(
        /\bfrom\s*["']([^"']+)["']|\bimport\s*\(?\s*["']([^"']+)["']/g,
      ),
    ].map((m) => m[1] ?? m[2]);
    for (const specifier of specifiers) expect(specifier).toBe("./session");
    expect(/\brequire\s*\(/.test(text)).toBe(false);

    for (const forbidden of [
      "document.cookie",
      "localStorage",
      "sessionStorage",
      "console.",
      "window",
      "dangerouslySetInnerHTML",
    ]) {
      expect(text.includes(forbidden), forbidden).toBe(false);
    }
    expect(/(^|[^A-Za-z0-9_])fetch\(/m.test(text), "fetch global").toBe(false);
    text.split("\n").forEach((line, i) => {
      expect(/^[\x00-\x7F]*$/.test(line), `admin.ts:${i + 1} no ASCII`).toBe(
        true,
      );
    });

    expect({ ...ADMIN_PATHS }).toStrictEqual(PATHS);
    const literals = [...text.matchAll(/["'`](\/v1\/[^"'`]*)["'`]/g)].map(
      (m) => m[1],
    );
    expect(literals.sort()).toStrictEqual(Object.values(PATHS).sort());
  });
});

// ---------------------------------------------------------------------------
// CA3
// ---------------------------------------------------------------------------

describe("@31 CA3 forma de las peticiones", () => {
  it("test_31_ca3_request_shape", async () => {
    for (const name of NAMES) {
      const { impl, calls } = fakeRoutes({
        [PATHS[name]]: { status: 200, body: json(VALID_BODY[name]) },
      });
      await FETCHERS[name](impl);
      expect(calls, name).toStrictEqual([
        {
          url: PATHS[name],
          init: { method: "GET", credentials: "same-origin" },
        },
      ]);

      // Error de red: una sola llamada (sin reintento) y sin rechazo.
      const down = fakeRoutes({});
      await expect(FETCHERS[name](down.impl), name).resolves.toBeDefined();
      expect(down.calls.length, name).toBe(1);
    }
  });
});

// ---------------------------------------------------------------------------
// CA4
// ---------------------------------------------------------------------------

describe("@31 CA4 estado HTTP -> resultado", () => {
  it("test_31_ca4_status_mapping", async () => {
    for (const name of NAMES) {
      const valid = json(VALID_BODY[name]);
      expect(await run(name, 200, valid), name).toStrictEqual({
        kind: "ok",
        data: VALID_DATA[name],
      });

      // El cuerpo de una respuesta que no es 200 no se usa: ni válido ni roto.
      for (const body of [valid, json({ error: "x" }), "no es json", null]) {
        expect(await run(name, 401, body), name).toStrictEqual({
          kind: "session_required",
        });
        expect(await run(name, 403, body), name).toStrictEqual({
          kind: "forbidden",
        });
        for (const status of [201, 400, 404, 422, 429, 500, 502, 503]) {
          expect(
            await run(name, status, body),
            `${name} ${status}`,
          ).toStrictEqual(UNAVAILABLE);
        }
      }
      for (const error of ["admin_unavailable", "auth_unavailable"]) {
        expect(await run(name, 503, json({ error })), name).toStrictEqual(
          UNAVAILABLE,
        );
      }

      // 200 que no es JSON o de forma inválida.
      for (const body of ["no es json", "", null]) {
        expect(await run(name, 200, body), name).toStrictEqual(UNAVAILABLE);
      }
      await expectInvalid(name, [{}, ...NOT_OBJECTS]);

      // Error de red.
      expect(await FETCHERS[name](fakeRoutes({}).impl), name).toStrictEqual(
        UNAVAILABLE,
      );
    }
  });
});

// ---------------------------------------------------------------------------
// CA5
// ---------------------------------------------------------------------------

describe("@31 CA5 trazas y toCell", () => {
  it("test_31_ca5_traces_projection_and_to_cell", async () => {
    expect([...TRACE_COLUMNS]).toStrictEqual([
      "ts",
      "access_id",
      "question",
      "coverage",
      "pages",
      "missing_count",
      "provider",
      "latency_ms",
      "error",
    ]);

    // toCell
    for (const same of ["", "<b>x</b>", "  a\n\tb  ", "null", "ñandú"]) {
      expect(toCell(same)).toBe(same);
    }
    expect(toCell(0)).toBe("0");
    expect(toCell(-3)).toBe("-3");
    expect(toCell(12.5)).toBe("12.5");
    expect(toCell(["a", "b"])).toBe("a, b");
    expect(toCell(["a", 1, null, { x: 1 }, ["c"], "b"])).toBe("a, b");
    expect(toCell([])).toBe("");
    for (const blank of [
      null,
      undefined,
      true,
      false,
      {},
      { text: MARK },
      NaN,
      Infinity,
      -Infinity,
    ]) {
      expect(toCell(blank)).toBe("");
    }

    // Filas en el orden recibido; se omiten los elementos que no son objeto.
    const result = await run200("traces", {
      traces: [
        {
          // Claves en otro orden que las columnas, y claves que no se muestran.
          error: "timeout",
          latency_ms: 9,
          provider: "prov-y",
          missing_count: 0,
          pages: ["z/z.md"],
          coverage: "full",
          question: "<b>x</b>",
          access_id: "acc-2",
          ts: "2026-01-03T00:00:00Z",
          missing: [MARK],
          gap_id: MARK,
          text: MARK,
        },
        null,
        [MARK],
        MARK,
        7,
        { ts: "2026-01-01T00:00:00Z", coverage: "none", pages: [] },
      ],
      invalid_lines: 3,
    });
    expect(result).toStrictEqual({
      kind: "ok",
      data: {
        rows: [
          [
            "2026-01-03T00:00:00Z",
            "acc-2",
            "<b>x</b>",
            "full",
            "z/z.md",
            "0",
            "prov-y",
            "9",
            "timeout",
          ],
          ["2026-01-01T00:00:00Z", "", "", "none", "", "", "", "", ""],
        ],
        invalidLines: 3,
      },
    });
    expect(json(result)).not.toContain(MARK);

    expect(
      await run200("traces", { traces: [], invalid_lines: 0 }),
    ).toStrictEqual({ kind: "ok", data: { rows: [], invalidLines: 0 } });

    await expectInvalid("traces", [
      ...NOT_ARRAYS.map((v) => variant("traces", "traces", v)),
      ...NOT_COUNTS.map((v) => variant("traces", "invalid_lines", v)),
    ]);
  });
});

// ---------------------------------------------------------------------------
// CA6
// ---------------------------------------------------------------------------

describe("@31 CA6 totales y vacíos", () => {
  it("test_31_ca6_coverage_totals_and_gaps", async () => {
    expect([...GAP_COLUMNS]).toStrictEqual([
      "ts",
      "access_id",
      "question",
      "coverage",
      "pages",
      "missing",
      "missing_count",
    ]);

    const result = await run200("coverage", {
      totals: { ...TOTALS, otra: 99 }, // una clave de más se ignora
      gaps: [
        {
          id: MARK,
          missing_count: 2,
          missing: null, // superó el tope del registro
          pages: ["a/uno.md"],
          coverage: "partial",
          question: "<i>q</i>",
          access_id: "acc-3",
          ts: "2026-01-04T00:00:00Z",
          text: MARK,
        },
        null,
        [MARK],
        {
          ts: "2026-01-03T00:00:00Z",
          coverage: "none",
          pages: [],
          missing: ["tema a", "tema b"],
          missing_count: 2,
        },
      ],
      invalid_lines: 5,
    });
    expect(result).toStrictEqual({
      kind: "ok",
      data: {
        totals: TOTALS,
        rows: [
          [
            "2026-01-04T00:00:00Z",
            "acc-3",
            "<i>q</i>",
            "partial",
            "a/uno.md",
            "",
            "2",
          ],
          ["2026-01-03T00:00:00Z", "", "", "none", "", "tema a, tema b", "2"],
        ],
        invalidLines: 5,
      },
    });
    expect(json(result)).not.toContain(MARK);

    const badTotals: unknown[] = [undefined, ...NOT_OBJECTS];
    for (const key of Object.keys(TOTALS)) {
      for (const value of NOT_COUNTS) {
        badTotals.push({ ...TOTALS, [key]: value }); // undefined: JSON la omite
      }
    }
    await expectInvalid("coverage", [
      ...badTotals.map((v) => variant("coverage", "totals", v)),
      ...NOT_ARRAYS.map((v) => variant("coverage", "gaps", v)),
      ...NOT_COUNTS.map((v) => variant("coverage", "invalid_lines", v)),
    ]);
  });
});

// ---------------------------------------------------------------------------
// CA7
// ---------------------------------------------------------------------------

describe("@31 CA7 estado de la wiki", () => {
  it("test_31_ca7_wiki_status_without_titles", async () => {
    expect([...WIKI_PAGE_COLUMNS]).toStrictEqual(["id", "path"]);
    expect([...SKIPPED_COLUMNS]).toStrictEqual(["path", "reason"]);

    const result = await run200("wiki", {
      index_present: false,
      page_count: 2,
      pages: [
        { path: "b/dos.md", id: "pag-2", title: MARK, text: MARK },
        null,
        [MARK],
        { path: "a/uno.md" },
      ],
      skipped: [
        { reason: "bad_yaml", path: "c/mala.md", title: MARK, text: MARK },
        MARK,
        { path: "d/mala.md", reason: null },
      ],
    });
    expect(result).toStrictEqual({
      kind: "ok",
      data: {
        indexPresent: false,
        pageCount: 2,
        pages: [
          ["pag-2", "b/dos.md"],
          ["", "a/uno.md"],
        ],
        skipped: [
          ["c/mala.md", "bad_yaml"],
          ["d/mala.md", ""],
        ],
      },
    });
    expect(json(result)).not.toContain(MARK);

    await expectInvalid("wiki", [
      ...[undefined, null, 0, 1, "true", {}].map((v) =>
        variant("wiki", "index_present", v),
      ),
      ...NOT_COUNTS.map((v) => variant("wiki", "page_count", v)),
      ...NOT_ARRAYS.map((v) => variant("wiki", "pages", v)),
      ...NOT_ARRAYS.map((v) => variant("wiki", "skipped", v)),
    ]);
  });
});

// ---------------------------------------------------------------------------
// CA14
// ---------------------------------------------------------------------------

describe("@31 CA14 eventos de auditoría", () => {
  it("test_31_ca14_audit_projection_nulls_and_admin_view", async () => {
    expect([...AUDIT_COLUMNS]).toStrictEqual([
      "ts",
      "event",
      "access_id",
      "target",
    ]);

    const result = await run200("audit", {
      events: [
        {
          target: "/v1/admin/traces",
          access_id: "acc-1",
          event: "admin_view",
          ts: "2026-01-05T00:00:00Z",
          ip_hash: MARK,
        },
        {
          ts: "2026-01-04T00:00:00Z",
          event: "login_failed",
          access_id: null,
          target: null,
        },
        null,
        [MARK],
        {
          ts: "2026-01-03T00:00:00Z",
          event: null,
          access_id: "acc-2",
          target: "acc-2",
        },
        {
          ts: "2026-01-02T00:00:00Z",
          event: "admin_view",
          access_id: "acc-1",
          target: "/v1/admin/wiki",
        },
      ],
    });
    expect(result).toStrictEqual({
      kind: "ok",
      data: {
        rows: [
          ["2026-01-05T00:00:00Z", "admin_view", "acc-1", "/v1/admin/traces"],
          ["2026-01-04T00:00:00Z", "login_failed", "", ""],
          ["2026-01-03T00:00:00Z", "", "acc-2", "acc-2"],
          ["2026-01-02T00:00:00Z", "admin_view", "acc-1", "/v1/admin/wiki"],
        ],
      },
    });
    expect(json(result)).not.toContain(MARK);

    expect(await run200("audit", { events: [] })).toStrictEqual({
      kind: "ok",
      data: { rows: [] },
    });
    await expectInvalid(
      "audit",
      NOT_ARRAYS.map((v) => variant("audit", "events", v)),
    );
  });
});

// ---------------------------------------------------------------------------
// CA8 y CA9
// ---------------------------------------------------------------------------

const ME_PATH = "/v1/me";
const meReply = (roles: string[]): Reply => ({
  status: 200,
  body: json({ access_id: "acc-1", roles }),
});

// /v1/me con los roles dados y las cuatro rutas con el estado indicado; `order`
// dice en qué orden llegan las respuestas.
function adminRoutes(
  statuses: Record<Name, number>,
  order: Name[] = NAMES,
  roles: string[] = ["admin"],
): Fake {
  const routes: Record<string, Reply> = { [ME_PATH]: meReply(roles) };
  for (const name of NAMES) {
    const status = statuses[name];
    routes[PATHS[name]] = {
      status,
      body: json(status === 200 ? VALID_BODY[name] : { error: "x" }),
      turns: 50 * order.indexOf(name),
    };
  }
  return fakeRoutes(routes);
}

const ready = (statuses: Record<Name, number>) => ({
  kind: "ready",
  ...Object.fromEntries(
    NAMES.map((name) => [
      name,
      statuses[name] === 200
        ? { kind: "ok", data: VALID_DATA[name] }
        : UNAVAILABLE,
    ]),
  ),
});

const all = (status: number): Record<Name, number> => ({
  traces: status,
  coverage: status,
  wiki: status,
  audit: status,
});

describe("@31 CA8 puerta por rol y número de llamadas", () => {
  it("test_31_ca8_gate_and_call_count", async () => {
    const cases: [string, Reply | null, string][] = [
      [
        "sin sesión",
        { status: 401, body: json({ error: "session_required" }) },
        "redirect_login",
      ],
      [
        "503",
        { status: 503, body: json({ error: "auth_unavailable" }) },
        "unavailable",
      ],
      ["error de red", null, "unavailable"],
      ["user", meReply(["user"]), "forbidden"],
      ["sin roles", meReply([]), "forbidden"],
      ["Admin con mayúscula", meReply(["Admin"]), "forbidden"],
    ];
    for (const [label, me, kind] of cases) {
      const routes: Record<string, Reply> = {};
      for (const name of NAMES) {
        routes[PATHS[name]] = { status: 200, body: json(VALID_BODY[name]) };
      }
      if (me !== null) routes[ME_PATH] = me;
      const { impl, calls } = fakeRoutes(routes);
      expect(await loadAdminScreen(impl), label).toStrictEqual({ kind });
      expect(
        calls.map((c) => c.url),
        label,
      ).toStrictEqual([ME_PATH]);
    }

    for (const roles of [["admin"], ["user", "admin"]]) {
      const { impl, calls } = adminRoutes(all(200), NAMES, roles);
      expect(await loadAdminScreen(impl)).toStrictEqual(ready(all(200)));
      const urls = calls.map((c) => c.url);
      expect(urls[0]).toBe(ME_PATH);
      expect(urls.slice(1).sort()).toStrictEqual(Object.values(PATHS).sort());
    }
  });
});

describe("@31 CA9 precedencia 401 > 403 > secciones", () => {
  it("test_31_ca9_precedence_401_403_503", async () => {
    const orders = [NAMES, [...NAMES].reverse()];
    const check = async (statuses: Record<Name, number>, expected: unknown) => {
      for (const order of orders) {
        const { impl } = adminRoutes(statuses, order);
        expect(
          await loadAdminScreen(impl),
          `${json(statuses)} llegada: ${order.join(", ")}`,
        ).toStrictEqual(expected);
      }
    };

    for (const rest of [200, 503]) {
      for (const first of NAMES) {
        // (1) un 401 manda, también junto a un 403 en cualquiera de las otras.
        await check({ ...all(rest), [first]: 401 }, { kind: "redirect_login" });
        for (const second of NAMES.filter((name) => name !== first)) {
          await check(
            { ...all(rest), [first]: 401, [second]: 403 },
            { kind: "redirect_login" },
          );
        }
        // (2) sin 401, un 403 oculta todo.
        await check({ ...all(rest), [first]: 403 }, { kind: "forbidden" });
      }
    }

    // Ejemplo del plan: auditoría 401, wiki 403 y las otras 503.
    await check(
      { traces: 503, coverage: 503, wiki: 403, audit: 401 },
      { kind: "redirect_login" },
    );

    // (3) cada sección por separado.
    await check(all(200), ready(all(200)));
    await check(all(503), ready(all(503)));
    for (const name of NAMES) {
      const oneDown = { ...all(200), [name]: 503 };
      await check(oneDown, ready(oneDown));
      const oneUp = { ...all(503), [name]: 200 };
      await check(oneUp, ready(oneUp));
    }
  });
});

// ---------------------------------------------------------------------------
// CA10
// ---------------------------------------------------------------------------

// Propiedad -> [clave, texto], de la tabla de la parte 1 de §2 del plan.
const EXPECTED_TEXTS: Record<keyof AdminTexts, [string, string]> = {
  title: ["admin_title", "Administración"],
  forbidden: ["admin_forbidden", "No tienes permiso para ver esta página."],
  unavailable: [
    "admin_unavailable",
    "No pudimos cargar esta información. Recarga la página en unos minutos.",
  ],
  emptyList: ["admin_empty_list", "No hay datos para mostrar."],
  invalidLines: [
    "admin_invalid_lines",
    "Líneas del registro que no se pudieron leer:",
  ],
  tracesHeading: ["admin_traces_heading", "Últimas preguntas"],
  coverageHeading: ["admin_coverage_heading", "Cobertura de las respuestas"],
  totalsHeading: [
    "admin_totals_heading",
    "Total de preguntas por cobertura (todo el registro)",
  ],
  gapsHeading: [
    "admin_gaps_heading",
    "Últimas preguntas sin respuesta completa",
  ],
  wikiHeading: ["admin_wiki_heading", "Estado de la wiki"],
  indexPresent: [
    "admin_index_present",
    "El índice de la wiki está disponible.",
  ],
  indexMissing: ["admin_index_missing", "Falta el índice de la wiki."],
  pageCount: ["admin_page_count", "Páginas cargadas:"],
  skippedHeading: ["admin_skipped_heading", "Archivos omitidos"],
  auditHeading: ["admin_audit_heading", "Últimos eventos de acceso"],
  colTime: ["admin_col_time", "Fecha y hora (UTC)"],
  colAccessId: ["admin_col_access_id", "Id de acceso"],
  colQuestion: ["admin_col_question", "Pregunta"],
  colCoverage: ["admin_col_coverage", "Cobertura"],
  colPages: ["admin_col_pages", "Páginas"],
  colMissing: ["admin_col_missing", "Qué faltó"],
  colMissingCount: ["admin_col_missing_count", "Temas faltantes"],
  colProvider: ["admin_col_provider", "Proveedor"],
  colLatency: ["admin_col_latency", "Latencia (ms)"],
  colError: ["admin_col_error", "Error"],
  colPageId: ["admin_col_page_id", "Id de la página"],
  colPath: ["admin_col_path", "Ruta"],
  colReason: ["admin_col_reason", "Motivo"],
  colEvent: ["admin_col_event", "Evento"],
  colTarget: ["admin_col_target", "Ruta o cuenta afectada"],
};
const EXPECTED_ENTRIES = Object.entries(EXPECTED_TEXTS);

function synthYaml(overrides: Record<string, string | null> = {}): string {
  const lines: string[] = [];
  for (const [, [key]] of EXPECTED_ENTRIES) {
    const value = key in overrides ? overrides[key] : `V-${key}`;
    if (value === null) continue;
    lines.push(`${key}: "${value}"`);
  }
  return lines.join("\n") + "\n";
}

describe("@31 CA10 textos de la vista de Admin", () => {
  it("test_31_ca10_texts_keys_tags_and_columns", () => {
    expect(EXPECTED_ENTRIES.length).toBe(30);
    expect({ ...ADMIN_TEXT_KEYS }).toStrictEqual(
      Object.fromEntries(EXPECTED_ENTRIES.map(([prop, [key]]) => [prop, key])),
    );

    // Archivo real: textos exactos, dentro del subconjunto de parseMessagesYaml.
    const yaml = read(MESSAGES_PATH);
    expect(() => parseMessagesYaml(yaml)).not.toThrow();
    expect(loadAdminTexts(yaml)).toStrictEqual(
      Object.fromEntries(
        EXPECTED_ENTRIES.map(([prop, [, text]]) => [prop, text]),
      ),
    );

    // Cada clave una vez, con su etiqueta justo encima.
    const lines = yaml.split("\n");
    for (const [, [key]] of EXPECTED_ENTRIES) {
      const found = lines.flatMap((line, i) =>
        line.startsWith(`${key}:`) ? [i] : [],
      );
      expect(found.length, key).toBe(1);
      expect(lines[found[0] - 1], key).toBe("# @31 CA10");
    }

    // YAML sintético: falta o en blanco -> MessagesFormatError(null).
    expect(loadAdminTexts(synthYaml())).toStrictEqual(
      Object.fromEntries(
        EXPECTED_ENTRIES.map(([prop, [key]]) => [prop, `V-${key}`]),
      ),
    );
    for (const [, [key]] of EXPECTED_ENTRIES) {
      for (const override of [null, "", "   "]) {
        let err: unknown;
        try {
          loadAdminTexts(synthYaml({ [key]: override }));
        } catch (e) {
          err = e;
        }
        expect(err, `${key}=${String(override)}`).toBeInstanceOf(
          MessagesFormatError,
        );
        expect((err as MessagesFormatError).line).toBeNull();
      }
    }

    // Columna de la API -> propiedad de AdminTexts.
    expect({ ...COLUMN_TEXTS }).toStrictEqual({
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
    });
    for (const column of [
      ...TRACE_COLUMNS,
      ...GAP_COLUMNS,
      ...WIKI_PAGE_COLUMNS,
      ...SKIPPED_COLUMNS,
      ...AUDIT_COLUMNS,
    ]) {
      expect(Object.keys(EXPECTED_TEXTS), column).toContain(
        COLUMN_TEXTS[column],
      );
    }
  });
});

// ---------------------------------------------------------------------------
// CA11 (archivos leídos como texto)
// ---------------------------------------------------------------------------

// Mismo criterio que _JSX_LITERAL_TEXT de server/tests/test_17_chat_screen.py.
const JSX_LITERAL_TEXT = />[ \t]*[A-Za-zÀ-ÿ¿¡][^<>{}\n]*<\//;

function expectAsciiWithoutLiterals(text: string, label: string): void {
  text.split("\n").forEach((line, i) => {
    expect(/^[\x00-\x7F]*$/.test(line), `${label}:${i + 1} no ASCII`).toBe(
      true,
    );
    expect(JSX_LITERAL_TEXT.test(line), `${label}:${i + 1} texto JSX`).toBe(
      false,
    );
  });
}

describe("@31 CA11 página y pantalla", () => {
  // No fija `<Header` ni `<SessionGate`: dependen de @32 (§0 del plan).
  it("test_31_ca11_page_text", () => {
    const page = read(PAGE_PATH);
    for (const required of [
      "// @31",
      "loadAdminTexts(",
      "<AdminScreen texts=",
    ]) {
      expect(page.includes(required), required).toBe(true);
    }
    expect(count(page, "readFileSync(")).toBe(1);
    expect(page.replace(/\s+/g, " ")).toContain(
      'path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml")',
    );
    for (const forbidden of ['"use client"', "fetch(", "process.env"]) {
      expect(page.includes(forbidden), forbidden).toBe(false);
    }
    expectAsciiWithoutLiterals(page, "admin/page.tsx");
  });

  it("test_31_ca11_screen_renders_every_section_and_notice", () => {
    const screen = read(SCREEN_PATH);

    // Carga una vez, con bandera de cancelación.
    expect(screen.split("\n")[0]).toBe('"use client";');
    expect(count(screen, "loadAdminScreen(")).toBe(1);
    for (const required of [
      "// @31",
      'window.location.assign("/login")',
      "let cancelled = false",
      "cancelled = true",
      "if (cancelled)",
      // Título y avisos.
      "texts.title",
      "texts.forbidden",
      "texts.unavailable",
      "texts.emptyList",
      "texts.invalidLines",
      // Secciones y subsecciones.
      "texts.tracesHeading",
      "texts.coverageHeading",
      "texts.totalsHeading",
      "texts.gapsHeading",
      "texts.wikiHeading",
      "texts.skippedHeading",
      "texts.auditHeading",
      // Estado de la wiki.
      "texts.indexPresent",
      "texts.indexMissing",
      "texts.pageCount",
      "<table",
    ]) {
      expect(screen.includes(required), required).toBe(true);
    }

    // Columnas: usadas fuera de los `import` (también los de varias líneas).
    const code = screen.replace(/^import\b[^;]*;/gm, "");
    for (const name of [
      "COLUMN_TEXTS",
      "TRACE_COLUMNS",
      "GAP_COLUMNS",
      "WIKI_PAGE_COLUMNS",
      "SKIPPED_COLUMNS",
      "AUDIT_COLUMNS",
    ]) {
      expect(new RegExp(`\\b${name}\\b`).test(code), name).toBe(true);
    }

    // Datos: sin contar `texts.invalidLines`, `texts.indexPresent`, etc.
    for (const field of [
      "rows",
      "totals",
      "invalidLines",
      "indexPresent",
      "pageCount",
      "pages",
      "skipped",
    ]) {
      expect(
        new RegExp(`(?<!\\btexts)\\.${field}\\b`).test(code),
        `.${field}`,
      ).toBe(true);
    }
  });

  it("test_31_ca11_screen_forbidden_strings", () => {
    const screen = read(SCREEN_PATH);
    for (const forbidden of [
      "fetch(",
      "fetchMe(",
      "localStorage",
      "sessionStorage",
      "document.cookie",
      "console.",
      "dangerouslySetInnerHTML",
      "innerHTML",
      "href",
      "src=",
      "setInterval",
      "setTimeout",
      "<canvas",
      "<svg",
      "<input",
      "<select",
      "onChange",
    ]) {
      expect(screen.includes(forbidden), forbidden).toBe(false);
    }
    expectAsciiWithoutLiterals(screen, "AdminScreen.tsx");
  });
});

// ---------------------------------------------------------------------------
// Parte 2: CA2, CA12 y CA15
// ---------------------------------------------------------------------------

const meOk = (roles: string[]): MeResult => ({
  kind: "ok",
  me: { accessId: "acc-1", roles },
});

describe("@31 CA2 headerAdminLink", () => {
  it("test_31_ca2_header_admin_link_only_admin", () => {
    for (const roles of [["admin"], ["user", "admin"]]) {
      expect(headerAdminLink(meOk(roles), MARK), json(roles)).toStrictEqual({
        href: "/admin",
        text: MARK,
      });
    }
    const hidden: SessionState[] = [
      ...[["user"], [], ["Admin"], ["administrator"]].map(meOk),
      { kind: "anonymous" },
      { kind: "unavailable" },
      { kind: "pending" },
    ];
    for (const state of hidden) {
      expect(headerAdminLink(state, MARK), json(state)).toBeNull();
    }
  });
});

describe("@31 CA12 enlace de Admin en el encabezado", () => {
  it("test_31_ca12_header_entry_and_text", () => {
    const header = read(HEADER_PATH);
    expect(count(header, "headerAdminLink(session, texts.adminLink)")).toBe(1);
    for (const forbidden of ['"/admin"', "roles"]) {
      expect(header.includes(forbidden), forbidden).toBe(false);
    }

    // El resultado se usa en los dos menús, directamente o con una función
    // local que ambos llaman.
    const link = /const (\w+) = headerAdminLink\(/.exec(header)?.[1];
    expect(link, "resultado de headerAdminLink").toBeDefined();
    const usesLink = (code: string): boolean =>
      code.includes(`${link}.href`) && code.includes(`${link}.text`);
    const helpers = [
      ...header.matchAll(/^  function (\w+)\([\s\S]*?^  \}$/gm),
    ].flatMap(([body, name]) => (usesLink(body) ? [name] : []));
    const menus = [...header.matchAll(/<nav\b[\s\S]*?<\/nav>/g)].map(
      ([menu]) => menu,
    );
    expect(menus.length, "menú de escritorio y móvil").toBe(2);
    for (const menu of menus) {
      expect(
        usesLink(menu) || helpers.some((name) => menu.includes(`{${name}(`)),
        menu,
      ).toBe(true);
    }

    // Texto: propiedad, clave única con su etiqueta encima y valor exacto.
    expect(HEADER_TEXT_KEYS.adminLink).toBe("header_admin_link");
    const yaml = read(MESSAGES_PATH);
    expect(loadHeaderTexts(yaml).adminLink).toBe("Administración");
    const lines = yaml.split("\n");
    const found = lines.flatMap((line, i) =>
      line.startsWith("header_admin_link:") ? [i] : [],
    );
    expect(found.length).toBe(1);
    expect(lines[found[0] - 1]).toBe("# @31 CA12");
  });
});

describe("@31 CA15 una sola consulta a /v1/me", () => {
  it("test_31_ca15_reuses_session_gate_result", async () => {
    // Sin Admin en `me`: ninguna llamada, aunque /v1/me dijera otra cosa.
    const closed: [MeResult, string][] = [
      [{ kind: "anonymous" }, "redirect_login"],
      [{ kind: "unavailable" }, "unavailable"],
      [meOk(["user"]), "forbidden"],
      [meOk([]), "forbidden"],
      [meOk(["Admin"]), "forbidden"],
    ];
    for (const [me, kind] of closed) {
      const { impl, calls } = adminRoutes(all(200));
      expect(await loadAdminScreen(impl, me), json(me)).toStrictEqual({ kind });
      expect(calls.length, json(me)).toBe(0);
    }

    // Con Admin: las cuatro rutas una vez cada una, sin /v1/me, y CA9 igual.
    const open: [Record<Name, number>, unknown][] = [
      [all(200), ready(all(200))],
      [all(503), ready(all(503))],
      [{ ...all(200), wiki: 503 }, ready({ ...all(200), wiki: 503 })],
      [{ ...all(200), audit: 403 }, { kind: "forbidden" }],
      [
        { traces: 503, coverage: 503, wiki: 403, audit: 401 },
        { kind: "redirect_login" },
      ],
    ];
    for (const [statuses, expected] of open) {
      const { impl, calls } = adminRoutes(statuses, NAMES, ["user"]);
      expect(
        await loadAdminScreen(impl, meOk(["admin"])),
        json(statuses),
      ).toStrictEqual(expected);
      expect(calls.map((c) => c.url).sort(), json(statuses)).toStrictEqual(
        Object.values(PATHS).sort(),
      );
    }

    // Error de red en las cuatro: no se rechaza.
    expect(
      await loadAdminScreen(fakeRoutes({}).impl, meOk(["admin"])),
    ).toStrictEqual(ready(all(503)));
  });

  it("test_31_ca15_screen_waits_while_pending", () => {
    const screen = read(SCREEN_PATH);
    expect(screen).toContain("useContext(MeContext)");
    const wait = screen.indexOf('me.kind === "pending"');
    expect(wait).toBeGreaterThan(-1);
    expect(wait).toBeLessThan(screen.indexOf("loadAdminScreen("));
    expect(screen).toContain("loadAdminScreen(globalThis.fetch, me)");
    // El efecto vuelve a correr cuando `me` deja de ser `pending` (§2).
    expect(screen).toContain("}, [me]);");

    // `pending` no es un MeResult: lo verifica `tsc`; la función no se ejecuta.
    const typeOnly = () =>
      // @ts-expect-error @31 CA15
      loadAdminScreen(fakeRoutes({}).impl, { kind: "pending" });
    expect(typeOnly).toBeTypeOf("function");

    const page = read(PAGE_PATH);
    for (const required of [
      "<SessionGate",
      'mode="protected"',
      "loadHeaderTexts(",
    ]) {
      expect(page.includes(required), required).toBe(true);
    }
    expect(page.includes("<Header")).toBe(false);
  });
});
