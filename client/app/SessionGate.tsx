"use client";
// @27 CA8 CA9 Session gate: asks /v1/me once per mount and decides what the page shows.
// @32 CA4 It also renders the header and shares that same result through MeContext.
// The server enforces access; this only shows, hides or navigates (rule 10).
import { createContext, useEffect, useState } from "react";
import type { ReactNode } from "react";
import type { HeaderTexts } from "../lib/headerTexts";
import { fetchMe, gateDecision } from "../lib/session";
import type { GateMode, SessionState } from "../lib/session";
import Header from "./Header";

// @32 CA4
export const MeContext = createContext<SessionState>({ kind: "pending" });

export default function SessionGate({
  mode,
  unavailableText,
  headerTexts,
  children,
}: {
  mode: GateMode;
  unavailableText: string;
  headerTexts: HeaderTexts;
  children: ReactNode;
}) {
  const [session, setSession] = useState<SessionState>({ kind: "pending" });

  useEffect(() => {
    let cancelled = false;
    void fetchMe(globalThis.fetch).then((result) => {
      if (cancelled) return; // @27 CA8 result of an unmounted gate (Strict Mode)
      setSession(result);
      const next = gateDecision(result, mode);
      if (next === "redirect_login") window.location.assign("/login");
      if (next === "redirect_home") window.location.assign("/");
    });
    return () => {
      cancelled = true;
    };
  }, [mode]);

  // @32 CA4 Public pages do not wait for /v1/me; the others show nothing meanwhile.
  const pendingDecision = mode === "public" ? "render" : null;
  const decision =
    session.kind === "pending" ? pendingDecision : gateDecision(session, mode);

  return (
    <MeContext.Provider value={session}>
      <Header texts={headerTexts} session={session} />
      {decision === "render" && children}
      {decision === "unavailable" && (
        <main className="mx-auto mt-10 max-w-xl p-6 text-slate-700">
          <p role="status">{unavailableText}</p>
        </main>
      )}
    </MeContext.Provider>
  );
}
