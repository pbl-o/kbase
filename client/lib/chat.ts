// @13 Chat stream logic: question check, SSE parsing, chat state and citation segments.
// Pure module: no imports, no storage, no user-facing texts (those come from the API or messages/).

export const MAX_QUESTION_CHARS = 1000; // @13 CA1 (same limit as @12)
export const CHAT_STREAM_PATH = "/chat/stream"; // @13 CA9
export const SSE_EVENTS = [
  "status",
  "token",
  "restart",
  "sources",
  "done",
  "error",
] as const;
export const STAGES = ["retrieving", "answering"] as const;
export const COVERAGES = ["full", "partial", "none"] as const;

export type SseEventName = (typeof SSE_EVENTS)[number];
export type Stage = (typeof STAGES)[number];
export type Coverage = (typeof COVERAGES)[number];
export type SourcePage = { id: string; title: string };
export type ChatEvent =
  | { name: "status"; data: { stage: Stage } }
  | { name: "token"; data: { text: string } }
  | { name: "restart"; data: Record<string, never> }
  | { name: "sources"; data: { pages: SourcePage[] } }
  | { name: "done"; data: { coverage: Coverage } }
  | { name: "error"; data: { message: string } };

/** @13 CA1 — empty is checked before length; length counts code points like Python's len(). */
export function checkQuestion(raw: string): "ok" | "empty" | "too_long" {
  if (raw.trim() === "") return "empty";
  if ([...raw].length > MAX_QUESTION_CHARS) return "too_long";
  return "ok";
}

/**
 * @13 CA3 — malformed SSE. `events` holds the valid events that came before the
 * bad block in the same push, so the caller can still deliver them.
 */
export class SseProtocolError extends Error {
  readonly events: ChatEvent[];

  constructor(message = "invalid SSE stream", events: ChatEvent[] = []) {
    super(message);
    this.name = "SseProtocolError";
    this.events = events;
  }
}

const EVENT_PREFIX = "event: ";
const DATA_PREFIX = "data: ";
const BLOCK_SEPARATOR = "\n\n";

function isRecord(value: unknown): value is Record<string, unknown> {
  return value !== null && typeof value === "object" && !Array.isArray(value);
}

function includes<T extends string>(
  values: readonly T[],
  value: unknown,
): value is T {
  return (
    typeof value === "string" && (values as readonly string[]).includes(value)
  );
}

function parseData(
  name: SseEventName,
  data: Record<string, unknown>,
): ChatEvent {
  switch (name) {
    case "status":
      if (includes(STAGES, data.stage))
        return { name, data: { stage: data.stage } };
      break;
    case "token":
      if (typeof data.text === "string")
        return { name, data: { text: data.text } };
      break;
    case "restart":
      return { name, data: {} };
    case "sources": {
      const pages = data.pages;
      if (!Array.isArray(pages)) break;
      const clean: SourcePage[] = [];
      for (const page of pages) {
        if (
          !isRecord(page) ||
          typeof page.id !== "string" ||
          typeof page.title !== "string"
        ) {
          throw new SseProtocolError();
        }
        clean.push({ id: page.id, title: page.title });
      }
      return { name, data: { pages: clean } };
    }
    case "done":
      if (includes(COVERAGES, data.coverage))
        return { name, data: { coverage: data.coverage } };
      break;
    case "error":
      if (typeof data.message === "string")
        return { name, data: { message: data.message } };
      break;
  }
  throw new SseProtocolError();
}

function parseBlock(block: string): ChatEvent {
  let name: string | null = null;
  let rawData: string | null = null;
  for (const line of block.split("\n")) {
    if (line.startsWith(EVENT_PREFIX) && name === null) {
      name = line.slice(EVENT_PREFIX.length);
    } else if (line.startsWith(DATA_PREFIX) && rawData === null) {
      rawData = line.slice(DATA_PREFIX.length);
    } else {
      throw new SseProtocolError();
    }
  }
  if (name === null || rawData === null || !includes(SSE_EVENTS, name)) {
    throw new SseProtocolError();
  }
  let data: unknown;
  try {
    data = JSON.parse(rawData);
  } catch {
    throw new SseProtocolError();
  }
  if (!isRecord(data)) throw new SseProtocolError();
  return parseData(name, data);
}

/** @13 CA2 CA3 — incremental parser for the exact SSE format of @12 (format_sse). */
export function createSseParser(): {
  push(chunk: Uint8Array): ChatEvent[];
  end(): ChatEvent[];
} {
  const decoder = new TextDecoder("utf-8");
  let buffer = "";

  function drain(): ChatEvent[] {
    const events: ChatEvent[] = [];
    let index = buffer.indexOf(BLOCK_SEPARATOR);
    while (index !== -1) {
      const block = buffer.slice(0, index);
      buffer = buffer.slice(index + BLOCK_SEPARATOR.length);
      try {
        events.push(parseBlock(block));
      } catch {
        throw new SseProtocolError(undefined, events);
      }
      index = buffer.indexOf(BLOCK_SEPARATOR);
    }
    return events;
  }

  return {
    push(chunk: Uint8Array): ChatEvent[] {
      buffer += decoder.decode(chunk, { stream: true });
      return drain();
    },
    end(): ChatEvent[] {
      buffer += decoder.decode();
      const events = drain();
      if (buffer !== "") throw new SseProtocolError(undefined, events);
      return events;
    },
  };
}

