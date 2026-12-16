// @27 Login and session texts loaded from server/messages/es-CL.yaml
// (docs/plans/specs/beta-2-0/27-client-login-sesion.md).
// Pure module: the server page reads the file and passes its text here.
import { MessagesFormatError, parseMessagesYaml } from "./uiTexts";
import type { LoginCheck, LoginResult } from "./session";

// @27 CA11
export const AUTH_TEXT_KEYS = {
  loginTitle: "login_title",
  loginEmailLabel: "login_email_label",
  loginPasswordLabel: "login_password_label",
  loginSubmitButton: "login_submit_button",
  loginEmptyFields: "login_empty_fields",
  loginTooLong: "login_too_long",
  loginUnavailable: "login_unavailable",
  sessionUnavailable: "session_unavailable",
  authInvalidCredentials: "auth_invalid_credentials", // existing @24 key, reused
  authTooManyAttempts: "auth_too_many_attempts", // existing @28 key, reused
} as const;

export type AuthTexts = { [K in keyof typeof AUTH_TEXT_KEYS]: string };

// @27 CA11
export function loadAuthTexts(text: string): AuthTexts {
  const all = parseMessagesYaml(text);
  const texts: Record<string, string> = {};
  for (const prop of Object.keys(AUTH_TEXT_KEYS) as (keyof AuthTexts)[]) {
    const value = all[AUTH_TEXT_KEYS[prop]];
    if (typeof value !== "string" || value.trim() === "") {
      throw new MessagesFormatError(null);
    }
    texts[prop] = value;
  }
  return texts as AuthTexts;
}

// @27 CA6 Login notice for a local check or a login result; null = no notice.
export function loginNoticeText(
  notice: LoginCheck | LoginResult,
  texts: AuthTexts,
): string | null {
  const kind = typeof notice === "string" ? notice : notice.kind;
  switch (kind) {
    case "ok":
      return null;
    case "empty":
    case "invalid_input":
      return texts.loginEmptyFields;
    case "too_long":
      return texts.loginTooLong;
    case "invalid_credentials":
      return texts.authInvalidCredentials;
    case "too_many_attempts": // @28 CA6
      return texts.authTooManyAttempts;
    case "unavailable":
      return texts.loginUnavailable;
  }
}
