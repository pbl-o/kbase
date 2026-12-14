"use client";
// @17 CA11 Chat screen: question form, streamed answer, citation chips.
// Every visible text comes from `texts` (messages/es-CL.yaml) or from the API stream.
import { useEffect, useReducer, useRef, useState } from "react";
import type { FormEvent, KeyboardEvent } from "react";
import { chatReducer, initialChatState } from "../lib/chat";
import { createChatSession, deriveView } from "../lib/chatSession";
import type { ChatSession, LocalNotice } from "../lib/chatSession";
import type { UiTexts } from "../lib/uiTexts";

export default function ChatScreen({ texts }: { texts: UiTexts }) {
  const [state, dispatch] = useReducer(chatReducer, initialChatState);
  const [notice, setNotice] = useState<LocalNotice>(null);
  const [question, setQuestion] = useState("");
  const sessionRef = useRef(null as ChatSession | null);

  useEffect(() => {
    const session = createChatSession({
      dispatch,
      onNotice: setNotice,
      texts,
    });
    sessionRef.current = session;
    return () => {
      session.dispose();
      sessionRef.current = null;
    };
  }, [texts]);

  const view = deriveView(state, notice, texts);

  function onSubmit(event: FormEvent<HTMLFormElement>) {
    event.preventDefault();
    void sessionRef.current?.send(question).then((result) => {
      // @27 CA10 expired session: back to the login page, no error text
      if (result === "session_required") window.location.assign("/login");
    });
  }

  // D-4: Enter sends, Shift+Enter inserts a line break.
  function onKeyDown(event: KeyboardEvent<HTMLTextAreaElement>) {
    if (
      event.key === "Enter" &&
      !event.shiftKey &&
      !event.nativeEvent.isComposing
    ) {
      event.preventDefault();
      event.currentTarget.form?.requestSubmit();
    }
  }

  return (
    <main className="mx-auto flex min-h-screen max-w-screen flex-col justify-start gap-6 p-6 mt-10 text-slate-900">
      <div className="flex justify-center">
        <form onSubmit={onSubmit} className="flex flex-col gap-2 min-w-xl p-2">
          <label
            htmlFor="question"
            className="text-xl font-extrabold text-slate-700"
          >
            {texts.questionLabel}
          </label>
          <textarea
            id="question"
            value={question}
            onChange={(event) => setQuestion(event.target.value)}
            onKeyDown={onKeyDown}
            rows={3}
            className=" resize-y rounded-md border border-slate-300 p-3 focus:border-sky-500 focus:outline-none focus:ring-2 focus:ring-sky-200"
          />
          <div className="flex items-center justify-between gap-4">
            <p className="text-sm text-amber-700">{view.notice}</p>
            <button
              type="submit"
              disabled={view.busy}
              className="cursor-pointer rounded-md bg-black px-4 py-2 font-medium text-white hover:bg-sky-700 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500"
            >
              {texts.sendButton}
            </button>
          </div>
        </form>
      </div>

      <section
        aria-live="polite"
        className="whitespace-pre-wrap w-3xl mx-auto leading-relaxed "
      >
        {view.thinking !== null && (
          <p className="animate-pulse italic text-slate-500">{view.thinking}</p>
        )}
        {view.segments.length > 0 && (
          <p>
            {view.segments.map((segment, index) =>
              segment.kind === "cite" ? (
                <span
                  key={`${segment.id}-${index}`}
                  className="mx-0.5 inline-block rounded-full border border-sky-200 bg-sky-50 px-2 py-0.5 align-baseline text-xs font-medium text-sky-800"
                >
                  {segment.title}
                </span>
              ) : (
                <span key={`t-${index}`}>{segment.text}</span>
              ),
            )}
          </p>
        )}
        {view.incompleteNotice !== null && (
          <p className="mt-4 text-sm text-amber-700">{view.incompleteNotice}</p>
        )}
        {view.errorText !== null && (
          <p className="mt-2 text-sm text-red-700">{view.errorText}</p>
        )}
      </section>
    </main>
  );
}
