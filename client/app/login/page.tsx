// @27 CA9 CA12 @32 CA5 Server page /login: reads the texts once from server/messages/es-CL.yaml.
// With a valid session the guest gate sends the person to / (P3).
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../../lib/authTexts";
import { loadHeaderTexts } from "../../lib/headerTexts";
import LoginScreen from "../LoginScreen";
import SessionGate from "../SessionGate";

export default function LoginPage() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const authTexts = loadAuthTexts(yaml);
  return (
    <SessionGate
      mode="guest"
      unavailableText={authTexts.sessionUnavailable}
      headerTexts={loadHeaderTexts(yaml)}
    >
      <LoginScreen texts={authTexts} />
    </SessionGate>
  );
}
