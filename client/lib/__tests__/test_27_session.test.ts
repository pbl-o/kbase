// @27 CA1 CA2 CA3 CA4 CA5 CA6 CA7 CA8 CA9 CA10 CA11
// Tests de client/lib/session.ts, client/lib/authTexts.ts y el 401 del chat
// (docs/plans/specs/beta-2-0/27-client-login-sesion.md).
// Entorno node, sin red ni DOM: todos los `fetch` son dobles; textos centinela.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { afterEach, describe, expect, it, vi } from "vitest";
import nextConfig from "../../next.config";
import { chatReducer, initialChatState, streamChat } from "../chat";
import type { ChatAction, ChatState } from "../chat";
import { createChatSession } from "../chatSession";
import type { LocalNotice } from "../chatSession";
import { MessagesFormatError, parseMessagesYaml } from "../uiTexts";
import type { UiTexts } from "../uiTexts";
import {
  MAX_EMAIL_CHARS,
  MAX_PASSWORD_CHARS,
  checkLoginInput,
  fetchMe,
  gateDecision,
  login,
  logout,
} from "../session";
import type { MeResult } from "../session";
import { AUTH_TEXT_KEYS, loadAuthTexts, loginNoticeText } from "../authTexts";
import type { AuthTexts } from "../authTexts";

const SESSION_PATH = fileURLToPath(new URL("../session.ts", import.meta.url));
const MESSAGES_PATH = fileURLToPath(
  new URL("../../../server/messages/es-CL.yaml", import.meta.url),
);

// ---------------------------------------------------------------------------
// Dobles de red
// ---------------------------------------------------------------------------

type FetchCall = { url: string; init: RequestInit | undefined };

