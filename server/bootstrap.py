"""Builds the real chat service from the environment (beta_free + synthetic wiki).

@15 CA1-CA9. Never reads `.env`: the shell or compose exports the variables.
Failures become a fixed code logged on `kb.bootstrap`; the app then answers
503 `chat_unavailable`. Logs never carry keys, paths or exception text.
@24 CA14 `build_auth` assembles the Postgres-backed `Auth` the same way.
@25 CA5 `build_allowed_origins` parses KB_ALLOWED_ORIGINS (fails closed).
@30 CA13 `build_admin` assembles the read-only data of the Admin routes.
"""

# @15 CA1
from __future__ import annotations

import logging
import os
import re
import threading
from collections.abc import Callable, Mapping
from dataclasses import dataclass

import psycopg

from admin import AdminData
from answer import Answerer, AnswerError
from auth import MIN_SESSION_SECRET_CHARS, Auth
from chat import ChatService
from config import Settings, load_settings
from gaplog import LogWriter
from gateway import Chain, ChainConfigError, Gateway, load_chains
from messages import (
    MessageCatalog,
    MessageCatalogError,
    MissingMessageError,
    load_messages,
)
from navigator import Navigator, NavigatorError
from providers.base import Provider
from providers.gemini import GeminiProvider
from ratelimit import LoginLimiter, parse_trusted_proxies
from repos_pg import (
    PostgresAuditRepo,
    PostgresSessionRepo,
    PostgresUserRepo,
    SharedConnection,
)
from wiki_tools import WikiReader, WikiUnavailable

LOGGER = logging.getLogger("kb.bootstrap")

DEFAULT_CHAIN: str = "beta_free"  # @15 CA1 provisional for this phase
ProviderFactory = Callable[[str], Provider]
# @15 CA3 CA4 provider -> environment variable holding its key
ADAPTERS: Mapping[str, str] = {"gemini_free": "GEMINI_API_KEY"}
DEFAULT_FACTORIES: Mapping[str, ProviderFactory] = {"gemini_free": GeminiProvider}

# @16 CA1 CA3 @19 CA4 fixed list of fake-data wikis, relative to repo_root
SYNTHETIC_WIKI_DIRS: tuple[str, ...] = ("server/tests/fixtures/wiki", "wiki/demo")

BOOTSTRAP_CODES: tuple[str, ...] = (
    "chain_unknown",
    "chains_invalid",
    "missing_api_key",
    "provider_without_adapter",
    "free_chain_requires_synthetic_wiki",
    "messages_invalid",
    "prompts_unavailable",
    "wiki_unavailable",
    "logs_unavailable",
    # @24 CA14
    "missing_database_url",
    "missing_session_secret",
    "session_secret_invalid",
    # @25 CA5
    "allowed_origins_invalid",
    # @28 CA10
    "trusted_proxies_invalid",
)

# @25 CA5 D1 default and accepted shape of KB_ALLOWED_ORIGINS entries
DEFAULT_ALLOWED_ORIGIN: str = "http://localhost:3000"
_ORIGIN_RE = re.compile(r"^https?://[a-z0-9.-]+(:[0-9]{1,5})?$")


class BootstrapError(Exception):
    """@15 CA6 fixed-code assembly failure; the message is only the code."""

    def __init__(self, code: str, chain: str | None = None) -> None:
        if code not in BOOTSTRAP_CODES:
            raise ValueError("unknown bootstrap code")
        super().__init__(code)
        self.code = code
        self.chain = chain


@dataclass(frozen=True)
class Components:
    """@15 reusable pieces (also for the future eval pipeline)."""

    gateway: Gateway
    navigator: Navigator
    answerer: Answerer
    catalog: MessageCatalog
    log_writer: LogWriter


