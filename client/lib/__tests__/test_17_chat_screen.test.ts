// @17 CA1 CA2 CA4 CA5 CA6 CA7 CA8 CA9 CA10
// Tests de client/lib/uiTexts.ts y client/lib/chatSession.ts (docs/plans/specs/beta-1-0/17-chat-screen-and-texts.md).
// Entorno node, sin red ni DOM: todos los `fetch` y cuerpos SSE son dobles; páginas sintéticas.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it, vi } from "vitest";
import { chatReducer, initialChatState } from "../chat";
import type {
  ChatAction,
  ChatEvent,
  ChatState,
  Coverage,
  Segment,
  SourcePage,
  Stage,
} from "../chat";
import {
  MessagesFormatError,
  UI_TEXT_KEYS,
  loadUiTexts,
  parseMessagesYaml,
} from "../uiTexts";
import type { UiTexts } from "../uiTexts";
import { createChatSession, deriveView, outcomeMessage } from "../chatSession";
import type { LocalNotice } from "../chatSession";

// ---------------------------------------------------------------------------
// Notación de @13 (copias propias, §1 "Convenciones para los criterios")
// ---------------------------------------------------------------------------

const enc = new TextEncoder();

const status = (stage: Stage): ChatEvent => ({
  name: "status",
  data: { stage },
});
const token = (text: string): ChatEvent => ({ name: "token", data: { text } });
const restart: ChatEvent = { name: "restart", data: {} };
const sources = (pages: SourcePage[]): ChatEvent => ({
  name: "sources",
  data: { pages },
});
const done = (coverage: Coverage): ChatEvent => ({
  name: "done",
  data: { coverage },
});
const error = (message: string): ChatEvent => ({
  name: "error",
  data: { message },
});

const sseText = (e: ChatEvent): string =>
  `event: ${e.name}\ndata: ${JSON.stringify(e.data)}\n\n`;
const sse = (e: ChatEvent): Uint8Array => enc.encode(sseText(e));

const ALFA: SourcePage = { id: "alfa", title: "Alfa" };

const SEQ_FULL: ChatEvent[] = [
  status("retrieving"),
  status("answering"),
  token("Uno [[p:alfa]]."),
  sources([ALFA]),
  done("full"),
];
const SEQ_PARTIAL: ChatEvent[] = [
  status("retrieving"),
  status("answering"),
  token("Uno [[p:alfa]]."),
  token("\n\nPARCIAL"),
  sources([ALFA]),
  done("partial"),
];
const SEQ_NONE: ChatEvent[] = [
  status("retrieving"),
  token("SIN"),
  sources([]),
  done("none"),
];
const SEQ_VIOLATION: ChatEvent[] = [
  status("retrieving"),
  status("answering"),
  token("Uno [[p:gamma]]."),
  restart,
  token("SIN"),
  sources([]),
  done("full"),
];

const T = (text: string): Segment => ({ kind: "text", text });
const C = (p: SourcePage): Segment => ({
  kind: "cite",
  id: p.id,
  title: p.title,
});

// Textos centinela (TX).
const TX: UiTexts = {
  questionLabel: "T-LABEL",
  sendButton: "T-SEND",
  thinking: "T-THINK",
  incompleteNotice: "T-INC",
  questionEmpty: "T-EMPTY",
  questionTooLong: "T-LONG",
  questionInvalid: "T-INV",
  unavailable: "T-UNAV",
  failed: "T-FAIL",
};

const ev = (event: ChatEvent): ChatAction => ({ type: "event", event });
const submit = (question: string): ChatAction => ({ type: "submit", question });
const fail = (message: string): ChatAction => ({ type: "fail", message });

// st(seq, n?): submit("q") y luego los primeros n eventos de seq (todos si se omite).
function st(seq: ChatEvent[], n?: number): ChatState {
  const s0 = chatReducer(initialChatState, submit("q"));
  return seq
    .slice(0, n ?? seq.length)
    .reduce((s, e) => chatReducer(s, ev(e)), s0);
}

// ---------------------------------------------------------------------------
// Dobles de red (copias propias de los de @13)
// ---------------------------------------------------------------------------

type Probe = { cancelled: boolean };

function body(
  chunks: Uint8Array[],
  opts: { hang?: boolean } = {},
): { stream: ReadableStream<Uint8Array>; probe: Probe } {
  const probe: Probe = { cancelled: false };
  const stream = new ReadableStream<Uint8Array>({
    start(controller) {
      for (const c of chunks) controller.enqueue(c);
      if (!opts.hang) controller.close();
    },
    cancel() {
      probe.cancelled = true;
    },
  });
  return { stream, probe };
}

