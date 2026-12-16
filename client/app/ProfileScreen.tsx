"use client";
// @32 CA7 CA9 Profile: shows only the translated role, never an identifier.
import { useContext } from "react";
import { profileRoleText } from "../lib/headerTexts";
import type { HeaderTexts } from "../lib/headerTexts";
import { MeContext } from "./SessionGate";

export default function ProfileScreen({ texts }: { texts: HeaderTexts }) {
  const session = useContext(MeContext);
  if (session.kind !== "ok") return null;
  return (
    <main className="mx-auto mt-10 flex max-w-xl flex-col gap-6 p-6 text-slate-900">
      <h1 className="text-2xl font-extrabold text-slate-700">
        {texts.profileTitle}
      </h1>
      <p className="flex gap-2">
        <span className="font-medium text-slate-700">
          {texts.profileRoleLabel}
        </span>
        <span>{profileRoleText(session.me.roles, texts)}</span>
      </p>
    </main>
  );
}
