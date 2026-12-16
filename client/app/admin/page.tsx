// @31 CA11 @32 CA5 Server page /admin: reads the texts once from server/messages/es-CL.yaml.
// It carries no data: AdminScreen asks the server, which authorizes every request.
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAdminTexts } from "../../lib/adminTexts";
import { loadAuthTexts } from "../../lib/authTexts";
import { loadHeaderTexts } from "../../lib/headerTexts";
import AdminScreen from "../AdminScreen";
import SessionGate from "../SessionGate";

export default function AdminPage() {
  const yaml = readFileSync(
    path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
    "utf8",
  );
  const texts = loadAdminTexts(yaml);
  const authTexts = loadAuthTexts(yaml);
  return (
    <SessionGate
      mode="protected"
      unavailableText={authTexts.sessionUnavailable}
      headerTexts={loadHeaderTexts(yaml)}
    >
      <AdminScreen texts={texts} />
    </SessionGate>
  );
}
