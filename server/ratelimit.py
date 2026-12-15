"""Login attempt limit per account and per IP; real client IP behind proxies (@28).

No FastAPI and no repositories here: pure functions plus an in-memory limiter
with an injectable clock (D1). Keys arrive already hashed (`account_key`,
`hash_ip` in `auth.py`), so neither the email nor the raw IP is ever stored (D6).
"""

from __future__ import annotations

import ipaddress
import math
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

IPNetwork = ipaddress.IPv4Network | ipaddress.IPv6Network
IPAddress = ipaddress.IPv4Address | ipaddress.IPv6Address

DEFAULT_TRUSTED_PROXIES = "127.0.0.1,::1"  # @28 CA2 D2
ACCOUNT_MAX_FAILURES = 5  # @28 CA3 D3
IP_MAX_FAILURES = 20  # @28 CA4 D3
FAILURE_WINDOW = timedelta(minutes=15)  # @28 CA3 D3
BLOCK_DURATION = timedelta(minutes=15)  # @28 CA3 D3
MAX_TRACKED_KEYS = 10_000  # @28 CA9 joint cap for account + IP keys

_INVALID_PROXIES = "trusted_proxies_invalid"  # never echoes the offending value


# --------------------------------------------------------------------------- CA1 CA2


def _parse_ip(text: str) -> IPAddress | None:
    """@28 D9 one bare IP, or None (empty, brackets, port, zone or not an IP)."""
    value = text.strip()
    if not value or "%" in value or "[" in value:
        return None
    try:
        ip = ipaddress.ip_address(value)
    except ValueError:
        return None
    if isinstance(ip, ipaddress.IPv6Address) and ip.ipv4_mapped is not None:
        return ip.ipv4_mapped
    return ip


def parse_trusted_proxies(value: str | None) -> tuple[IPNetwork, ...]:
    """@28 CA2 D9 networks from KB_TRUSTED_PROXIES; blank → loopback; ValueError otherwise."""
    if value is None or not value.strip():
        value = DEFAULT_TRUSTED_PROXIES
    networks: list[IPNetwork] = []
    for raw in value.split(","):
        entry = raw.strip()
        if not entry or "%" in entry or "[" in entry:
            raise ValueError(_INVALID_PROXIES)
        try:
            network = ipaddress.ip_network(entry, strict=True)
        except ValueError:
            raise ValueError(_INVALID_PROXIES) from None
        if (
            isinstance(network, ipaddress.IPv6Network)
            and network.network_address.ipv4_mapped is not None
        ):
            raise ValueError(_INVALID_PROXIES)
        networks.append(network)
    return tuple(networks)


def _is_trusted(ip: IPAddress, trusted: tuple[IPNetwork, ...]) -> bool:
    return any(ip in network for network in trusted)


def resolve_client_ip(
    peer: str | None, forwarded_for: str | None, trusted: tuple[IPNetwork, ...]
) -> str | None:
    """@28 CA1 D2 D9 rightmost X-Forwarded-For entry that is not a trusted proxy.

    The header is read only when the TCP peer is trusted, from right to left;
    anything malformed stops the walk and the peer is used. Entries left of the
    first untrusted IP are never read: the client wrote them.
    """
    if peer is None:
        return None
    peer_ip = _parse_ip(peer)
    if peer_ip is None:  # "testclient", zoned IPv6: returned as is, header ignored
        return peer
    if (
        not _is_trusted(peer_ip, trusted)
        or not forwarded_for
        or not forwarded_for.strip()
    ):
        return str(peer_ip)
    for entry in reversed(forwarded_for.split(",")):
        ip = _parse_ip(entry)
        if ip is None:
            return str(peer_ip)
        if not _is_trusted(ip, trusted):
            return str(ip)
    return str(peer_ip)


# --------------------------------------------------------------------------- CA3-CA5 CA9


@dataclass
class _Entry:
    count: int
    window_start: datetime
    blocked_until: datetime | None
    updated: datetime
    seq: int