function fakeFetch(
  statusCode: number,
  responseBody: BodyInit | null,
  headers: Record<string, string> = { "Content-Type": "application/json" },
): { impl: typeof fetch; calls: FetchCall[] } {
  const calls: FetchCall[] = [];
  const impl = async (
    url: RequestInfo | URL,
    init?: RequestInit,
  ): Promise<Response> => {
    calls.push({ url: String(url), init });
    return new Response(responseBody, { status: statusCode, headers });
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

function fakeFetchReject(): { impl: typeof fetch; calls: FetchCall[] } {
  const calls: FetchCall[] = [];
  const impl = (url: RequestInfo | URL, init?: RequestInit) => {
    calls.push({ url: String(url), init });
    return Promise.reject(new TypeError("network down"));
  };
  return { impl: impl as unknown as typeof fetch, calls };
}

const json = (value: unknown): string => JSON.stringify(value);
const method = (init: RequestInit | undefined): string =>
  (init?.method ?? "GET").toUpperCase();

// Textos centinela de auth (AX) y de chat (TX).
const AX: AuthTexts = {
  loginTitle: "A-TITLE",
  loginEmailLabel: "A-EMAIL",
  loginPasswordLabel: "A-PASS",
  loginSubmitButton: "A-SUBMIT",
  loginEmptyFields: "A-EMPTY",
  loginTooLong: "A-LONG",
  loginUnavailable: "A-UNAV",
  sessionUnavailable: "A-SESS",
  authInvalidCredentials: "A-INVALID",
  authTooManyAttempts: "A-MANY", // @28 CA6
};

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

// ---------------------------------------------------------------------------
// CA1
// ---------------------------------------------------------------------------

describe("@27 CA1 rewrites incluyen /v1/:path*", () => {
  afterEach(() => {
    vi.unstubAllEnvs();
  });

  type Rewrite = { source: string; destination: string };
  const rewrites = (): Promise<Rewrite[]> =>
    (nextConfig.rewrites as unknown as () => Promise<Rewrite[]>)();
  const expected = (base: string): Rewrite[] => [
    { source: "/chat/stream", destination: `${base}/chat/stream` },
    { source: "/v1/:path*", destination: `${base}/v1/:path*` },
  ];

  it("test_27_ca1_rewrites_include_v1", async () => {
    vi.stubEnv("KB_API_URL", undefined as unknown as string);
    delete process.env.KB_API_URL;
    expect(await rewrites()).toStrictEqual(expected("http://localhost:8000"));

    vi.stubEnv("KB_API_URL", "");
    expect(await rewrites()).toStrictEqual(expected("http://localhost:8000"));

    vi.stubEnv("KB_API_URL", "http://api:9000");
    expect(await rewrites()).toStrictEqual(expected("http://api:9000"));

    expect(nextConfig.compress).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// CA2
// ---------------------------------------------------------------------------

describe("@27 CA2 session.ts puro", () => {
  it("test_27_ca2_session_module_pure", () => {
    const text = readFileSync(SESSION_PATH, "utf8");
    expect(text).toContain("// @27");
    expect(/^\s*import\b/m.test(text)).toBe(false);
    expect(/\brequire\s*\(/.test(text)).toBe(false);
    for (const forbidden of [
      "document.cookie",
      "localStorage",
      "sessionStorage",
      "console.",
      "href",
      "process.env",
    ]) {
      expect(text.includes(forbidden), forbidden).toBe(false);
    }
    text.split("\n").forEach((line, i) => {
      expect(/^[\x00-\x7F]*$/.test(line), `session.ts:${i + 1} no ASCII`).toBe(
        true,
      );
    });
    // Toda función de red recibe fetchImpl: typeof fetch; no usa el fetch global.
    for (const name of ["fetchMe", "login", "logout"]) {
      const signature = new RegExp(
        `export\\s+(async\\s+)?function\\s+${name}\\s*\\(\\s*fetchImpl:\\s*typeof fetch\\b`,
      );
      expect(
        signature.test(text),
        `${name}(fetchImpl: typeof fetch, ...)`,
      ).toBe(true);
    }
    expect(/(^|[^A-Za-z0-9_])fetch\s*\(/.test(text)).toBe(false);
    expect(text.includes("globalThis.fetch")).toBe(false);
  });
});

// ---------------------------------------------------------------------------
// CA3
// ---------------------------------------------------------------------------

describe("@27 CA3 fetchMe", () => {
  it("test_27_ca3_fetch_me_outcomes", async () => {
    const ok = fakeFetch(200, json({ access_id: "acc-1", roles: ["user"] }));
    expect(await fetchMe(ok.impl)).toStrictEqual({
      kind: "ok",
      me: { accessId: "acc-1", roles: ["user"] },
    });
    expect(ok.calls).toHaveLength(1);
    expect(ok.calls[0].url).toBe("/v1/me");
    expect(method(ok.calls[0].init)).toBe("GET");
    expect(ok.calls[0].init?.credentials).toBe("same-origin");
    expect(ok.calls[0].init?.body ?? null).toBeNull();

    const anon = fakeFetch(401, json({ error: "session_required" }));
    expect(await fetchMe(anon.impl)).toStrictEqual({ kind: "anonymous" });

    const unavailable: Array<[number, BodyInit | null]> = [
      [503, json({ error: "auth_unavailable" })],
      [500, json({})],
      [403, json({ error: "x" })],
      [200, "no es json"],
      [200, json({ access_id: "acc-1" })],
      [200, json({ roles: ["user"] })],
      [200, json({ access_id: 7, roles: ["user"] })],
      [200, json({ access_id: "acc-1", roles: "user" })],
      [200, json({ access_id: "acc-1", roles: [1] })],
      [200, json(["acc-1"])],
      [200, json(null)],
    ];
    for (const [code, payload] of unavailable) {
      const f = fakeFetch(code, payload);
      expect(await fetchMe(f.impl), `${code} ${String(payload)}`).toStrictEqual(
        { kind: "unavailable" },
      );
    }

    const net = fakeFetchReject();
    expect(await fetchMe(net.impl)).toStrictEqual({ kind: "unavailable" });
  });
});

// ---------------------------------------------------------------------------
// CA4
// ---------------------------------------------------------------------------

describe("@27 CA4 login", () => {
  it("test_27_ca4_login_request_and_outcomes", async () => {
    const email = "  ana@example.test  ";
    const password = " s3cr3t-pw ";
    const ok = fakeFetch(200, json({ access_id: "acc-1" }));
    const result = await login(ok.impl, email, password);
    expect(result).toStrictEqual({ kind: "ok" });

    expect(ok.calls).toHaveLength(1);
    const { url, init } = ok.calls[0];
    expect(url).toBe("/v1/auth/login");
    expect(method(init)).toBe("POST");
    expect(init?.credentials).toBe("same-origin");
    expect(new Headers(init?.headers).get("content-type")).toBe(
      "application/json",
    );
    expect(typeof init?.body).toBe("string");
    expect(JSON.parse(init?.body as string)).toStrictEqual({
      email: "ana@example.test",
      password: " s3cr3t-pw ",
    });

    const cases: Array<[number, BodyInit | null, string]> = [
      [401, json({ error: "invalid_credentials" }), "invalid_credentials"],
      [422, json({ error: "invalid_input" }), "invalid_input"],
      [401, json({ error: "session_required" }), "unavailable"],
      [401, "no es json", "unavailable"],
      [403, json({ error: "csrf_rejected" }), "unavailable"],
      // @28 CA6 aviso propio, también si el 429 no trae el cuerpo de la API
      [429, json({ error: "too_many_attempts" }), "too_many_attempts"],
      [429, "no es json", "too_many_attempts"],
      [503, json({ error: "auth_unavailable" }), "unavailable"],
      [500, json({}), "unavailable"],
    ];
    const results: unknown[] = [result];
    for (const [code, payload, kind] of cases) {
      const f = fakeFetch(code, payload);
      const r = await login(f.impl, email, password);
      expect(r, `${code} ${String(payload)}`).toStrictEqual({ kind });
      results.push(r);
    }

    const net = fakeFetchReject();
    const netResult = await login(net.impl, email, password);
    expect(netResult).toStrictEqual({ kind: "unavailable" });
    results.push(netResult);

    for (const r of results) {
      const text = JSON.stringify(r);
      expect(text.includes("s3cr3t-pw")).toBe(false);
      expect(text.includes("ana@example.test")).toBe(false);
    }
  });
});

// ---------------------------------------------------------------------------
// CA5
// ---------------------------------------------------------------------------

describe("@27 CA5 checkLoginInput", () => {
  it("test_27_ca5_check_login_input_code_points", () => {
    expect(MAX_EMAIL_CHARS).toBe(254);
    expect(MAX_PASSWORD_CHARS).toBe(1024);

    expect(checkLoginInput("", "x")).toBe("empty");
    expect(checkLoginInput("   ", "x")).toBe("empty");
    expect(checkLoginInput("a@b.test", "")).toBe("empty");
    expect(checkLoginInput("", "")).toBe("empty");
    expect(checkLoginInput("a@b.test", " ")).toBe("ok"); // la contraseña no se recorta

    // Límite exacto en code points; un emoji cuenta como 1.
    const emoji = "\u{1F600}";
    expect(checkLoginInput(emoji.repeat(254), "x")).toBe("ok");
    expect(checkLoginInput(emoji.repeat(255), "x")).toBe("too_long");
    expect(checkLoginInput("a".repeat(254), "x")).toBe("ok");
    expect(checkLoginInput("a".repeat(255), "x")).toBe("too_long");
    expect(checkLoginInput(`  ${"a".repeat(254)}  `, "x")).toBe("ok"); // se mide recortado

    expect(checkLoginInput("a@b.test", emoji.repeat(1024))).toBe("ok");
    expect(checkLoginInput("a@b.test", emoji.repeat(1025))).toBe("too_long");
    expect(checkLoginInput("a@b.test", "p".repeat(1024))).toBe("ok");
    expect(checkLoginInput("a@b.test", "p".repeat(1025))).toBe("too_long");
  });
});

// ---------------------------------------------------------------------------
// CA6
// ---------------------------------------------------------------------------

describe("@27 CA6 loginNoticeText", () => {
  it("test_27_ca6_login_notice_text_table", () => {
    expect(loginNoticeText({ kind: "invalid_credentials" }, AX)).toBe(
      "A-INVALID",
    );
    expect(loginNoticeText("empty", AX)).toBe("A-EMPTY");
    expect(loginNoticeText({ kind: "invalid_input" }, AX)).toBe("A-EMPTY");
    expect(loginNoticeText("too_long", AX)).toBe("A-LONG");
    expect(loginNoticeText({ kind: "unavailable" }, AX)).toBe("A-UNAV");
    expect(loginNoticeText({ kind: "too_many_attempts" }, AX)).toBe("A-MANY"); // @28 CA6
    expect(loginNoticeText("ok", AX)).toBeNull();
    expect(loginNoticeText({ kind: "ok" }, AX)).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// CA7
// ---------------------------------------------------------------------------

describe("@27 CA7 logout", () => {
  it("test_27_ca7_logout_outcomes", async () => {
    const ok = fakeFetch(204, null, {});
    expect(await logout(ok.impl)).toStrictEqual({ kind: "ok" });
    expect(ok.calls).toHaveLength(1);
    expect(ok.calls[0].url).toBe("/v1/auth/logout");
    expect(method(ok.calls[0].init)).toBe("POST");
    expect(ok.calls[0].init?.credentials).toBe("same-origin");
    expect(ok.calls[0].init?.body ?? null).toBeNull();

    for (const code of [200, 401, 403, 500, 503]) {
      const f = fakeFetch(code, json({}));
      expect(await logout(f.impl), String(code)).toStrictEqual({
        kind: "unavailable",
      });
    }
    expect(await logout(fakeFetchReject().impl)).toStrictEqual({
      kind: "unavailable",
    });
  });
});

// ---------------------------------------------------------------------------
// CA8 CA9
// ---------------------------------------------------------------------------

const ME_OK: MeResult = { kind: "ok", me: { accessId: "acc-1", roles: [] } };
const ME_ANON: MeResult = { kind: "anonymous" };
const ME_UNAV: MeResult = { kind: "unavailable" };

describe("@27 CA8 gateDecision protected", () => {
  it("test_27_ca8_gate_decision_protected", () => {
    expect(gateDecision(ME_OK, "protected")).toBe("render");
    expect(gateDecision(ME_ANON, "protected")).toBe("redirect_login");
    expect(gateDecision(ME_UNAV, "protected")).toBe("unavailable");
  });
});

describe("@27 CA9 gateDecision guest", () => {
  it("test_27_ca9_gate_decision_guest", () => {
    expect(gateDecision(ME_OK, "guest")).toBe("redirect_home");
    expect(gateDecision(ME_ANON, "guest")).toBe("render");
    expect(gateDecision(ME_UNAV, "guest")).toBe("render");
  });
});

// ---------------------------------------------------------------------------
// CA10
// ---------------------------------------------------------------------------

describe("@27 CA10 401 session_required del chat", () => {
  it("test_27_ca10_stream_chat_401_session_required", async () => {
    const events: unknown[] = [];
    const onEvent = (e: unknown) => void events.push(e);

    const sr = fakeFetch(401, json({ error: "session_required" }));
    expect(
      await streamChat("hola", onEvent, { fetchImpl: sr.impl }),
    ).toStrictEqual({ kind: "session_required" });

    const other401 = fakeFetch(401, json({ error: "otro" }));
    expect(
      await streamChat("hola", onEvent, { fetchImpl: other401.impl }),
    ).toStrictEqual({ kind: "failed" });

    const notJson = fakeFetch(401, "no es json");
    expect(
      await streamChat("hola", onEvent, { fetchImpl: notJson.impl }),
    ).toStrictEqual({ kind: "failed" });

    const csrf = fakeFetch(403, json({ error: "csrf_rejected" }));
    expect(
      await streamChat("hola", onEvent, { fetchImpl: csrf.impl }),
    ).toStrictEqual({ kind: "failed" });

    // Los demás resultados de error no cambian.
    const unav = fakeFetch(503, json({ error: "chat_unavailable" }));
    expect(
      await streamChat("hola", onEvent, { fetchImpl: unav.impl }),
    ).toStrictEqual({ kind: "unavailable" });
    expect(events).toStrictEqual([]);
  });

  it("test_27_ca10_send_returns_session_required_without_fail", async () => {
    const actions: ChatAction[] = [];
    let state: ChatState = initialChatState;
    const notices: LocalNotice[] = [];
    const f = fakeFetch(401, json({ error: "session_required" }));
    const session = createChatSession({
      dispatch: (action: ChatAction) => {
        actions.push(action);
        state = chatReducer(state, action);
      },
      onNotice: (n: LocalNotice) => void notices.push(n),
      texts: TX,
      fetchImpl: f.impl,
    });

    expect(await session.send("hola")).toBe("session_required");
    expect(f.calls).toHaveLength(1);
    expect(notices).toStrictEqual([null]);
    // Solo el submit: no se despacha `fail` ni hay texto de error.
    expect(actions).toStrictEqual([{ type: "submit", question: "hola" }]);
    expect(actions.some((a) => a.type === "fail")).toBe(false);
    expect(state.errorMessage).toBeNull();
  });
});

// ---------------------------------------------------------------------------
// CA11
// ---------------------------------------------------------------------------

const EXPECTED_KEYS: Record<keyof AuthTexts, string> = {
  loginTitle: "login_title",
  loginEmailLabel: "login_email_label",
  loginPasswordLabel: "login_password_label",
  loginSubmitButton: "login_submit_button",
  loginEmptyFields: "login_empty_fields",
  loginTooLong: "login_too_long",
  loginUnavailable: "login_unavailable",
  sessionUnavailable: "session_unavailable",
  authInvalidCredentials: "auth_invalid_credentials",
  authTooManyAttempts: "auth_too_many_attempts", // @28 CA6
};

function synthYaml(overrides: Record<string, string | null> = {}): string {
  const lines: string[] = [];
  for (const key of Object.values(EXPECTED_KEYS)) {
    const value = key in overrides ? overrides[key] : `V-${key}`;
    if (value === null) continue;
    lines.push(`${key}: "${value}"`);
  }
  return lines.join("\n") + "\n";
}

describe("@27 CA11 loadAuthTexts", () => {
  it("test_27_ca11_load_auth_texts_keys", () => {
    expect({ ...AUTH_TEXT_KEYS }).toStrictEqual(EXPECTED_KEYS);

    // Archivo real: cada prop trae el texto de su clave (sin fijar el texto aquí).
    const yaml = readFileSync(MESSAGES_PATH, "utf8");
    const all = parseMessagesYaml(yaml);
    const texts = loadAuthTexts(yaml);
    expect(Object.keys(texts).sort()).toStrictEqual(
      Object.keys(EXPECTED_KEYS).sort(),
    );
    for (const [prop, key] of Object.entries(EXPECTED_KEYS)) {
      const value = texts[prop as keyof AuthTexts];
      expect(value, key).toBe(all[key]);
      expect(value.trim(), key).not.toBe("");
    }

    // YAML sintético: mapeo prop -> clave.
    const synth = loadAuthTexts(synthYaml());
    for (const [prop, key] of Object.entries(EXPECTED_KEYS)) {
      expect(synth[prop as keyof AuthTexts]).toBe(`V-${key}`);
    }

    // Falta o en blanco -> MessagesFormatError(null).
    for (const key of Object.values(EXPECTED_KEYS)) {
      for (const override of [null, "", "   "]) {
        let err: unknown;
        try {
          loadAuthTexts(synthYaml({ [key]: override }));
        } catch (e) {
          err = e;
        }
        expect(err, `${key}=${String(override)}`).toBeInstanceOf(
          MessagesFormatError,
        );
        expect((err as MessagesFormatError).line).toBeNull();
      }
    }
  });
});
