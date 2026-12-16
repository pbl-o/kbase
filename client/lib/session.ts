// @27 Session state for the client: /v1/me, login, logout and the page gate
// (docs/plans/specs/beta-2-0/27-client-login-sesion.md).
// @32 Header entries, logout outcome and the public gate mode.
// Pure module: no imports, no globals; every network call receives fetchImpl.
// No user-facing text here: the screens map results to messages/es-CL.yaml keys.

export const MAX_EMAIL_CHARS = 254; // @27 CA5 = server/auth.py (@24 CA8)
export const MAX_PASSWORD_CHARS = 1024; // @27 CA5 = server/auth.py (@24 CA8)

export type Me = { accessId: string; roles: string[] };
export type MeResult =
  { kind: "ok"; me: Me } | { kind: "anonymous" } | { kind: "unavailable" };
export type SessionState = MeResult | { kind: "pending" }; // @32 CA1
export type LoginResult =
  | { kind: "ok" }
  | { kind: "invalid_credentials" }
  | { kind: "invalid_input" }
  | { kind: "too_many_attempts" } // @28 CA6
  | { kind: "unavailable" };
export type LogoutResult = { kind: "ok" } | { kind: "unavailable" };
export type LoginCheck = "ok" | "empty" | "too_long";
export type GateMode = "protected" | "guest" | "public"; // @32 CA4 public
export type GateDecision =
  "render" | "redirect_login" | "redirect_home" | "unavailable";

const UNAVAILABLE = { kind: "unavailable" } as const;

function isRecord(value: unknown): value is Record<string, unknown> {
  return typeof value === "object" && value !== null && !Array.isArray(value);
}

async function readJson(response: Response): Promise<unknown> {
  try {
    return await response.json();
  } catch {
    return undefined;
  }
}

// @27 CA3 GET /v1/me; never rejects.
export async function fetchMe(fetchImpl: typeof fetch): Promise<MeResult> {
  try {
    const response = await fetchImpl("/v1/me", {
      method: "GET",
      credentials: "same-origin",
    });
    if (response.status === 401) return { kind: "anonymous" };
    if (response.status !== 200) return UNAVAILABLE;
    const body = await readJson(response);
    if (
      !isRecord(body) ||
      typeof body.access_id !== "string" ||
      !Array.isArray(body.roles) ||
      !body.roles.every((role) => typeof role === "string")
    ) {
      return UNAVAILABLE;
    }
    return {
      kind: "ok",
      me: { accessId: body.access_id, roles: [...(body.roles as string[])] },
    };
  } catch {
    return UNAVAILABLE;
  }
}

// @27 CA4 POST /v1/auth/login with the trimmed email; never rejects and never
// returns the email or the password.
export async function login(
  fetchImpl: typeof fetch,
  email: string,
  password: string,
): Promise<LoginResult> {
  try {
    const response = await fetchImpl("/v1/auth/login", {
      method: "POST",
      credentials: "same-origin",
      headers: { "content-type": "application/json" },
      body: JSON.stringify({ email: email.trim(), password }),
    });
    if (response.status === 200) return { kind: "ok" };
    if (response.status === 422) return { kind: "invalid_input" };
    if (response.status === 429) return { kind: "too_many_attempts" }; // @28 CA6
    if (response.status === 401) {
      const body = await readJson(response);
      if (isRecord(body) && body.error === "invalid_credentials") {
        return { kind: "invalid_credentials" };
      }
    }
    return UNAVAILABLE;
  } catch {
    return UNAVAILABLE;
  }
}

// @27 CA5 Lengths in code points, like checkQuestion (@13).
export function checkLoginInput(email: string, password: string): LoginCheck {
  const trimmed = email.trim();
  if (trimmed === "" || password === "") return "empty";
  if (
    [...trimmed].length > MAX_EMAIL_CHARS ||
    [...password].length > MAX_PASSWORD_CHARS
  ) {
    return "too_long";
  }
  return "ok";
}

// @27 CA7 POST /v1/auth/logout; never rejects.
export async function logout(fetchImpl: typeof fetch): Promise<LogoutResult> {
  try {
    const response = await fetchImpl("/v1/auth/logout", {
      method: "POST",
      credentials: "same-origin",
    });
    return response.status === 204 ? { kind: "ok" } : UNAVAILABLE;
  } catch {
    return UNAVAILABLE;
  }
}

// @32 CA3 What the header does after POST /v1/auth/logout.
export function logoutNext(
  result: LogoutResult,
): "redirect_login" | "show_error" {
  return result.kind === "ok" ? "redirect_login" : "show_error";
}

// @32 CA1 Header entries for a session state; it never depends on the roles.
export function headerView(state: SessionState): {
  brand: boolean;
  prices: boolean;
  more: boolean;
  profile: boolean;
  logout: boolean;
  login: boolean;
} {
  const signedIn = state.kind === "ok";
  return {
    brand: true,
    prices: true,
    more: true,
    profile: signedIn,
    logout: signedIn,
    login: !signedIn && state.kind !== "pending",
  };
}

// @27 CA8 CA9 @32 CA4 What a page does with the /v1/me result.
export function gateDecision(result: MeResult, mode: GateMode): GateDecision {
  if (mode === "public") return "render";
  if (mode === "guest") {
    return result.kind === "ok" ? "redirect_home" : "render";
  }
  if (result.kind === "ok") return "render";
  if (result.kind === "anonymous") return "redirect_login";
  return "unavailable";
}
