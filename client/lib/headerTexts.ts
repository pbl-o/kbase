// @32 Header, profile and "coming soon" texts loaded from server/messages/es-CL.yaml
// (docs/plans/specs/beta-2-0/32-client-encabezado-perfil.md).
// Pure module: the server page reads the file and passes its text here.
import { MessagesFormatError, parseMessagesYaml } from "./uiTexts";

// @32 CA10
export const HEADER_TEXT_KEYS = {
  brand: "header_brand",
  loginLink: "header_login_link",
  logoutButton: "header_logout_button",
  pricesLink: "header_prices_link",
  moreLink: "header_more_link",
  profileLink: "header_profile_link",
  menuToggle: "header_menu_toggle",
  logoutUnavailable: "logout_unavailable",
  comingSoonText: "coming_soon_text",
  profileTitle: "profile_title",
  profileRoleLabel: "profile_role_label",
  profileRoleAdmin: "profile_role_admin",
  profileRoleUser: "profile_role_user",
  profileRoleNone: "profile_role_none",
  adminLink: "header_admin_link", // @31 CA12
} as const;

export type HeaderTexts = { [K in keyof typeof HEADER_TEXT_KEYS]: string };

export const ROLE_SEPARATOR = ", "; // @32 CA8 formatting, not a UI text

// @32 CA10
export function loadHeaderTexts(text: string): HeaderTexts {
  const all = parseMessagesYaml(text);
  const texts: Record<string, string> = {};
  for (const prop of Object.keys(HEADER_TEXT_KEYS) as (keyof HeaderTexts)[]) {
    const value = all[HEADER_TEXT_KEYS[prop]];
    if (typeof value !== "string" || value.trim() === "") {
      throw new MessagesFormatError(null);
    }
    texts[prop] = value;
  }
  return texts as HeaderTexts;
}

// @32 CA8 Known roles only, without repeats and in arrival order.
export function profileRoleText(roles: string[], texts: HeaderTexts): string {
  const names = [...new Set(roles)].flatMap((role) => {
    if (role === "admin") return [texts.profileRoleAdmin];
    if (role === "user") return [texts.profileRoleUser];
    return [];
  });
  return names.length === 0
    ? texts.profileRoleNone
    : names.join(ROLE_SEPARATOR);
}
