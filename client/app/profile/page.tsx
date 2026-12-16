// @32 CA7 Server page /profile: reads the texts once from server/messages/es-CL.yaml.
// Without a session the protected gate sends the person to /login.
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAuthTexts } from "../../lib/authTexts";
import { loadHeaderTexts } from "../../lib/headerTexts";
import ProfileScreen from "../ProfileScreen";
import SessionGate from "../SessionGate";

export default function ProfilePage() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const headerTexts = loadHeaderTexts(yaml);
  const authTexts = loadAuthTexts(yaml);
  return (
    <SessionGate
      mode="protected"
      unavailableText={authTexts.sessionUnavailable}
      headerTexts={headerTexts}
    >
      <ProfileScreen texts={headerTexts} />
    </SessionGate>
  );
}
