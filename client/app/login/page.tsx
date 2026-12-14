// @27 CA9 CA12 Server page /login: reads the texts once from server/messages/es-CL.yaml.
// With a valid session the guest gate sends the person to / (P3).
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../../lib/authTexts";
import Header from "../Header";
import LoginScreen from "../LoginScreen";
import SessionGate from "../SessionGate";

export default function LoginPage() {
  const authTexts = loadAuthTexts(
    readFileSync(
      path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
      "utf8",
    ),
  );
  return (
    <>
      <Header />
      <SessionGate mode="guest" unavailableText={authTexts.sessionUnavailable}>
        <LoginScreen texts={authTexts} />
      </SessionGate>
    </>
  );
}
