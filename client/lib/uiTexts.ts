// @17 Screen texts loaded from server/messages/es-CL.yaml (docs/plans/specs/beta-1-0/17-chat-screen-and-texts.md).
// Pure module: no imports, no I/O. The server page reads the file and passes its text here.

// @17 CA1 CA2
export class MessagesFormatError extends Error {
  readonly line: number | null; // 1-based failing line; null when a key is missing or blank

  constructor(line: number | null) {
    super(
      line === null
        ? "messages file: missing or blank key"
        : `messages file: unsupported format at line ${line}`,
    );
    this.name = "MessagesFormatError";
    this.line = line;
  }
}

const KEY_LINE = /^([a-z][a-z0-9_]*): (.*)$/;
const DOUBLE_QUOTED = /^"((?:[^"\\]|\\["\\])*)"$/;
const SINGLE_QUOTED = /^'((?:[^']|'')*)'$/;

// @17 CA1 Accepts only the YAML subset used by server/messages/es-CL.yaml.
export function parseMessagesYaml(text: string): Record<string, string> {
  const result: Record<string, string> = {};
  const lines = text.split("\n");
  for (let i = 0; i < lines.length; i++) {
    const line = lines[i];
    const number = i + 1;
    if (line.trim() === "" || line.startsWith("#")) continue;
    const keyMatch = KEY_LINE.exec(line);
    if (!keyMatch) throw new MessagesFormatError(number);
    const [, key, raw] = keyMatch;
    let value: string;
    const dq = DOUBLE_QUOTED.exec(raw);
    if (dq) {
      value = dq[1].replace(/\\(["\\])/g, "$1");
    } else {
      const sq = SINGLE_QUOTED.exec(raw);
      if (!sq) throw new MessagesFormatError(number);
      value = sq[1].replace(/''/g, "'");
    }
    if (Object.prototype.hasOwnProperty.call(result, key)) {
      throw new MessagesFormatError(number);
    }
    result[key] = value;
  }
  return result;
}

// @17 CA2 CA3
export const UI_TEXT_KEYS = {
  questionLabel: "chat_question_label",
  sendButton: "chat_send_button",
  thinking: "chat_thinking",
  incompleteNotice: "chat_incomplete_notice",
  questionEmpty: "chat_question_empty",
  questionTooLong: "question_too_long", // existing @12 key, reused
  questionInvalid: "chat_question_invalid",
  unavailable: "chat_service_unavailable",
  failed: "chat_connection_failed",
} as const;

export type UiTexts = { [K in keyof typeof UI_TEXT_KEYS]: string };

// @17 CA2
export function loadUiTexts(text: string): UiTexts {
  const all = parseMessagesYaml(text);
  const texts: Record<string, string> = {};
  for (const prop of Object.keys(UI_TEXT_KEYS) as (keyof UiTexts)[]) {
    const value = all[UI_TEXT_KEYS[prop]];
    if (typeof value !== "string" || value.trim() === "") {
      throw new MessagesFormatError(null);
    }
    texts[prop] = value;
  }
  return texts as UiTexts;
}
