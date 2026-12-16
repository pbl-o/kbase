// @32 CA1 CA3 CA4 CA8 CA10
// Tests de client/lib/session.ts (headerView, logoutNext, gateDecision "public") y
// client/lib/headerTexts.ts (docs/plans/specs/beta-2-0/32-client-encabezado-perfil.md).
// Entorno node, sin red ni DOM: solo funciones puras; textos centinela.
// Los componentes y los textos aprobados se revisan en server/tests/test_32_header_pages.py.
import { readFileSync } from "node:fs";
import { fileURLToPath } from "node:url";
import { describe, expect, it } from "vitest";
import {
  HEADER_TEXT_KEYS,
  ROLE_SEPARATOR,
  loadHeaderTexts,
  profileRoleText,
} from "../headerTexts";
import type { HeaderTexts } from "../headerTexts";
import { gateDecision, headerView, logoutNext } from "../session";
import type { MeResult, SessionState } from "../session";
import { MessagesFormatError, parseMessagesYaml } from "../uiTexts";

const HEADER_TEXTS_PATH = fileURLToPath(
  new URL("../headerTexts.ts", import.meta.url),
);
const MESSAGES_PATH = fileURLToPath(
  new URL("../../../server/messages/es-CL.yaml", import.meta.url),
);

const meOk = (roles: string[]): MeResult => ({
  kind: "ok",
  me: { accessId: "acc-1", roles },
});
const ANONYMOUS: MeResult = { kind: "anonymous" };
const UNAVAILABLE: MeResult = { kind: "unavailable" };
const PENDING: SessionState = { kind: "pending" };

// ---------------------------------------------------------------------------
// CA1
// ---------------------------------------------------------------------------

describe("@32 CA1 headerView", () => {
  it("test_32_ca1_header_view_states", () => {
    const always = { brand: true, prices: true, more: true };

    // No depende de los roles y no hay entrada de Admin (toStrictEqual falla
    // también si sobra una propiedad).
    for (const roles of [[], ["user"], ["admin"], ["admin", "user"], ["x"]]) {
      expect(headerView(meOk(roles)), roles.join()).toStrictEqual({
        ...always,
        profile: true,
        logout: true,
        login: false,
      });
    }
    for (const state of [ANONYMOUS, UNAVAILABLE]) {
      expect(headerView(state), state.kind).toStrictEqual({
        ...always,
        profile: false,
        logout: false,
        login: true,
      });
    }
    expect(headerView(PENDING)).toStrictEqual({
      ...always,
      profile: false,
      logout: false,
      login: false,
    });
  });
});

// ---------------------------------------------------------------------------
// CA3
// ---------------------------------------------------------------------------

describe("@32 CA3 logoutNext", () => {
  it("test_32_ca3_logout_next", () => {
    expect(logoutNext({ kind: "ok" })).toBe("redirect_login");
    expect(logoutNext({ kind: "unavailable" })).toBe("show_error");
  });
});

// ---------------------------------------------------------------------------
// CA4
// ---------------------------------------------------------------------------

describe("@32 CA4 gateDecision public", () => {
  it("test_32_ca4_gate_decision_public_and_27_unchanged", () => {
    for (const result of [meOk(["user"]), ANONYMOUS, UNAVAILABLE]) {
      expect(gateDecision(result, "public"), result.kind).toBe("render");
    }

    // Los casos de @27 no cambian.
    expect(gateDecision(meOk([]), "protected")).toBe("render");
    expect(gateDecision(ANONYMOUS, "protected")).toBe("redirect_login");
    expect(gateDecision(UNAVAILABLE, "protected")).toBe("unavailable");
    expect(gateDecision(meOk([]), "guest")).toBe("redirect_home");
    expect(gateDecision(ANONYMOUS, "guest")).toBe("render");
    expect(gateDecision(UNAVAILABLE, "guest")).toBe("render");
  });
});

// ---------------------------------------------------------------------------
// CA8
// ---------------------------------------------------------------------------

const EXPECTED_KEYS: Record<keyof HeaderTexts, string> = {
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
};

// Textos centinela: `V-<clave>` para cada propiedad.
const TX = Object.fromEntries(
  Object.entries(EXPECTED_KEYS).map(([prop, key]) => [prop, `V-${key}`]),
) as HeaderTexts;

describe("@32 CA8 profileRoleText", () => {
  it("test_32_ca8_profile_role_text", () => {
    expect(ROLE_SEPARATOR).toBe(", ");

    const admin = TX.profileRoleAdmin;
    const user = TX.profileRoleUser;
    const none = TX.profileRoleNone;
    const cases: Array<[string[], string]> = [
      [["user"], user],
      [["admin"], admin],
      [["admin", "user"], `${admin}, ${user}`],
      [["user", "admin"], `${user}, ${admin}`], // orden de llegada
      [[], none],
      [["auditor"], none],
      [["admin", "auditor"], admin],
      [["user", "user"], user],
      [["user", "auditor", "admin", "user"], `${user}, ${admin}`],
      // Desconocidos que una búsqueda en un objeto podría confundir.
      [["Admin", "USER", " user", ""], none],
      [["constructor", "toString", "__proto__"], none],
    ];
    for (const [roles, expected] of cases) {
      expect(profileRoleText([...roles], TX), JSON.stringify(roles)).toBe(
        expected,
      );
    }
  });
});

// ---------------------------------------------------------------------------
// CA10
// ---------------------------------------------------------------------------

function synthYaml(overrides: Record<string, string | null> = {}): string {
  const lines: string[] = [];
  for (const key of Object.values(EXPECTED_KEYS)) {
    const value = key in overrides ? overrides[key] : `V-${key}`;
    if (value === null) continue;
    lines.push(`${key}: "${value}"`);
  }
  return lines.join("\n") + "\n";
}

function loadError(yaml: string): unknown {
  try {
    loadHeaderTexts(yaml);
  } catch (error) {
    return error;
  }
  return undefined;
}

describe("@32 CA10 loadHeaderTexts", () => {
  it("test_32_ca10_load_header_texts_keys", () => {
    expect({ ...HEADER_TEXT_KEYS }).toStrictEqual(EXPECTED_KEYS);

    // YAML sintético: mapeo propiedad -> clave.
    expect(loadHeaderTexts(synthYaml())).toStrictEqual(TX);

    // Falta o en blanco -> MessagesFormatError(null).
    for (const key of Object.values(EXPECTED_KEYS)) {
      for (const override of [null, "", "   "]) {
        const error = loadError(synthYaml({ [key]: override }));
        const label = `${key}=${String(override)}`;
        expect(error, label).toBeInstanceOf(MessagesFormatError);
        expect((error as MessagesFormatError).line, label).toBeNull();
      }
    }

    // Usa parseMessagesYaml de uiTexts.ts: mismo error, con su número de línea.
    const source = readFileSync(HEADER_TEXTS_PATH, "utf8");
    expect(source).toContain("parseMessagesYaml(");
    expect(source).toMatch(/from "\.\/uiTexts"/);
    const badLine = loadError(`fuera del subconjunto\n${synthYaml()}`);
    expect(badLine).toBeInstanceOf(MessagesFormatError);
    expect((badLine as MessagesFormatError).line).toBe(1);

    // Archivo real: cada propiedad trae el texto de su clave (textos: pytest CA10).
    const yaml = readFileSync(MESSAGES_PATH, "utf8");
    const all = parseMessagesYaml(yaml);
    const texts = loadHeaderTexts(yaml);
    for (const [prop, key] of Object.entries(EXPECTED_KEYS)) {
      expect(texts[prop as keyof HeaderTexts], key).toBe(all[key]);
    }
  });
});
