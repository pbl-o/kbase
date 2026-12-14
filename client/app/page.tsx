// @17 CA12 @19 CA8 @27 CA8 Server page: reads the texts once from server/messages/es-CL.yaml
// and renders the chat behind the session gate (no session -> /login).
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../lib/authTexts";
import { loadUiTexts } from "../lib/uiTexts";
import ChatScreen from "./ChatScreen";
import Header from "./Header";
import SessionGate from "./SessionGate";

export default function Page() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const texts = loadUiTexts(yaml);
  const authTexts = loadAuthTexts(yaml);
  return (
    <>
      <Header />
      <SessionGate
        mode="protected"
        unavailableText={authTexts.sessionUnavailable}
      >
        <ChatScreen texts={texts} />
      </SessionGate>
    </>
  );
}