def _check_synthetic_wiki(settings: Settings, chain: Chain) -> None:
    """@15 CA5 · @16 CA1 CA2 CA3 rule 8: a training-allowed chain only runs on a fake wiki."""
    if chain.require_no_training:
        return
    root = settings.repo_root.resolve()
    target = settings.wiki_dir.resolve()
    # @16 CA3 (D1b): an allowed folder only counts if no symlink redirects it
    allowed = {
        root / rel
        for rel in SYNTHETIC_WIKI_DIRS
        if (root / rel).resolve() == root / rel
    }
    if target not in allowed:
        raise BootstrapError("free_chain_requires_synthetic_wiki", chain.name)


def _chain_providers(chain: Chain) -> list[str]:
    seen: list[str] = []
    for entries in chain.tiers.values():
        for entry in entries:
            if entry.provider not in seen:
                seen.append(entry.provider)
    return seen


def build_components(
    env: Mapping[str, str] | None = None,
    provider_factories: Mapping[str, ProviderFactory] | None = None,
) -> Components:
    """@15 CA1-CA6 assemble in order D1; raises BootstrapError(code)."""
    if env is None:
        env = os.environ
    factories = DEFAULT_FACTORIES if provider_factories is None else provider_factories
    settings = load_settings(env)

    # @15 CA2
    chain_name = env.get("KB_CHAIN") or DEFAULT_CHAIN
    try:
        chains = load_chains(settings.chains_path)
    except ChainConfigError:
        raise BootstrapError("chains_invalid") from None
    chain = chains.get(chain_name)
    if chain is None:
        raise BootstrapError("chain_unknown")

    # @15 CA5 guard runs before any provider is built
    _check_synthetic_wiki(settings, chain)

    # @15 CA4
    names = _chain_providers(chain)
    if any(n not in ADAPTERS or n not in factories for n in names):
        raise BootstrapError("provider_without_adapter", chain.name)

    # @15 CA3
    keys: dict[str, str] = {}
    for name in names:
        key = env.get(ADAPTERS[name], "")
        if not isinstance(key, str) or not key.strip():
            raise BootstrapError("missing_api_key", chain.name)
        keys[name] = key

    # @15 CA1 one factory call per provider of the chain
    providers = {name: factories[name](keys[name]) for name in names}
    gateway = Gateway(chain, providers)

    # @15 CA6
    try:
        catalog = load_messages(settings.messages_path)
    except MessageCatalogError:
        raise BootstrapError("messages_invalid") from None
    try:
        reader = WikiReader(settings.wiki_dir)
    except WikiUnavailable:
        raise BootstrapError("wiki_unavailable") from None
    try:
        navigator = Navigator(gateway, reader, settings.prompts_dir)
        answerer = Answerer(gateway, catalog, settings.prompts_dir)
    except (NavigatorError, AnswerError):
        raise BootstrapError("prompts_unavailable") from None
    try:
        logs_dir = settings.logs_dir
        if not logs_dir.is_dir() or not os.access(logs_dir, os.W_OK):
            raise OSError
        log_writer = LogWriter(logs_dir)
    except Exception:  # noqa: BLE001 - any failure here is logs_unavailable (D1b)
        raise BootstrapError("logs_unavailable") from None

    return Components(gateway, navigator, answerer, catalog, log_writer)


def build_service(
    env: Mapping[str, str] | None = None,
    provider_factories: Mapping[str, ProviderFactory] | None = None,
) -> ChatService | None:
    """@15 CA3 CA6 CA7 CA9 the real ChatService, or None plus a coded WARNING."""
    try:
        parts = build_components(env, provider_factories)
        return ChatService(
            parts.navigator, parts.answerer, parts.catalog, parts.log_writer
        )
    except BootstrapError as error:
        if error.chain is None:
            LOGGER.warning("bootstrap_failed code=%s", error.code)
        else:
            LOGGER.warning("bootstrap_failed code=%s chain=%s", error.code, error.chain)
        return None
    except Exception:  # noqa: BLE001 - never crash the app at import (CA6)
        LOGGER.warning("bootstrap_failed code=%s", "messages_invalid")
        return None


