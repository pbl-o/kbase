// @17 Chat screen logic: derived view and send session (docs/plans/specs/beta-1-0/17-chat-screen-and-texts.md).
// Pure module: imports only from ./chat and types from ./uiTexts; no user-facing text here.
import {
  checkQuestion,
  isAnswerIncomplete,
  segmentAnswer,
  streamChat,
} from "./chat";
import type { ChatAction, ChatState, Segment, StreamOutcome } from "./chat";
import type { UiTexts } from "./uiTexts";

export type LocalNotice = "empty" | "too_long" | null;

export type ChatView = {
  busy: boolean; // send is disabled
  thinking: string | null; // waiting text, or null
  segments: Segment[]; // from segmentAnswer (@13)
  incompleteNotice: string | null; // incomplete answer notice (@13 D3)
  errorText: string | null; // state.errorMessage when phase is "error"
  notice: string | null; // local validation notice
};

// @17 CA4
export function deriveView(
  state: ChatState,
  notice: LocalNotice,
  texts: UiTexts,
): ChatView {
  const busy =
    state.phase === "waiting" ||
    state.phase === "retrieving" ||
    state.phase === "answering";
  const segments = segmentAnswer(
    state.answer,
    state.sources,
    state.phase === "done",
  );
  return {
    busy,
    thinking: busy && segments.length === 0 ? texts.thinking : null,
    segments,
    incompleteNotice: isAnswerIncomplete(state) ? texts.incompleteNotice : null,
    errorText: state.phase === "error" ? state.errorMessage : null,
    notice:
      notice === "empty"
        ? texts.questionEmpty
        : notice === "too_long"
          ? texts.questionTooLong
          : null,
  };
}

// @17 CA5 CA8 @27 CA10
export function outcomeMessage(
  outcome: StreamOutcome,
  texts: UiTexts,
): string | null {
  switch (outcome.kind) {
    case "completed":
    case "aborted":
    case "session_required": // @27 CA10 the screen redirects; no error text
      return null;
    case "too_long":
      return outcome.message;
    case "invalid":
      return texts.questionInvalid;
    case "unavailable":
      return texts.unavailable;
    case "failed":
      return texts.failed;
  }
}

export type SendResult = "empty" | "too_long" | "busy" | StreamOutcome["kind"];

export type ChatSession = {
  send(raw: string): Promise<SendResult>;
  dispose(): void;
};

// @17 CA6 CA7 CA8 CA9 CA10
export function createChatSession(deps: {
  dispatch: (action: ChatAction) => void;
  onNotice: (notice: LocalNotice) => void;
  texts: UiTexts;
  fetchImpl?: typeof fetch; // tests only; the screen does not pass it
}): ChatSession {
  let closed = false;
  let current: AbortController | null = null;

  async function send(raw: string): Promise<SendResult> {
    if (closed) return "aborted";
    if (current !== null) return "busy";
    const check = checkQuestion(raw);
    if (check !== "ok") {
      deps.onNotice(check);
      return check;
    }
    const controller = new AbortController();
    current = controller;
    deps.onNotice(null);
    deps.dispatch({ type: "submit", question: raw });
    try {
      const outcome = await streamChat(
        raw,
        (event) => {
          if (!closed) deps.dispatch({ type: "event", event });
        },
        { fetchImpl: deps.fetchImpl, signal: controller.signal },
      );
      const message = outcomeMessage(outcome, deps.texts);
      if (message !== null && !closed) {
        deps.dispatch({ type: "fail", message });
      }
      return outcome.kind;
    } finally {
      current = null;
    }
  }

  function dispose(): void {
    closed = true;
    current?.abort();
  }

  return { send, dispose };
}
