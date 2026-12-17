// @13 CA1 CA2 CA3 CA4 CA5 CA6 CA7 CA8 CA9 CA10 CA11 CA12 CA13
// Tests de client/lib/chat.ts (docs/plans/specs/beta-1-0/13-chat-page-stream-logic.md).
// Sin red: todos los `fetch` son dobles; páginas sintéticas (ALFA, BETA).
import { describe, expect, it, vi } from "vitest";
import {
  CHAT_STREAM_PATH,
  MAX_QUESTION_CHARS,
  SseProtocolError,
  chatReducer,
  checkQuestion,
  createSseParser,
  initialChatState,
  isAnswerIncomplete,
  segmentAnswer,
  streamChat,
} from "../chat";
import type {
  ChatAction,
  ChatEvent,
  ChatState,
  Coverage,
  Segment,
  SourcePage,
  Stage,
} from "../chat";

// ---------------------------------------------------------------------------
// Convenciones del plan (§1 "Convenciones para los criterios")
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
const sseRaw = (name: string, dataJson: string): Uint8Array =>
  enc.encode(`event: ${name}\ndata: ${dataJson}\n\n`);
const sseAll = (events: ChatEvent[]): Uint8Array =>
  enc.encode(events.map(sseText).join(""));

function concat(parts: Uint8Array[]): Uint8Array {
  const total = parts.reduce((n, p) => n + p.length, 0);
  const out = new Uint8Array(total);
  let offset = 0;
  for (const p of parts) {
    out.set(p, offset);
    offset += p.length;
  }
  return out;
}

const ALFA: SourcePage = { id: "alfa", title: "Alfa" };
const BETA: SourcePage = { id: "beta", title: "Beta" };
const S: SourcePage[] = [ALFA, BETA];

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

// ---------------------------------------------------------------------------
// Dobles de red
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
    // Ignora init.signal a propósito (ver "Dobles de red").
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