export type ChatPhase =
  "idle" | "waiting" | "retrieving" | "answering" | "done" | "error";
export type ChatState = {
  phase: ChatPhase;
  question: string;
  answer: string;
  sources: SourcePage[];
  coverage: Coverage | null;
  errorMessage: string | null;
};
export type ChatAction =
  | { type: "submit"; question: string }
  | { type: "event"; event: ChatEvent }
  | { type: "fail"; message: string };

/** @13 CA4 */
export const initialChatState: ChatState = {
  phase: "idle",
  question: "",
  answer: "",
  sources: [],
  coverage: null,
  errorMessage: null,
};

const ACTIVE_PHASES: readonly ChatPhase[] = [
  "waiting",
  "retrieving",
  "answering",
];

function toError(state: ChatState, message: string): ChatState {
  // @13 CA7 (D3): answer and sources are kept as they were.
  return { ...state, phase: "error", coverage: null, errorMessage: message };
}

/** @13 CA4 CA5 CA6 CA7 CA8 — pure reducer; one question at a time, no history (D6). */
export function chatReducer(state: ChatState, action: ChatAction): ChatState {
  const active = ACTIVE_PHASES.includes(state.phase);
  if (action.type === "submit") {
    if (active) return state;
    return {
      ...initialChatState,
      sources: [],
      phase: "waiting",
      question: action.question,
    };
  }
  if (!active) return state;
  if (action.type === "fail") return toError(state, action.message);

  const event = action.event;
  switch (event.name) {
    case "status":
      return { ...state, phase: event.data.stage };
    case "token":
      return { ...state, answer: state.answer + event.data.text };
    case "restart":
      return { ...state, answer: "" };
    case "sources":
      return {
        ...state,
        sources: event.data.pages.map((p) => ({ id: p.id, title: p.title })),
      };
    case "done":
      return { ...state, phase: "done", coverage: event.data.coverage };
    case "error":
      return toError(state, event.data.message);
  }
}

/** @13 CA7 (D3) */
export function isAnswerIncomplete(state: ChatState): boolean {
  return state.phase === "error" && state.answer !== "";
}

export type StreamOutcome =
  | { kind: "completed" }
  | { kind: "too_long"; message: string }
  | { kind: "invalid" }
  | { kind: "unavailable" }
  | { kind: "failed" }
  | { kind: "aborted" }
  | { kind: "session_required" }; // @27 CA10

const ABORTED: unique symbol = Symbol("aborted");
const COMPLETED: StreamOutcome = { kind: "completed" };
const FAILED: StreamOutcome = { kind: "failed" };
const ABORTED_OUTCOME: StreamOutcome = { kind: "aborted" };

function quietCancel(
  target: { cancel(): Promise<void> } | null | undefined,
): void {
  if (!target) return;
  try {
    target.cancel().catch(() => undefined);
  } catch {
    // ignored: cancelling is best effort
  }
}

async function readErrorBody(response: Response): Promise<StreamOutcome> {
  let body: unknown;
  try {
    body = await response.json();
  } catch {
    return { kind: "failed" };
  }
  if (!isRecord(body)) return { kind: "failed" };
  if (response.status === 422) {
    if (
      body.error === "question_too_long" &&
      typeof body.message === "string"
    ) {
      return { kind: "too_long", message: body.message };
    }
    if (body.error === "invalid_question") return { kind: "invalid" };
  }
  if (response.status === 503 && body.error === "chat_unavailable")
    return { kind: "unavailable" };
  // @27 CA10 expired or missing session: the screen sends the person to /login
  if (response.status === 401 && body.error === "session_required")
    return { kind: "session_required" };
  return { kind: "failed" };
}

