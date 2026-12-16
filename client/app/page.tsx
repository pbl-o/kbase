// @17 CA12 @19 CA8 @27 CA8 @32 CA5 Server page: reads the texts once from server/messages/es-CL.yaml
// and renders the chat behind the session gate (no session -> /login).
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../lib/authTexts";
import { loadHeaderTexts } from "../lib/headerTexts";
import { loadUiTexts } from "../lib/uiTexts";
import ChatScreen from "./ChatScreen";
import SessionGate from "./SessionGate";

export default function Page() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const texts = loadUiTexts(yaml);
  const authTexts = loadAuthTexts(yaml);
  return (
    <SessionGate
      mode="protected"
      unavailableText={authTexts.sessionUnavailable}
      headerTexts={loadHeaderTexts(yaml)}
    >
      <ChatScreen texts={texts} />
    </SessionGate>
  );
}