function fakeFetchPending(): { impl: typeof fetch; calls: FetchCall[] } {
  const calls: FetchCall[] = [];
  const impl = (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return new Promise<Response>(() => {});
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

function fakeFetchHonorsSignal(): { impl: typeof fetch; calls: FetchCall[] } {
  const calls: FetchCall[] = [];
  const impl = (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return new Promise<Response>((_resolve, reject) => {
      const signal = init?.signal;
      const fail = () => reject(new DOMException("aborted", "AbortError"));
      if (signal?.aborted) fail();
      else signal?.addEventListener("abort", fail, { once: true });
    });
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

const SSE_HEADERS = { "Content-Type": "text/event-stream; charset=utf-8" };
const JSON_HEADERS = { "Content-Type": "application/json" };

function recorder(): { events: ChatEvent[]; onEvent: (e: ChatEvent) => void } {
  const events: ChatEvent[] = [];
  return { events, onEvent: (e: ChatEvent) => void events.push(e) };
}

async function expectCancelled(probe: Probe): Promise<void> {
  await vi.waitFor(() => expect(probe.cancelled).toBe(true));
}

// ---------------------------------------------------------------------------
// Reductor: utilidades
// ---------------------------------------------------------------------------

const ev = (event: ChatEvent): ChatAction => ({ type: "event", event });

function run(
  state: ChatState,
  events: ChatEvent[],
  reducer: (s: ChatState, a: ChatAction) => ChatState = chatReducer,
): ChatState {
  return events.reduce((s, e) => reducer(s, ev(e)), state);
}

function deepFreeze<T>(value: T): T {
  if (value !== null && typeof value === "object" && !Object.isFrozen(value)) {
    Object.freeze(value);
    for (const v of Object.values(value as object)) deepFreeze(v);
  }
  return value;
}

const submitQ = (s: ChatState = initialChatState): ChatState =>
  chatReducer(s, { type: "submit", question: "q" });

// ---------------------------------------------------------------------------
// CA1
// ---------------------------------------------------------------------------

describe("@13 CA1 validación de la pregunta", () => {
  // @13 CA1
  it("test_13_ca1_check_question", () => {
    expect(MAX_QUESTION_CHARS).toBe(1000);

    for (const raw of ["", "   ", "\n\t ", " ".repeat(1001)]) {
      expect(checkQuestion(raw)).toBe("empty");
    }
    for (const raw of ["a".repeat(1000), "ñ".repeat(1000), "😀".repeat(1000)]) {
      expect(checkQuestion(raw)).toBe("ok");
    }
    for (const raw of ["a".repeat(1001), "😀".repeat(1001)]) {
      expect(checkQuestion(raw)).toBe("too_long");
    }
  });
});

// ---------------------------------------------------------------------------
// CA2
// ---------------------------------------------------------------------------

describe("@13 CA2 lectura del SSE", () => {
  const seq: ChatEvent[] = SEQ_FULL.map((e) =>
    e.name === "token" ? token("Año [[p:alfa]].") : e,
  );
  const bytes = sseAll(seq);

  function feed(chunks: Uint8Array[]): { all: ChatEvent[]; tail: ChatEvent[] } {
    const p = createSseParser();
    const all: ChatEvent[] = [];
    for (const c of chunks) all.push(...p.push(c));
    const tail = p.end();
    all.push(...tail);
    return { all, tail };
  }

  // @13 CA2
  it("test_13_ca2_sse_parser_chunking_and_extra_keys (a) un solo push", () => {
    const { all, tail } = feed([bytes]);
    expect(all).toStrictEqual(seq);
    expect(tail).toStrictEqual([]);
  });

  it("test_13_ca2_sse_parser_chunking_and_extra_keys (b) un byte por push", () => {
    const chunks: Uint8Array[] = [];
    for (let i = 0; i < bytes.length; i++) chunks.push(bytes.slice(i, i + 1));
    const { all, tail } = feed(chunks);
    expect(all).toStrictEqual(seq);
    expect(tail).toStrictEqual([]);
  });

  it("test_13_ca2_sse_parser_chunking_and_extra_keys (c) corte en medio de ñ", () => {
    const enye = enc.encode("ñ");
    expect(enye.length).toBe(2);
    let cut = -1;
    for (let i = 0; i < bytes.length - 1; i++) {
      if (bytes[i] === enye[0] && bytes[i + 1] === enye[1]) {
        cut = i + 1;
        break;
      }
    }
    expect(cut).toBeGreaterThan(0);
    const { all, tail } = feed([bytes.slice(0, cut), bytes.slice(cut)]);
    expect(all).toStrictEqual(seq);
    expect(tail).toStrictEqual([]);
  });

  it("test_13_ca2_sse_parser_chunking_and_extra_keys (d) claves extra descartadas", () => {
    const rows: [Uint8Array, ChatEvent][] = [
      [sseRaw("restart", '{"x":1}'), { name: "restart", data: {} }],
      [
        sseRaw("token", '{"text":"a","y":2}'),
        { name: "token", data: { text: "a" } },
      ],
      [
        sseRaw(
          "sources",
          '{"pages":[{"id":"alfa","title":"Alfa","path":"x"}],"z":0}',
        ),
        { name: "sources", data: { pages: [{ id: "alfa", title: "Alfa" }] } },
      ],
      [
        sseRaw("done", '{"coverage":"none","k":"v"}'),
        { name: "done", data: { coverage: "none" } },
      ],
    ];
    for (const [block, expected] of rows) {
      const p = createSseParser();
      expect(p.push(block)).toStrictEqual([expected]);
      expect(p.end()).toStrictEqual([]);
    }
  });
});

// ---------------------------------------------------------------------------
// CA3
// ---------------------------------------------------------------------------

describe("@13 CA3 SSE inválido", () => {
  const invalidBlocks: string[] = [
    // nombre fuera de SSE_EVENTS
    "event: otro\ndata: {}\n\n",
    // sin línea event / sin línea data
    'data: {"text":"a"}\n\n',
    "event: restart\n\n",
    // línea que no empieza con "event: " ni "data: "
    "event: restart\ndata: {}\nx: y\n\n",
    "event: restart\nid: 1\ndata: {}\n\n",
    // data no JSON o no objeto
    "event: token\ndata: no-json\n\n",
    'event: token\ndata: ["a"]\n\n',
    'event: token\ndata: "a"\n\n',
    "event: token\ndata: null\n\n",
    "event: token\ndata: 1\n\n",
    // forma incorrecta
    'event: status\ndata: {"stage":"otra"}\n\n',
    "event: status\ndata: {}\n\n",
    'event: token\ndata: {"text":1}\n\n',
    "event: token\ndata: {}\n\n",
    'event: sources\ndata: {"pages":{}}\n\n',
    "event: sources\ndata: {}\n\n",
    'event: sources\ndata: {"pages":[{"id":"alfa"}]}\n\n',
    'event: sources\ndata: {"pages":[{"title":"Alfa"}]}\n\n',
    'event: sources\ndata: {"pages":[{"id":1,"title":"Alfa"}]}\n\n',
    'event: sources\ndata: {"pages":[{"id":"alfa","title":null}]}\n\n',
    'event: sources\ndata: {"pages":["alfa"]}\n\n',
    'event: done\ndata: {"coverage":"otra"}\n\n',
    "event: done\ndata: {}\n\n",
    'event: error\ndata: {"message":5}\n\n',
    "event: error\ndata: {}\n\n",
  ];

  // @13 CA3
  it("test_13_ca3_sse_protocol_errors push lanza SseProtocolError", () => {
    for (const block of invalidBlocks) {
      const p = createSseParser();
      expect(() => p.push(enc.encode(block)), block).toThrow(SseProtocolError);
    }
  });

  it("test_13_ca3_sse_protocol_errors end con bloque incompleto", () => {
    for (const partial of [
      'event: token\ndata: {"text":"a"}\n',
      'event: token\ndata: {"text":"a"}',
      "event: tok",
    ]) {
      const p = createSseParser();
      expect(p.push(enc.encode(partial))).toStrictEqual([]);
      expect(() => p.end(), partial).toThrow(SseProtocolError);
    }
  });
});

// ---------------------------------------------------------------------------
// CA4
// ---------------------------------------------------------------------------

describe("@13 CA4 estado con cobertura completa", () => {
  // @13 CA4
  it("test_13_ca4_reducer_full", () => {
    expect(initialChatState).toStrictEqual({
      phase: "idle",
      question: "",
      answer: "",
      sources: [],
      coverage: null,
      errorMessage: null,
    });

    const s0 = submitQ();
    expect(s0.phase).toBe("waiting");
    expect(s0.question).toBe("q");

    const s1 = chatReducer(s0, ev(SEQ_FULL[0]));
    expect(s1.phase).toBe("retrieving");
    const s2 = chatReducer(s1, ev(SEQ_FULL[1]));
    expect(s2.phase).toBe("answering");

    expect(run(s0, SEQ_FULL)).toStrictEqual({
      phase: "done",
      question: "q",
      answer: "Uno [[p:alfa]].",
      sources: [ALFA],
      coverage: "full",
      errorMessage: null,
    });
  });
});

// ---------------------------------------------------------------------------
// CA5
// ---------------------------------------------------------------------------

describe("@13 CA5 cobertura parcial y sin cobertura", () => {
  // @13 CA5
  it("test_13_ca5_reducer_partial_and_none", () => {
    const s0 = submitQ();

    expect(run(s0, SEQ_PARTIAL)).toStrictEqual({
      phase: "done",
      question: "q",
      answer: "Uno [[p:alfa]].\n\nPARCIAL",
      sources: [ALFA],
      coverage: "partial",
      errorMessage: null,
    });

    const afterToken = run(s0, SEQ_NONE.slice(0, 2));
    expect(afterToken.phase).toBe("retrieving");
    expect(afterToken.answer).toBe("SIN");

    expect(run(s0, SEQ_NONE)).toStrictEqual({
      phase: "done",
      question: "q",
      answer: "SIN",
      sources: [],
      coverage: "none",
      errorMessage: null,
    });
  });
});

// ---------------------------------------------------------------------------
// CA6
// ---------------------------------------------------------------------------

describe("@13 CA6 reinicio", () => {
  // @13 CA6
  it("test_13_ca6_reducer_restart", () => {
    const s0 = submitQ();
    expect(run(s0, SEQ_VIOLATION)).toStrictEqual({
      phase: "done",
      question: "q",
      answer: "SIN",
      sources: [],
      coverage: "full",
      errorMessage: null,
    });

    const variant = run(s0, [
      status("retrieving"),
      status("answering"),
      token("A"),
      restart,
      token("B"),
    ]);
    expect(variant.answer).toBe("B");
  });
});

// ---------------------------------------------------------------------------
// CA7
// ---------------------------------------------------------------------------

describe("@13 CA7 error con texto parcial conservado", () => {
  // @13 CA7
  it("test_13_ca7_reducer_error_keeps_partial_text (a) marcador a medio llegar", () => {
    const s = run(submitQ(), [
      status("retrieving"),
      status("answering"),
      token("Uno [[p:al"),
      error("FALLO"),
    ]);
    expect(s).toStrictEqual({
      phase: "error",
      question: "q",
      answer: "Uno [[p:al",
      sources: [],
      coverage: null,
      errorMessage: "FALLO",
    });
    expect(isAnswerIncomplete(s)).toBe(true);
    expect(segmentAnswer(s.answer, s.sources, false)).toStrictEqual([
      T("Uno "),
    ]);
  });

  it("test_13_ca7_reducer_error_keeps_partial_text (b) conserva answer y sources", () => {
    const s = run(submitQ(), [
      status("retrieving"),
      token("Uno [[p:alfa]]."),
      sources([ALFA]),
      error("FALLO"),
    ]);
    expect(s).toStrictEqual({
      phase: "error",
      question: "q",
      answer: "Uno [[p:alfa]].",
      sources: [ALFA],
      coverage: null,
      errorMessage: "FALLO",
    });
    expect(segmentAnswer(s.answer, s.sources, false)).toStrictEqual([
      T("Uno "),
      C(ALFA),
      T("."),
    ]);
  });

  it("test_13_ca7_reducer_error_keeps_partial_text (c) acción fail", () => {
    const answering = run(submitQ(), [
      status("retrieving"),
      status("answering"),
      token("Uno"),
    ]);
    const s = chatReducer(answering, { type: "fail", message: "X" });
    expect(s).toStrictEqual({
      phase: "error",
      question: "q",
      answer: "Uno",
      sources: [],
      coverage: null,
      errorMessage: "X",
    });
    expect(isAnswerIncomplete(s)).toBe(true);

    const waiting = submitQ();
    const retrieving = run(waiting, [status("retrieving")]);
    for (const from of [waiting, retrieving]) {
      const f = chatReducer(from, { type: "fail", message: "X" });
      expect(f.phase).toBe("error");
      expect(f.answer).toBe("");
      expect(f.errorMessage).toBe("X");
      expect(isAnswerIncomplete(f)).toBe(false);
    }
  });

  it("test_13_ca7_reducer_error_keeps_partial_text (d) false fuera de error", () => {
    expect(isAnswerIncomplete(initialChatState)).toBe(false);
    for (const seq of [SEQ_FULL, SEQ_PARTIAL, SEQ_NONE, SEQ_VIOLATION]) {
      expect(isAnswerIncomplete(run(submitQ(), seq))).toBe(false);
    }
  });
});

// ---------------------------------------------------------------------------
// CA8
// ---------------------------------------------------------------------------

describe("@13 CA8 acciones ignoradas y pureza", () => {
  const waiting = () => submitQ();
  const retrieving = () => run(submitQ(), [status("retrieving")]);
  const answering = () =>
    run(submitQ(), [status("retrieving"), status("answering"), token("Uno")]);
  const doneState = () => run(submitQ(), SEQ_FULL);
  const errorState = () =>
    run(submitQ(), [status("retrieving"), token("Uno [[p:al"), error("FALLO")]);

  const allActions: ChatAction[] = [
    ev(status("retrieving")),
    ev(status("answering")),
    ev(token("Z")),
    ev(restart),
    ev(sources([BETA])),
    ev(done("partial")),
    ev(error("OTRO")),
    { type: "fail", message: "Y" },
  ];

  // @13 CA8
  it("test_13_ca8_reducer_ignored_actions_and_purity submit en curso se ignora", () => {
    for (const make of [waiting, retrieving, answering]) {
      const s = make();
      const snapshot = structuredClone(s);
      expect(
        chatReducer(s, { type: "submit", question: "otra" }),
      ).toStrictEqual(snapshot);
    }
  });

  it("test_13_ca8_reducer_ignored_actions_and_purity event/fail en idle, done o error", () => {
    for (const make of [() => initialChatState, doneState, errorState]) {
      for (const action of allActions) {
        const s = make();
        const snapshot = structuredClone(s);
        expect(chatReducer(s, action), JSON.stringify(action)).toStrictEqual(
          snapshot,
        );
      }
    }
    const afterDone = chatReducer(doneState(), ev(token("Z")));
    expect(afterDone.answer).toBe("Uno [[p:alfa]].");
    const afterError = chatReducer(errorState(), ev(token("Z")));
    expect(afterError.answer).toBe("Uno [[p:al");
  });

  it("test_13_ca8_reducer_ignored_actions_and_purity submit desde done o error", () => {
    for (const make of [doneState, errorState]) {
      expect(
        chatReducer(make(), { type: "submit", question: "nueva" }),
      ).toStrictEqual({
        phase: "waiting",
        question: "nueva",
        answer: "",
        sources: [],
        coverage: null,
        errorMessage: null,
      });
    }
  });

  it("test_13_ca8_reducer_ignored_actions_and_purity no muta la entrada", () => {
    const frozen = (s: ChatState, a: ChatAction): ChatState =>
      chatReducer(deepFreeze(structuredClone(s)), a);

    const s0 = frozen(deepFreeze(structuredClone(initialChatState)), {
      type: "submit",
      question: "q",
    });
    expect(s0.phase).toBe("waiting");

    expect(run(s0, SEQ_FULL, frozen)).toStrictEqual(run(submitQ(), SEQ_FULL));
    expect(run(s0, SEQ_FULL, frozen).answer).toBe("Uno [[p:alfa]].");
    expect(run(s0, SEQ_PARTIAL, frozen).coverage).toBe("partial");
    expect(run(s0, SEQ_NONE, frozen).answer).toBe("SIN");
    expect(run(s0, SEQ_VIOLATION, frozen).answer).toBe("SIN");

    const errored = run(
      s0,
      [status("retrieving"), token("Uno [[p:alfa]]."), sources([ALFA])],
      frozen,
    );
    expect(frozen(errored, ev(error("FALLO")))).toStrictEqual({
      phase: "error",
      question: "q",
      answer: "Uno [[p:alfa]].",
      sources: [ALFA],
      coverage: null,
      errorMessage: "FALLO",
    });
    expect(frozen(errored, { type: "fail", message: "X" }).errorMessage).toBe(
      "X",
    );

    // Las acciones ignoradas sobre estados congelados tampoco lanzan.
    const doneFrozen = deepFreeze(run(submitQ(), SEQ_FULL));
    expect(() => chatReducer(doneFrozen, ev(token("Z")))).not.toThrow();
    expect(
      chatReducer(doneFrozen, { type: "submit", question: "nueva" }).phase,
    ).toBe("waiting");
  });
});

// ---------------------------------------------------------------------------
// CA9
// ---------------------------------------------------------------------------

describe("@13 CA9 petición y stream exitoso", () => {
  // @13 CA9
  it("test_13_ca9_stream_request_and_success", async () => {
    expect(CHAT_STREAM_PATH).toBe("/chat/stream");

    const all = sseAll(SEQ_FULL);
    const chunks = [all.slice(0, 7), all.slice(7, 61), all.slice(61)];
    const { stream } = body(chunks);
    const { impl, calls } = fakeFetch(200, SSE_HEADERS, stream);
    const ac = new AbortController();
    const { events, onEvent } = recorder();

    const result = await streamChat("  hola  ", onEvent, {
      fetchImpl: impl,
      signal: ac.signal,
    });

    expect(result).toStrictEqual({ kind: "completed" });
    expect(calls).toHaveLength(1);
    const { url, init } = calls[0];
    expect(url).toBe("/chat/stream");
    expect(init?.method).toBe("POST");
    const headers = new Headers(init?.headers);
    expect(headers.get("Content-Type")).toBe("application/json");
    expect(headers.get("Accept")).toBe("text/event-stream");
    expect(init?.body).toBe(JSON.stringify({ question: "  hola  " }));
    expect(init?.signal).toBe(ac.signal);
    expect(events).toStrictEqual(SEQ_FULL);
  });

  const variants: [string, () => Uint8Array[], ChatEvent[]][] = [
    [
      "v1 EXTRA en el mismo trozo que done",
      () => [concat([sseAll(SEQ_FULL), sse(token("EXTRA"))])],
      SEQ_FULL,
    ],
    [
      "v2 EXTRA en un trozo posterior",
      () => [sseAll(SEQ_FULL), sse(token("EXTRA"))],
      SEQ_FULL,
    ],
    [
      "v3 EXTRA después de error",
      () => [
        concat([
          sse(status("retrieving")),
          sse(error("FALLO")),
          sse(token("EXTRA")),
        ]),
      ],
      [status("retrieving"), error("FALLO")],
    ],
  ];

  for (const [label, makeChunks, expected] of variants) {
    it(`test_13_ca9_stream_request_and_success ${label}`, async () => {
      const { stream, probe } = body(makeChunks(), { hang: true });
      const { impl } = fakeFetch(200, SSE_HEADERS, stream);
      const { events, onEvent } = recorder();

      const result = await streamChat("q", onEvent, { fetchImpl: impl });

      expect(result).toStrictEqual({ kind: "completed" });
      expect(events).toStrictEqual(expected);
      expect(events).not.toContainEqual(token("EXTRA"));
      await expectCancelled(probe);
    });
  }
});

// ---------------------------------------------------------------------------
// CA10
// ---------------------------------------------------------------------------

describe("@13 CA10 respuestas no exitosas", () => {
  const rows: [string, number, BodyInit, object][] = [
    [
      "422 question_too_long con message",
      422,
      JSON.stringify({ error: "question_too_long", message: "LARGO" }),
      { kind: "too_long", message: "LARGO" },
    ],
    [
      "422 invalid_question",
      422,
      JSON.stringify({ error: "invalid_question" }),
      { kind: "invalid" },
    ],
    [
      "503 chat_unavailable",
      503,
      JSON.stringify({ error: "chat_unavailable" }),
      { kind: "unavailable" },
    ],
    [
      "422 question_too_long sin message",
      422,
      JSON.stringify({ error: "question_too_long" }),
      { kind: "failed" },
    ],
    [
      "422 question_too_long con message no string",
      422,
      JSON.stringify({ error: "question_too_long", message: 7 }),
      { kind: "failed" },
    ],
    ["422 cuerpo no JSON", 422, "no-json", { kind: "failed" }],
    [
      "500",
      500,
      JSON.stringify({ error: "internal", message: "SECRETO" }),
      { kind: "failed" },
    ],
    ["404", 404, "Not Found", { kind: "failed" }],
  ];

  for (const [label, code, responseBody, expected] of rows) {
    // @13 CA10
    it(`test_13_ca10_non_200_outcomes ${label}`, async () => {
      const { impl } = fakeFetch(code, JSON_HEADERS, responseBody);
      const onEvent = vi.fn();
      const result = await streamChat("q", onEvent, { fetchImpl: impl });
      expect(result).toStrictEqual(expected);
      expect(onEvent).not.toHaveBeenCalled();
    });
  }

  it("test_13_ca10_non_200_outcomes 200 sin text/event-stream", async () => {
    const { stream, probe } = body([enc.encode("{}")], { hang: true });
    const { impl } = fakeFetch(200, JSON_HEADERS, stream);
    const onEvent = vi.fn();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(onEvent).not.toHaveBeenCalled();
    await expectCancelled(probe);
  });
});

// ---------------------------------------------------------------------------
// CA11
// ---------------------------------------------------------------------------

describe("@13 CA11 fallas durante la conexión", () => {
  // @13 CA11
  it("test_13_ca11_failures_resolve_failed (a) fetch rechaza", async () => {
    const { impl } = fakeFetchReject(new TypeError("SECRETO-RED"));
    const onEvent = vi.fn();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(JSON.stringify(result)).not.toContain("SECRETO");
    expect(onEvent).not.toHaveBeenCalled();
  });

  it("test_13_ca11_failures_resolve_failed (b) termina sin done ni error", async () => {
    const { stream } = body([sse(status("retrieving")), sse(token("Uno"))]);
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    const { events, onEvent } = recorder();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(events).toStrictEqual([status("retrieving"), token("Uno")]);
  });

  it("test_13_ca11_failures_resolve_failed (b') corte a mitad de evento", async () => {
    const { stream } = body([
      sse(status("retrieving")),
      enc.encode('event: token\ndata: {"text":"Un'),
    ]);
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    const { events, onEvent } = recorder();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(events).toStrictEqual([status("retrieving")]);
  });

  it("test_13_ca11_failures_resolve_failed (c) evento desconocido", async () => {
    const { stream, probe } = body(
      [sse(status("retrieving")), enc.encode("event: otro\ndata: {}\n\n")],
      { hang: true },
    );
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    const { events, onEvent } = recorder();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(events).toStrictEqual([status("retrieving")]);
    await expectCancelled(probe);
  });

  it("test_13_ca11_failures_resolve_failed (d) el lector falla tras el primer trozo", async () => {
    let pulls = 0;
    const stream = new ReadableStream<Uint8Array>({
      pull(controller) {
        if (pulls++ === 0) controller.enqueue(sse(status("retrieving")));
        else controller.error(new Error("SECRETO-LECTOR"));
      },
    });
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    const { events, onEvent } = recorder();
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(JSON.stringify(result)).not.toContain("SECRETO");
    expect(events).toStrictEqual([status("retrieving")]);
  });

  it("test_13_ca11_failures_resolve_failed (e) onEvent lanza", async () => {
    const { stream, probe } = body([sseAll(SEQ_FULL)], { hang: true });
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    const onEvent = vi.fn(() => {
      throw new Error("SECRETO-UI");
    });
    const result = await streamChat("q", onEvent, { fetchImpl: impl });
    expect(result).toStrictEqual({ kind: "failed" });
    expect(onEvent).toHaveBeenCalledTimes(1);
    await expectCancelled(probe);
  });
});

// ---------------------------------------------------------------------------
// CA12
// ---------------------------------------------------------------------------

describe("@13 CA12 cancelación", () => {
  // @13 CA12
  it("test_13_ca12_abort (a) señal abortada antes de llamar", async () => {
    const ac = new AbortController();
    ac.abort();
    const { impl, calls } = fakeFetch(
      200,
      SSE_HEADERS,
      body([sseAll(SEQ_FULL)]).stream,
    );
    const onEvent = vi.fn();
    const result = await streamChat("q", onEvent, {
      fetchImpl: impl,
      signal: ac.signal,
    });
    expect(result).toStrictEqual({ kind: "aborted" });
    expect(calls).toHaveLength(0);
    expect(onEvent).not.toHaveBeenCalled();
  });

  it("test_13_ca12_abort (b) abort durante la lectura", async () => {
    const ac = new AbortController();
    const { stream, probe } = body([sse(status("retrieving"))], {
      hang: true,
    });
    const { impl } = fakeFetch(200, SSE_HEADERS, stream);
    let firstEvent!: () => void;
    const gotFirst = new Promise<void>((resolve) => (firstEvent = resolve));
    const onEvent = vi.fn(() => firstEvent());

    const pending = streamChat("q", onEvent, {
      fetchImpl: impl,
      signal: ac.signal,
    });
    await gotFirst;
    ac.abort();

    expect(await pending).toStrictEqual({ kind: "aborted" });
    await expectCancelled(probe);
    expect(onEvent).toHaveBeenCalledTimes(1);
  });

  it("test_13_ca12_abort (c) fetch pendiente que ignora la señal", async () => {
    const ac = new AbortController();
    const { impl } = fakeFetchPending();
    const onEvent = vi.fn();
    const pending = streamChat("q", onEvent, {
      fetchImpl: impl,
      signal: ac.signal,
    });
    await Promise.resolve();
    ac.abort();
    expect(await pending).toStrictEqual({ kind: "aborted" });
    expect(onEvent).not.toHaveBeenCalled();
  });

  it("test_13_ca12_abort (d) fetch que respeta la señal", async () => {
    const ac = new AbortController();
    const { impl } = fakeFetchHonorsSignal();
    const onEvent = vi.fn();
    const pending = streamChat("q", onEvent, {
      fetchImpl: impl,
      signal: ac.signal,
    });
    await Promise.resolve();
    ac.abort();
    expect(await pending).toStrictEqual({ kind: "aborted" });
    expect(onEvent).not.toHaveBeenCalled();
  });
});

// ---------------------------------------------------------------------------
// CA13
// ---------------------------------------------------------------------------

describe("@13 CA13 segmentos de cita", () => {
  const rows: [string, SourcePage[], boolean, Segment[]][] = [
    ["Uno [[p:alfa]].", S, true, [T("Uno "), C(ALFA), T(".")]],
    [
      "Dos [[p:beta]] [[p:alfa]].\n\nTres [[p:alfa]].",
      S,
      true,
      [T("Dos "), C(BETA), T(" "), C(ALFA), T(".\n\nTres "), C(ALFA), T(".")],
    ],
    ["Uno [[p:alfa]].", [], false, [T("Uno .")]],
    ["Uno [[p:alfa]].", [ALFA], false, [T("Uno "), C(ALFA), T(".")]],
    ["Uno [[p:gamma]].", S, true, [T("Uno .")]],
    ["Uno [[p:al", [], false, [T("Uno ")]],
    ["Uno [[p", [], false, [T("Uno ")]],
    ["Uno [[", [], false, [T("Uno ")]],
    ["Uno [", [], false, [T("Uno ")]],
    ["Uno [[p:al", [], true, [T("Uno [[p:al")]],
    ["Uno [[p:al fa]].", S, true, [T("Uno [[p:al fa]].")]],
    ["Uno [[p:]].", S, true, [T("Uno [[p:]].")]],
    ["A [x] b", [], false, [T("A [x] b")]],
    ["SIN", [], true, [T("SIN")]],
    ["", S, true, []],
  ];

  rows.forEach(([answer, pages, final, expected], i) => {
    // @13 CA13
    it(`test_13_ca13_segment_answer fila ${i + 1}: ${JSON.stringify(answer)} final=${final}`, () => {
      expect(segmentAnswer(answer, pages, final)).toStrictEqual(expected);
    });
  });
});
