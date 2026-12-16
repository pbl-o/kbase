// @31 CA11 Server page /admin: reads the texts once from server/messages/es-CL.yaml.
// It carries no data: AdminScreen asks the server, which authorizes every request.
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadAdminTexts } from "../../lib/adminTexts";
import AdminScreen from "../AdminScreen";
import Header from "../Header";

export default function AdminPage() {
  const texts = loadAdminTexts(
    readFileSync(
      path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
      "utf8",
    ),
  );
  return (
    <>
      <Header />
      <AdminScreen texts={texts} />
    </>
  );
}
