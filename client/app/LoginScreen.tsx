"use client";
// @27 CA6 CA12 Login form. Every visible text comes from `texts` (messages/es-CL.yaml).
// Nothing is stored in the browser: the session cookie is HttpOnly and set by the API.
import { useState } from "react";
import type { FormEvent } from "react";
import { loginNoticeText } from "../lib/authTexts";
import type { AuthTexts } from "../lib/authTexts";
import { checkLoginInput, login } from "../lib/session";

export default function LoginScreen({ texts }: { texts: AuthTexts }) {
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [notice, setNotice] = useState<string | null>(null);
  const [pending, setPending] = useState(false);

  async function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (pending) return;
    const check = checkLoginInput(email, password);
    if (check !== "ok") {
      setNotice(loginNoticeText(check, texts));
      return;
    }
    setPending(true);
    setNotice(null);
    const result = await login(globalThis.fetch, email, password);
    if (result.kind === "ok") {
      window.location.assign("/");
      return;
    }
    setNotice(loginNoticeText(result, texts));
    setPending(false);
  }

  return (
    <main className="mx-auto mt-10 flex max-w-md flex-col gap-6 p-6 text-slate-900">
      <h1 className="text-2xl font-extrabold text-slate-700">
        {texts.loginTitle}
      </h1>
      <form
        onSubmit={(event) => void onSubmit(event)}
        className="flex flex-col gap-3"
        noValidate
      >
        <label htmlFor="email" className="font-medium text-slate-700">
          {texts.loginEmailLabel}
        </label>
        <input
          id="email"
          type="email"
          autoComplete="username"
          value={email}
          onChange={(event) => setEmail(event.target.value)}
          className="rounded-md border border-slate-300 p-2 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-200"
        />
        <label htmlFor="password" className="font-medium text-slate-700">
          {texts.loginPasswordLabel}
        </label>
        <input
          id="password"
          type="password"
          autoComplete="current-password"
          value={password}
          onChange={(event) => setPassword(event.target.value)}
          className="rounded-md border border-slate-300 p-2 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-200"
        />
        <p role="alert" className="min-h-5 text-sm text-amber-700">
          {notice}
        </p>
        <button
          type="submit"
          disabled={pending}
          className="cursor-pointer rounded-md bg-black px-4 py-2 font-medium text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
        >
          {texts.loginSubmitButton}
        </button>
      </form>
    </main>
  );
}