/** @13 CA9 CA10 CA11 CA12 — POST the question and deliver SSE events; never rejects. */
export async function streamChat(
  question: string,
  onEvent: (event: ChatEvent) => void,
  options: { fetchImpl?: typeof fetch; signal?: AbortSignal } = {},
): Promise<StreamOutcome> {
  const fetchImpl = options.fetchImpl ?? globalThis.fetch;
  const signal = options.signal;
  if (signal?.aborted) return { ...ABORTED_OUTCOME };

  let reader: ReadableStreamDefaultReader<Uint8Array> | null = null;
  let aborted = false;
  let resolveAbort: (value: typeof ABORTED) => void = () => undefined;
  const abortPromise = new Promise<typeof ABORTED>((resolve) => {
    resolveAbort = resolve;
  });
  const onAbort = (): void => {
    aborted = true;
    quietCancel(reader);
    resolveAbort(ABORTED);
  };
  signal?.addEventListener("abort", onAbort, { once: true });
  const race = <T>(promise: Promise<T>): Promise<T | typeof ABORTED> =>
    Promise.race([promise, abortPromise]);

  try {
    const response = await race(
      fetchImpl(CHAT_STREAM_PATH, {
        method: "POST",
        headers: {
          "Content-Type": "application/json",
          Accept: "text/event-stream",
        },
        body: JSON.stringify({ question }),
        signal,
      }),
    );
    if (response === ABORTED || aborted) return { ...ABORTED_OUTCOME };

    if (response.status !== 200) {
      const outcome = await race(readErrorBody(response));
      return outcome === ABORTED ? { ...ABORTED_OUTCOME } : outcome;
    }
    const contentType = response.headers.get("Content-Type") ?? "";
    if (!contentType.startsWith("text/event-stream") || !response.body) {
      quietCancel(response.body);
      return { ...FAILED };
    }

    reader = response.body.getReader();
    const parser = createSseParser();

    // Delivers events in order; stops at the first final event (done/error).
    const deliver = (events: ChatEvent[]): StreamOutcome | null => {
      for (const event of events) {
        try {
          onEvent(event);
        } catch {
          quietCancel(reader);
          return { ...FAILED };
        }
        if (aborted) return { ...ABORTED_OUTCOME };
        if (event.name === "done" || event.name === "error") {
          quietCancel(reader);
          return { ...COMPLETED };
        }
      }
      return null;
    };

    for (;;) {
      const result = await race(reader.read());
      if (result === ABORTED || aborted) return { ...ABORTED_OUTCOME };

      let events: ChatEvent[];
      let protocolError = false;
      try {
        events = result.done ? parser.end() : parser.push(result.value);
      } catch (error) {
        if (!(error instanceof SseProtocolError)) throw error;
        events = error.events;
        protocolError = true;
      }
      const outcome = deliver(events);
      if (outcome) return outcome;
      if (protocolError) {
        quietCancel(reader);
        return { ...FAILED };
      }
      if (result.done) return { ...FAILED };
    }
  } catch {
    quietCancel(reader);
    return signal?.aborted ? { ...ABORTED_OUTCOME } : { ...FAILED };
  } finally {
    signal?.removeEventListener("abort", onAbort);
  }
}

export type Segment =
  { kind: "text"; text: string } | { kind: "cite"; id: string; title: string };

const CITATION_OPEN = "[[p:";
const CITATION_CLOSE = "]]";
// Unfinished marker at the end of the answer: "[[p:" + id chars so far + maybe one "]".
const PARTIAL_MARKER_TAIL = /^\[\[p:[^\s\]]*\]?$/;
const WHITESPACE = /\s/;

/**
 * @13 CA7 CA13 (D5) — split the answer into text and citation chips, using the
 * marker grammar of @11 §2. A complete marker whose page is in `sources` becomes a
 * chip regardless of `final`; one whose page is not in `sources` is hidden. An
 * unfinished marker at the end is hidden unless `final`; a malformed one is literal text.
 */
export function segmentAnswer(
  answer: string,
  sources: SourcePage[],
  final: boolean,
): Segment[] {
  const titles = new Map(sources.map((page) => [page.id, page.title]));
  const segments: Segment[] = [];
  const addText = (text: string): void => {
    if (text === "") return;
    const last = segments[segments.length - 1];
    if (last && last.kind === "text") last.text += text;
    else segments.push({ kind: "text", text });
  };

  let position = 0;
  for (;;) {
    const open = answer.indexOf(CITATION_OPEN, position);
    if (open === -1) {
      let tail = answer.slice(position);
      if (!final) {
        for (const prefix of ["[[p", "[[", "["]) {
          if (tail.endsWith(prefix)) {
            tail = tail.slice(0, -prefix.length);
            break;
          }
        }
      }
      addText(tail);
      break;
    }
    addText(answer.slice(position, open));
    const idStart = open + CITATION_OPEN.length;
    const close = answer.indexOf(CITATION_CLOSE, idStart);

    if (close === -1 && PARTIAL_MARKER_TAIL.test(answer.slice(open))) {
      if (final) addText(answer.slice(open));
      break;
    }
    const id = close === -1 ? "" : answer.slice(idStart, close);
    if (id === "" || WHITESPACE.test(id)) {
      // Malformed marker: keep the opening as literal text and keep scanning.
      addText(CITATION_OPEN);
      position = idStart;
      continue;
    }
    const title = titles.get(id);
    if (title !== undefined) segments.push({ kind: "cite", id, title });
    position = close + CITATION_CLOSE.length;
  }
  return segments;
}
