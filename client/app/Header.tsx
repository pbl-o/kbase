"use client";
// @32 CA2 CA3 Header for every page. It only shows or hides entries: the server decides
// the session (rule 10). Every visible text comes from `texts` (messages/es-CL.yaml).
import { useState } from "react";
import Link from "next/link";
import { headerAdminLink } from "../lib/admin";
import type { HeaderTexts } from "../lib/headerTexts";
import { headerView, logout, logoutNext } from "../lib/session";
import type { SessionState } from "../lib/session";

const DESKTOP_LINK =
  "text-sm font-medium text-gray-600 transition-colors hover:text-gray-900";
const MOBILE_LINK =
  "rounded-md px-3 py-2 text-base font-medium text-gray-700 hover:bg-gray-100 hover:text-gray-900";
const ACTION =
  "cursor-pointer rounded-lg bg-black px-4 py-2 text-center text-sm font-medium text-white transition-colors hover:bg-gray-800 disabled:cursor-not-allowed disabled:bg-slate-300 disabled:text-slate-500";

export default function Header({
  texts,
  session,
}: {
  texts: HeaderTexts;
  session: SessionState;
}) {
  const [isMobileMenuOpen, setIsMobileMenuOpen] = useState(false);
  const [loggingOut, setLoggingOut] = useState(false);
  const [logoutFailed, setLogoutFailed] = useState(false);
  const view = headerView(session);
  const adminLink = headerAdminLink(session, texts.adminLink); // @31 CA12
  const closeMenu = () => setIsMobileMenuOpen(false);

  // @32 CA3 One request per click; after a failure the person stays and can retry.
  async function onLogout() {
    if (loggingOut) return;
    setLoggingOut(true);
    setLogoutFailed(false);
    const result = await logout(globalThis.fetch);
    if (logoutNext(result) === "redirect_login") {
      window.location.assign("/login");
      return;
    }
    setLogoutFailed(true);
    setLoggingOut(false);
  }

  // Same entries on desktop and mobile.
  function navEntries(linkClass: string) {
    return (
      <>
        {view.prices && (
          <Link href="/pricing" onClick={closeMenu} className={linkClass}>
            {texts.pricesLink}
          </Link>
        )}
        {view.more && (
          <Link href="/more" onClick={closeMenu} className={linkClass}>
            {texts.moreLink}
          </Link>
        )}
        {view.profile && (
          <Link href="/profile" onClick={closeMenu} className={linkClass}>
            {texts.profileLink}
          </Link>
        )}
        {adminLink !== null && (
          <Link href={adminLink.href} onClick={closeMenu} className={linkClass}>
            {adminLink.text}
          </Link>
        )}
        {view.login && (
          <Link href="/login" onClick={closeMenu} className={ACTION}>
            {texts.loginLink}
          </Link>
        )}
        {view.logout && (
          <button
            type="button"
            onClick={() => void onLogout()}
            disabled={loggingOut}
            className={ACTION}
          >
            {texts.logoutButton}
          </button>
        )}
      </>
    );
  }

  return (
    <header className="sticky top-0 z-50 w-full border-b border-gray-200 bg-white/80 backdrop-blur-md">
      <div className="mx-auto flex h-16 max-w-7xl items-center justify-between px-4 sm:px-6 lg:px-8">
        {view.brand && (
          <Link
            href="/"
            onClick={closeMenu}
            className="text-xl font-bold tracking-tight text-gray-900"
          >
            {texts.brand}
          </Link>
        )}

        <nav className="hidden md:flex md:items-center md:gap-8">
          {navEntries(DESKTOP_LINK)}
        </nav>

        <button
          type="button"
          onClick={() => setIsMobileMenuOpen(!isMobileMenuOpen)}
          className="inline-flex items-center justify-center rounded-md p-2 text-gray-600 hover:bg-gray-100 hover:text-gray-900 md:hidden"
          aria-expanded={isMobileMenuOpen}
          aria-label={texts.menuToggle}
        >
          <svg
            className="h-6 w-6"
            fill="none"
            viewBox="0 0 24 24"
            stroke="currentColor"
            aria-hidden="true"
          >
            <path
              strokeLinecap="round"
              strokeLinejoin="round"
              strokeWidth={2}
              d={
                isMobileMenuOpen
                  ? "M6 18L18 6M6 6l12 12"
                  : "M4 6h16M4 12h16M4 18h16"
              }
            />
          </svg>
        </button>
      </div>

      {/* Outside the dropdown: visible with the menu open or closed. */}
      {logoutFailed && (
        <p
          role="alert"
          className="mx-auto max-w-7xl px-4 pb-3 text-sm text-amber-700 sm:px-6 lg:px-8"
        >
          {texts.logoutUnavailable}
        </p>
      )}

      {isMobileMenuOpen && (
        <nav className="flex flex-col gap-2 border-t border-gray-200 bg-white px-4 pb-4 pt-2 md:hidden">
          {navEntries(MOBILE_LINK)}
        </nav>
      )}
    </header>
  );
}