type FetchCall = { url: string; init: RequestInit | undefined };

function fakeFetch(
  statusCode: number,
  headers: Record<string, string>,
  responseBody: BodyInit | null,
): { impl: typeof fetch; calls: FetchCall[] } {
  const calls: FetchCall[] = [];
  const impl = async (
    url: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    // Ignora init.signal a propósito: el aborto lo resuelve streamChat.
    calls.push({ url: String(url), init });
    return new Response(responseBody, { status: statusCode, headers });
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

function fakeFetchReject(err: unknown): {
  impl: typeof fetch;
  calls: FetchCall[];
} {
  const calls: FetchCall[] = [];
  const impl = (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return Promise.reject(err);
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

// Devuelve una respuesta nueva en cada llamada (un cuerpo solo se lee una vez).
function fakeFetchEach(make: (callIndex: number) => Response): {
  impl: typeof fetch;
  calls: FetchCall[];
} {
  const calls: FetchCall[] = [];
  const impl = async (
    url: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    calls.push({ url: String(url), init });
    return make(calls.length - 1);
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

const SSE_HEADERS = { "Content-Type": "text/event-stream; charset=utf-8" };
const JSON_HEADERS = { "Content-Type": "application/json" };

const sseResponse = (events: ChatEvent[]): Response =>
  new Response(body(events.map(sse)).stream, {
    status: 200,
    headers: SSE_HEADERS,
  });

// rec(): doble de dispatch que guarda acciones y mantiene el estado.
function rec(): {
  actions: ChatAction[];
  state: () => ChatState;
  dispatch: (action: ChatAction) => void;
} {
  const actions: ChatAction[] = [];
  let state: ChatState = initialChatState;
  return {
    actions,
    state: () => state,
    dispatch: (action: ChatAction) => {
      actions.push(action);
      state = chatReducer(state, action);
    },
  };
}

function setup(fetchImpl: typeof fetch) {
  const r = rec();
  const notices: LocalNotice[] = [];
  const session = createChatSession({
    dispatch: r.dispatch,
    onNotice: (n: LocalNotice) => void notices.push(n),
    texts: TX,
    fetchImpl,
  });
  return { ...r, notices, session };
}

function caught(fn: () => unknown): unknown {
  try {
    fn();
  } catch (e) {
    return e;
  }
  return undefined;
}

function expectFormatError(fn: () => unknown, line: number | null): Error {
  const err = caught(fn);
  expect(err).toBeInstanceOf(MessagesFormatError);
  expect((err as MessagesFormatError).line).toBe(line);
  return err as Error;
}

// ---------------------------------------------------------------------------
// CA1
// ---------------------------------------------------------------------------

describe("@17 CA1 lector mínimo de messages/es-CL.yaml", () => {
  // @17 CA1
  it("test_17_ca1_parse_messages_yaml_valid", () => {
    expect(parseMessagesYaml("# c\n\nk: \"a\"\nz: ''\n")).toStrictEqual({
      k: "a",
      z: "",
    });
    expect(
      parseMessagesYaml(String.raw`k: "di \"hola\" y \\ fin"` + "\n"),
    ).toStrictEqual({ k: 'di "hola" y \\ fin' });
    expect(parseMessagesYaml("k: 'it''s'\n")).toStrictEqual({ k: "it's" });
    expect(parseMessagesYaml('k: "Pensando…"')).toStrictEqual({
      k: "Pensando…",
    });
  });

  // @17 CA1
  it("test_17_ca1_parse_messages_yaml_errors_with_line", () => {
    const cases: [string, number][] = [
      ["k: plano\n", 1],
      ['a: "x"\nk: "sin cierre\n', 2],
      ['k: "a" # nota\n', 1],
      ['# c\n  k: "a"\n', 2],
      ['K: "a"\n', 1],
      ["k:\n  - x\n", 1],
      [String.raw`k: "a\nb"` + "\n", 1],
      ['k: "a"\nz: "b"\nk: "c"\n', 3],
    ];
    for (const [text, line] of cases) {
      expectFormatError(() => parseMessagesYaml(text), line);
    }
  });

  // @17 CA1
  it("test_17_ca1_parse_messages_yaml_error_does_not_copy_line", () => {
    const err = expectFormatError(
      () => parseMessagesYaml('k: "a"\nx: SECRETO\n'),
      2,
    );
    expect(err.message).not.toContain("SECRETO");
  });
});

// ---------------------------------------------------------------------------
// CA2
// ---------------------------------------------------------------------------

const SPEC_UI_TEXT_KEYS = {
  questionLabel: "chat_question_label",
  sendButton: "chat_send_button",
  thinking: "chat_thinking",
  incompleteNotice: "chat_incomplete_notice",
  questionEmpty: "chat_question_empty",
  questionTooLong: "question_too_long",
  questionInvalid: "chat_question_invalid",
  unavailable: "chat_service_unavailable",
  failed: "chat_connection_failed",
};

function yamlWith(values: Record<string, string>): string {
  return Object.entries(values)
    .map(([k, v]) => `${k}: "${v}"`)
    .join("\n");
}

function fullValues(): Record<string, string> {
  const values: Record<string, string> = {};
  for (const yamlKey of Object.values(UI_TEXT_KEYS)) {
    values[yamlKey] = `V-${yamlKey}`;
  }
  return values;
}

describe("@17 CA2 textos de la pantalla", () => {
  // @17 CA2
  it("test_17_ca2_load_ui_texts_a_exact_keys", () => {
    expect({ ...UI_TEXT_KEYS }).toStrictEqual(SPEC_UI_TEXT_KEYS);

    const text =
      "# extra\nno_answer: ''\notra_clave: \"x\"\n" + yamlWith(fullValues());
    const texts = loadUiTexts(text);

    const expected: Record<string, string> = {};
    for (const [prop, yamlKey] of Object.entries(UI_TEXT_KEYS)) {
      expected[prop] = `V-${yamlKey}`;
    }
    expect({ ...texts }).toStrictEqual(expected);
    expect(Object.keys(texts).sort()).toStrictEqual(
      Object.keys(UI_TEXT_KEYS).sort(),
    );
  });

  // @17 CA2
  it("test_17_ca2_load_ui_texts_b_missing_or_blank", () => {
    for (const yamlKey of Object.values(UI_TEXT_KEYS)) {
      const missing = fullValues();
      delete missing[yamlKey];
      expectFormatError(() => loadUiTexts(yamlWith(missing)), null);

      for (const blank of ["", "   "]) {
        const values = fullValues();
        values[yamlKey] = blank;
        expectFormatError(() => loadUiTexts(yamlWith(values)), null);
      }
    }
  });

  // @17 CA2
  it("test_17_ca2_load_ui_texts_c_real_messages_file", () => {
    const file = fileURLToPath(
      new URL("../../../server/messages/es-CL.yaml", import.meta.url),
    );
    const texts = loadUiTexts(readFileSync(file, "utf8"));
    expect(Object.keys(texts).sort()).toStrictEqual(
      Object.keys(UI_TEXT_KEYS).sort(),
    );
    for (const value of Object.values(texts)) {
      expect(typeof value).toBe("string");
      expect(value.trim()).not.toBe("");
    }
  });
});

// ---------------------------------------------------------------------------
// CA4
// ---------------------------------------------------------------------------

const IDLE_VIEW = {
  busy: false,
  thinking: null,
  segments: [],
  incompleteNotice: null,
  errorText: null,
  notice: null,
};
const THINKING_VIEW = { ...IDLE_VIEW, busy: true, thinking: "T-THINK" };

describe("@17 CA4 vista derivada", () => {
  // @17 CA4
  it("test_17_ca4_derive_view_initial", () => {
    expect(deriveView(initialChatState, null, TX)).toStrictEqual(IDLE_VIEW);
  });

  // @17 CA4
  it("test_17_ca4_derive_view_stage_does_not_change_view", () => {
    for (const n of [0, 1, 2]) {
      expect(deriveView(st(SEQ_FULL, n), null, TX)).toStrictEqual(
        THINKING_VIEW,
      );
    }
  });

  // @17 CA4
  it("test_17_ca4_derive_view_visible_text_hides_thinking", () => {
    const view = deriveView(
      st([status("retrieving"), status("answering"), token("Uno [[p:al")]),
      null,
      TX,
    );
    expect(view.busy).toBe(true);
    expect(view.thinking).toBeNull();
    expect(view.segments).toStrictEqual([T("Uno ")]);
  });

  // @17 CA4
  it("test_17_ca4_derive_view_only_partial_marker_keeps_thinking", () => {
    const view = deriveView(
      st([status("retrieving"), status("answering"), token("[[p:al")]),
      null,
      TX,
    );
    expect(view.busy).toBe(true);
    expect(view.thinking).toBe("T-THINK");
    expect(view.segments).toStrictEqual([]);
  });

  // @17 CA4
  it("test_17_ca4_derive_view_thinking_after_restart", () => {
    const view = deriveView(st(SEQ_VIOLATION, 4), null, TX);
    expect(view.busy).toBe(true);
    expect(view.thinking).toBe("T-THINK");
    expect(view.segments).toStrictEqual([]);
  });

  // @17 CA4
  it("test_17_ca4_derive_view_full", () => {
    expect(deriveView(st(SEQ_FULL), null, TX)).toStrictEqual({
      busy: false,
      thinking: null,
      segments: [T("Uno "), C(ALFA), T(".")],
      incompleteNotice: null,
      errorText: null,
      notice: null,
    });
  });

  // @17 CA4
  it("test_17_ca4_derive_view_partial_no_extra_notice", () => {
    const view = deriveView(st(SEQ_PARTIAL), null, TX);
    expect(view.segments).toStrictEqual([
      T("Uno "),
      C(ALFA),
      T(".\n\nPARCIAL"),
    ]);
    expect(view.incompleteNotice).toBeNull();
    expect(view.errorText).toBeNull();
    expect(JSON.stringify(view).split("PARCIAL").length - 1).toBe(1);
  });

  // @17 CA4
  it("test_17_ca4_derive_view_none", () => {
    const view = deriveView(st(SEQ_NONE), null, TX);
    expect(view.segments).toStrictEqual([T("SIN")]);
    expect(view.segments.some((s) => s.kind === "cite")).toBe(false);
    expect(view.incompleteNotice).toBeNull();
    expect(view.errorText).toBeNull();
    expect(view.notice).toBeNull();
  });

  // @17 CA4
  it("test_17_ca4_derive_view_error_with_partial_text", () => {
    const state = st([
      status("retrieving"),
      status("answering"),
      token("Uno [[p:al"),
      error("FALLO"),
    ]);
    expect(deriveView(state, null, TX)).toStrictEqual({
      busy: false,
      thinking: null,
      segments: [T("Uno ")],
      incompleteNotice: "T-INC",
      errorText: "FALLO",
      notice: null,
    });
  });

  // @17 CA4
  it("test_17_ca4_derive_view_error_without_text", () => {
    const state = st([status("retrieving"), error("FALLO")]);
    expect(deriveView(state, null, TX)).toStrictEqual({
      ...IDLE_VIEW,
      errorText: "FALLO",
    });
  });

  // @17 CA4
  it("test_17_ca4_derive_view_local_notice", () => {
    const expectedNotice: Record<"empty" | "too_long", string> = {
      empty: "T-EMPTY",
      too_long: "T-LONG",
    };
    for (const state of [initialChatState, st(SEQ_FULL)]) {
      const base = deriveView(state, null, TX);
      for (const notice of ["empty", "too_long"] as const) {
        expect(deriveView(state, notice, TX)).toStrictEqual({
          ...base,
          notice: expectedNotice[notice],
        });
      }
    }
  });
});

// ---------------------------------------------------------------------------
// CA5
// ---------------------------------------------------------------------------

describe("@17 CA5 texto para cada resultado del envío", () => {
  // @17 CA5
  it("test_17_ca5_outcome_message", () => {
    expect(outcomeMessage({ kind: "completed" }, TX)).toBeNull();
    expect(outcomeMessage({ kind: "aborted" }, TX)).toBeNull();
    expect(outcomeMessage({ kind: "too_long", message: "LARGO" }, TX)).toBe(
      "LARGO",
    );
    expect(outcomeMessage({ kind: "invalid" }, TX)).toBe("T-INV");
    expect(outcomeMessage({ kind: "unavailable" }, TX)).toBe("T-UNAV");
    expect(outcomeMessage({ kind: "failed" }, TX)).toBe("T-FAIL");
    // @27 CA10 el 401 session_required no muestra texto (se navega a /login)
    expect(outcomeMessage({ kind: "session_required" }, TX)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// CA6
// ---------------------------------------------------------------------------

describe("@17 CA6 envío exitoso", () => {
  // @17 CA6
  it("test_17_ca6_session_send_success", async () => {
    const f = fakeFetch(200, SSE_HEADERS, body(SEQ_FULL.map(sse)).stream);
    const s = setup(f.impl);

    expect(await s.session.send("  hola  ")).toBe("completed");

    expect(f.calls).toHaveLength(1);
    expect(f.calls[0].init?.body).toBe(
      JSON.stringify({ question: "  hola  " }),
    );
    expect(s.notices).toStrictEqual([null]);
    expect(s.actions).toStrictEqual([submit("  hola  "), ...SEQ_FULL.map(ev)]);
    expect(s.state()).toStrictEqual({
      phase: "done",
      question: "  hola  ",
      answer: "Uno [[p:alfa]].",
      sources: [ALFA],
      coverage: "full",
      errorMessage: null,
    });
  });
});

// ---------------------------------------------------------------------------
// CA7
// ---------------------------------------------------------------------------

describe("@17 CA7 validación local antes de enviar", () => {
  // @17 CA7
  it("test_17_ca7_session_local_validation", async () => {
    const cases: [string, "empty" | "too_long"][] = [
      ["", "empty"],
      ["   ", "empty"],
      [" ".repeat(1001), "empty"],
      ["a".repeat(1001), "too_long"],
    ];
    for (const [q, expected] of cases) {
      const f = fakeFetch(200, SSE_HEADERS, body(SEQ_FULL.map(sse)).stream);
      const s = setup(f.impl);
      expect(await s.session.send(q)).toBe(expected);
      expect(s.notices[s.notices.length - 1]).toBe(expected);
      expect(f.calls).toHaveLength(0);
      expect(s.actions).toStrictEqual([]);
    }
  });
});

// ---------------------------------------------------------------------------
// CA8
// ---------------------------------------------------------------------------

const FORBIDDEN_IN_SCREEN = [
  "422",
  "503",
  "500",
  "404",
  "invalid_question",
  "question_too_long",
  "chat_unavailable",
  "/chat/stream",
  "SECRETO-RED",
  "/ruta/abs",
  "TypeError",
];

type Ca8Case = {
  name: string;
  fetchImpl: () => typeof fetch;
  kind: string;
  events: ChatEvent[];
  failText: string | null; // null: sin acción fail
  errorText: string;
  incompleteNotice: string | null;
};

const json = (value: unknown): string => JSON.stringify(value);

const CA8_CASES: Ca8Case[] = [
  {
    name: "422 question_too_long",
    fetchImpl: () =>
      fakeFetch(
        422,
        JSON_HEADERS,
        json({ error: "question_too_long", message: "LARGO" }),
      ).impl,
    kind: "too_long",
    events: [],
    failText: "LARGO",
    errorText: "LARGO",
    incompleteNotice: null,
  },
  {
    name: "422 invalid_question",
    fetchImpl: () =>
      fakeFetch(422, JSON_HEADERS, json({ error: "invalid_question" })).impl,
    kind: "invalid",
    events: [],
    failText: "T-INV",
    errorText: "T-INV",
    incompleteNotice: null,
  },
  {
    name: "503 chat_unavailable",
    fetchImpl: () =>
      fakeFetch(503, JSON_HEADERS, json({ error: "chat_unavailable" })).impl,
    kind: "unavailable",
    events: [],
    failText: "T-UNAV",
    errorText: "T-UNAV",
    incompleteNotice: null,
  },
  {
    name: "500",
    fetchImpl: () =>
      fakeFetch(500, JSON_HEADERS, json({ detail: "Internal Server Error" }))
        .impl,
    kind: "failed",
    events: [],
    failText: "T-FAIL",
    errorText: "T-FAIL",
    incompleteNotice: null,
  },
  {
    name: "404",
    fetchImpl: () => fakeFetch(404, {}, null).impl,
    kind: "failed",
    events: [],
    failText: "T-FAIL",
    errorText: "T-FAIL",
    incompleteNotice: null,
  },
  {
    name: "fetch rechazado",
    fetchImpl: () =>
      fakeFetchReject(new TypeError("SECRETO-RED /ruta/abs")).impl,
    kind: "failed",
    events: [],
    failText: "T-FAIL",
    errorText: "T-FAIL",
    incompleteNotice: null,
  },
  {
    name: "200 SSE sin done",
    fetchImpl: () =>
      fakeFetch(
        200,
        SSE_HEADERS,
        body([sse(status("retrieving")), sse(token("Uno"))]).stream,
      ).impl,
    kind: "failed",
    events: [status("retrieving"), token("Uno")],
    failText: "T-FAIL",
    errorText: "T-FAIL",
    incompleteNotice: "T-INC",
  },
  {
    name: "200 SSE con error de la API",
    fetchImpl: () =>
      fakeFetch(
        200,
        SSE_HEADERS,
        body([sse(status("retrieving")), sse(error("FALLO"))]).stream,
      ).impl,
    kind: "completed",
    events: [status("retrieving"), error("FALLO")],
    failText: null,
    errorText: "FALLO",
    incompleteNotice: null,
  },
];

describe("@17 CA8 errores sin códigos ni rutas", () => {
  for (const c of CA8_CASES) {
    // @17 CA8
    it(`test_17_ca8_session_errors_without_codes (${c.name})`, async () => {
      const s = setup(c.fetchImpl());

      expect(await s.session.send("q")).toBe(c.kind);

      const expectedActions: ChatAction[] = [
        submit("q"),
        ...c.events.map(ev),
        ...(c.failText === null ? [] : [fail(c.failText)]),
      ];
      expect(s.actions).toStrictEqual(expectedActions);

      const view = deriveView(s.state(), null, TX);
      expect(view.errorText).toBe(c.errorText);
      expect(view.incompleteNotice).toBe(c.incompleteNotice);

      const shown = JSON.stringify(s.actions) + JSON.stringify(view);
      for (const forbidden of FORBIDDEN_IN_SCREEN) {
        expect(shown).not.toContain(forbidden);
      }
    });
  }
});

// ---------------------------------------------------------------------------
// CA9
// ---------------------------------------------------------------------------

describe("@17 CA9 una pregunta a la vez", () => {
  // @17 CA9
  it("test_17_ca9_session_one_question_at_a_time", async () => {
    const hanging = body([sse(status("retrieving"))], { hang: true });
    const f = fakeFetchEach(
      () => new Response(hanging.stream, { status: 200, headers: SSE_HEADERS }),
    );
    const s = setup(f.impl);

    const p1 = s.session.send("q1");
    expect(await s.session.send("q2")).toBe("busy");

    const noticesBefore = [...s.notices];
    expect(await s.session.send("")).toBe("busy");
    expect(s.notices).toStrictEqual(noticesBefore);

    await vi.waitFor(() =>
      expect(s.actions).toContainEqual(ev(status("retrieving"))),
    );
    expect(f.calls).toHaveLength(1);
    expect(s.actions).not.toContainEqual(submit("q2"));
    expect(s.actions).not.toContainEqual(submit(""));

    s.session.dispose();
    expect(await p1).toBe("aborted");
  });

  // @17 CA9
  it("test_17_ca9_session_next_question_after_finish", async () => {
    const f = fakeFetchEach(() => sseResponse(SEQ_FULL));
    const s = setup(f.impl);

    expect(await s.session.send("q1")).toBe("completed");
    expect(await s.session.send("q2")).toBe("completed");
    expect(f.calls).toHaveLength(2);
    expect(s.actions).toContainEqual(submit("q2"));
    s.session.dispose();
  });
});

// ---------------------------------------------------------------------------
// CA10
// ---------------------------------------------------------------------------

describe("@17 CA10 cierre de la pantalla (aborto)", () => {
  // @17 CA10
  it("test_17_ca10_session_dispose_aborts", async () => {
    const hanging = body([sse(status("retrieving"))], { hang: true });
    const f = fakeFetch(200, SSE_HEADERS, hanging.stream);
    const s = setup(f.impl);

    const p = s.session.send("q");
    await vi.waitFor(() =>
      expect(s.actions).toContainEqual(ev(status("retrieving"))),
    );
    const before = s.actions.length;

    s.session.dispose();
    expect(await p).toBe("aborted");
    await vi.waitFor(() => expect(hanging.probe.cancelled).toBe(true));
    expect(s.actions).toHaveLength(before);
    expect(s.actions.some((a) => a.type === "fail")).toBe(false);

    expect(await s.session.send("otra")).toBe("aborted");
    expect(f.calls).toHaveLength(1);
    expect(s.actions).toHaveLength(before);

    expect(() => s.session.dispose()).not.toThrow();
  });

  // @17 CA10
  it("test_17_ca10_session_dispose_without_send_is_idempotent", () => {
    const f = fakeFetch(200, SSE_HEADERS, body(SEQ_FULL.map(sse)).stream);
    const s = setup(f.impl);
    expect(() => s.session.dispose()).not.toThrow();
    expect(() => s.session.dispose()).not.toThrow();
    expect(f.calls).toHaveLength(0);
    expect(s.actions).toStrictEqual([]);
  });
});
