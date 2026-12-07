// @17 CA12 @19 CA8 Server page: reads the screen texts from server/messages/es-CL.yaml and renders the chat.
import { readFileSync } from "node:fs";
import path from "node:path";
import { loadUiTexts } from "../lib/uiTexts";
import ChatScreen from "./ChatScreen";
import Header from "./Header";

export default function Page() {
  const texts = loadUiTexts(
    readFileSync(
      path.join(process.cwd(), "..", "server", "messages", "es-CL.yaml"),
      "utf8",
    ),
  );
  return (
    <>
      <Header />
      <ChatScreen texts={texts} />
    </>
  );
}
