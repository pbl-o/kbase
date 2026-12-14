"use client";
// @27 CA8 CA9 Session gate: asks /v1/me once per mount and decides what the page shows.
// The server enforces access; this only shows, hides or navigates (rule 10).
import { useEffect, useState } from "react";
import type { ReactNode } from "react";
import { fetchMe, gateDecision } from "../lib/session";
import type { GateDecision, GateMode } from "../lib/session";

export default function SessionGate({
  mode,
  unavailableText,
  children,
}: {
  mode: GateMode;
  unavailableText: string;
  children: ReactNode;
}) {
  const [decision, setDecision] = useState<GateDecision | null>(null);

  useEffect(() => {
    let cancelled = false;
    void fetchMe(globalThis.fetch).then((result) => {
      if (cancelled) return; // @27 CA8 result of an unmounted gate (Strict Mode)
      const next = gateDecision(result, mode);
      setDecision(next);
      if (next === "redirect_login") window.location.assign("/login");
      if (next === "redirect_home") window.location.assign("/");
    });
    return () => {
      cancelled = true;
    };
  }, [mode]);

  if (decision === "render") return <>{children}</>;
  if (decision === "unavailable") {
    return (
      <main className="mx-auto mt-10 max-w-xl p-6 text-slate-700">
        <p role="status">{unavailableText}</p>
      </main>
    );
  }
  return null; // waiting, or navigating away
}