class LoginLimiter:
    """@28 CA3-CA5 CA9 fixed-window failure counters with a block, in process memory.

    One store indexed by (kind, key), kind ∈ {"acct", "ip"}, so `max_keys` caps
    both kinds together. Every public method takes the same lock.
    """

    def __init__(
        self,
        *,
        now: Callable[[], datetime] | None = None,
        account_max: int = ACCOUNT_MAX_FAILURES,
        ip_max: int = IP_MAX_FAILURES,
        window: timedelta = FAILURE_WINDOW,
        block: timedelta = BLOCK_DURATION,
        max_keys: int = MAX_TRACKED_KEYS,
    ) -> None:
        self._now = now or (lambda: datetime.now(UTC))
        self._max = {"acct": account_max, "ip": ip_max}
        self._window = window
        self._block = block
        self._max_keys = max_keys
        self._entries: dict[tuple[str, str], _Entry] = {}
        self._seq = 0
        self._lock = threading.Lock()

    def __repr__(self) -> str:
        return "LoginLimiter()"

    # ------------------------------------------------------------------ helpers

    @staticmethod
    def _keys(account: str, ip: str | None) -> list[tuple[str, str]]:
        keys = [("acct", account)]
        if ip is not None:
            keys.append(("ip", ip))
        return keys

    def _blocked(self, entry: _Entry, now: datetime) -> bool:
        # a clock running backwards keeps the block (now < blocked_until)
        return entry.blocked_until is not None and now < entry.blocked_until

    def _expired(self, entry: _Entry, now: datetime) -> bool:
        """@28 CA3 window and block over (border: now >= start + duration)."""
        if self._blocked(entry, now):
            return False
        if entry.blocked_until is not None:
            return True
        return now >= entry.window_start + self._window

    def _retry_after(self, entry: _Entry, now: datetime) -> int:
        assert entry.blocked_until is not None
        remaining = min(entry.blocked_until - now, self._block).total_seconds()
        return max(1, math.ceil(remaining))

    def _make_room(self, now: datetime) -> None:
        """@28 CA9 expired keys first, then LRU unblocked, then LRU blocked."""
        if len(self._entries) < self._max_keys:
            return
        for key in [k for k, e in self._entries.items() if self._expired(e, now)]:
            del self._entries[key]
        while len(self._entries) >= self._max_keys:
            unblocked = [
                k for k, e in self._entries.items() if not self._blocked(e, now)
            ]
            pool = unblocked or list(self._entries)
            oldest = min(
                pool, key=lambda k: (self._entries[k].updated, self._entries[k].seq)
            )
            del self._entries[oldest]

    # ------------------------------------------------------------------ public

    def check(self, account: str, ip: str | None) -> int | None:
        """@28 CA3 CA4 seconds left of the longest active block (ceil, ≥ 1), or None."""
        with self._lock:
            now = self._now()
            waits = [
                self._retry_after(entry, now)
                for key in self._keys(account, ip)
                if (entry := self._entries.get(key)) is not None
                and self._blocked(entry, now)
            ]
        return max(waits) if waits else None

    def record_failure(self, account: str, ip: str | None) -> bool:
        """@28 CA3 CA4 one failure on the account (and IP) keys; True if it starts a block."""
        started = False
        with self._lock:
            now = self._now()
            for key in self._keys(account, ip):
                entry = self._entries.get(key)
                if entry is not None and self._blocked(entry, now):
                    continue  # already blocked: neither extends nor restarts it
                if entry is None or self._expired(entry, now):
                    if entry is None:
                        # with a tiny max_keys (1) the IP key may evict the account
                        # key just created; the default cap never gets there
                        self._make_room(now)
                    self._seq += 1
                    entry = _Entry(0, now, None, now, self._seq)
                    self._entries[key] = entry
                entry.count += 1
                entry.updated = now
                if entry.count >= self._max[key[0]]:
                    entry.blocked_until = now + self._block
                    started = True
        return started

    def record_success(self, account: str) -> None:
        """@28 CA5 D5 resets only the account counter; the IP keeps its failures."""
        with self._lock:
            self._entries.pop(("acct", account), None)

    def tracked_keys(self) -> int:
        """@28 CA7 CA9 number of stored keys (account + IP)."""
        with self._lock:
            return len(self._entries)

    def keys_snapshot(self) -> frozenset[tuple[str, str]]:
        """@28 CA8 CA9 read-only copy of the stored (kind, key) pairs; no counters or times."""
        with self._lock:
            return frozenset(self._entries)
