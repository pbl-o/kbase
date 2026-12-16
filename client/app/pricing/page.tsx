// @32 CA6 Public "coming soon" page /pricing: texts read once from server/messages/es-CL.yaml.
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../../lib/authTexts";
import { loadHeaderTexts } from "../../lib/headerTexts";
import SessionGate from "../SessionGate";

export default function PricingPage() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const headerTexts = loadHeaderTexts(yaml);
  const authTexts = loadAuthTexts(yaml);
  return (
    <SessionGate
      mode="public"
      unavailableText={authTexts.sessionUnavailable}
      headerTexts={headerTexts}
    >
      <main className="mx-auto mt-10 flex max-w-xl flex-col gap-6 p-6 text-slate-900">
        <h1 className="text-2xl font-extrabold text-slate-700">
          {headerTexts.pricesLink}
        </h1>
        <p>{headerTexts.comingSoonText}</p>
      </main>
    </SessionGate>
  );
}