def _build_auth(
    env: Mapping[str, str], connect: Callable[..., psycopg.Connection] | None
) -> Auth:
    """@24 CA14 chequeos en orden; el primero que falla sale como BootstrapError."""
    url = env.get("DATABASE_URL", "")
    if not isinstance(url, str) or not url.strip():
        raise BootstrapError("missing_database_url")
    secret = env.get("SESSION_SECRET", "")
    if not isinstance(secret, str) or not secret.strip():
        raise BootstrapError("missing_session_secret")
    if len(secret) < MIN_SESSION_SECRET_CHARS:
        raise BootstrapError("session_secret_invalid")

    settings = load_settings(env)
    try:
        catalog = load_messages(settings.messages_path)
        message = catalog.get("auth_invalid_credentials")
        too_many = catalog.get("auth_too_many_attempts")  # @28 CA10
    except (MessageCatalogError, MissingMessageError):
        raise BootstrapError("messages_invalid") from None
    for text in (message, too_many):
        if not isinstance(text, str) or not text.strip():
            raise BootstrapError("messages_invalid")
    try:  # @28 CA10 D2 after the messages; the value never reaches the log
        trusted = parse_trusted_proxies(env.get("KB_TRUSTED_PROXIES"))
    except ValueError:
        raise BootstrapError("trusted_proxies_invalid") from None

    # sin abrir la conexión: SharedConnection es perezosa
    shared = SharedConnection(url, connect=connect or psycopg.connect)
    return Auth(
        PostgresUserRepo(shared),
        PostgresSessionRepo(shared),
        PostgresAuditRepo(shared),
        secret=secret,
        invalid_credentials_message=message,
        lock=threading.Lock(),
        limiter=LoginLimiter(),  # @28 CA10 D1
        trusted_proxies=trusted,
        too_many_attempts_message=too_many,
    )


def build_auth(
    env: Mapping[str, str] | None = None,
    *,
    connect: Callable[..., psycopg.Connection] | None = None,
) -> Auth | None:
    """@24 CA14 el Auth real sobre Postgres, o None y un WARNING con solo el código."""
    if env is None:
        env = os.environ
    try:
        return _build_auth(env, connect)
    except BootstrapError as error:
        LOGGER.warning("bootstrap_failed code=%s", error.code)
        return None
    except Exception:  # noqa: BLE001 - never crash the app at import (CA14)
        LOGGER.warning("bootstrap_failed code=%s", "messages_invalid")
        return None


def build_admin(env: Mapping[str, str] | None = None) -> AdminData | None:
    """@30 CA13 wiki and logs folder for the Admin routes, or None plus a coded WARNING.

    Only needs to read the logs. Any unexpected error also ends in None, so it
    can never break the import of `main`.
    """
    if env is None:
        env = os.environ
    code = "wiki_unavailable"
    try:
        settings = load_settings(env)
        wiki = WikiReader(settings.wiki_dir)
        code = "logs_unavailable"
        logs_dir = settings.logs_dir
        if not logs_dir.is_dir() or not os.access(logs_dir, os.R_OK | os.X_OK):
            raise BootstrapError(code)
        return AdminData(logs_dir=logs_dir, wiki=wiki)
    except Exception:  # noqa: BLE001 - the exception text may carry a path
        LOGGER.warning("bootstrap_failed code=%s", code)
        return None


def build_allowed_origins(env: Mapping[str, str] | None = None) -> frozenset[str]:
    """@25 CA5 D1 exact origins for the protected POSTs; invalid entries dropped.

    Missing or blank -> {DEFAULT_ALLOWED_ORIGIN}. Any dropped entry logs a single
    `allowed_origins_invalid` (never the value); none left -> frozenset() (403).
    """
    if env is None:
        env = os.environ
    raw = env.get("KB_ALLOWED_ORIGINS", "")
    if not isinstance(raw, str) or not raw.strip():
        return frozenset({DEFAULT_ALLOWED_ORIGIN})
    entries = [entry.strip() for entry in raw.split(",")]
    valid = frozenset(entry for entry in entries if _ORIGIN_RE.fullmatch(entry))
    if any(not _ORIGIN_RE.fullmatch(entry) for entry in entries):
        LOGGER.warning("bootstrap_failed code=%s", "allowed_origins_invalid")
    return valid
