"""Read-only Admin routes under /v1/admin/*: metadata only, never wiki text.

@30 CA2 CA7-CA13 CA16-CA18. Routes are added straight to the app (not with
`include_router`) so they stay visible as `APIRoute` in `app.routes` and the
deny-by-default test can walk them. Order of answers: session (503/401), role
(403), admin data (503), `limit` (422), logs (503); `admin_view` is recorded last,
before any data is returned. @34 adds the audit events (CA1-CA8).
"""

# No `from __future__ import annotations`: FastAPI reads the real annotations.
import re
from dataclasses import dataclass
from datetime import UTC
from pathlib import Path
from typing import Annotated, Any

from fastapi import Depends, FastAPI, Request
from fastapi.responses import JSONResponse, Response

from auth import AuditEntry, AuthUnavailable, CurrentUser
from deps import ApiError, client_ip
from gaplog import GAP_COVERAGE, GAPS_FILENAME, TRACES_FILENAME
from logreader import (
    DEFAULT_LIMIT,
    GAP_FIELDS,
    MAX_LIMIT,
    TRACE_COVERAGES,
    TRACE_FIELDS,
    LogUnreadable,
    coverage_totals,
    read_recent,
)
from permissions import REQUIRE_ADMIN
from repos import AUDIT_EVENTS
from wiki_tools import WikiIndexMissing, WikiReader

_ADMIN_UNAVAILABLE = {"error": "admin_unavailable"}
_LIMIT_RE = re.compile(r"[1-9][0-9]{0,2}")

# @34 CA5 D2 what `target` may look like, by event; an event without a rule shows null
_ADMIN_PATH_RE = re.compile(r"/v1/admin(/[a-z][a-z_-]*)+")
_TARGET_RULES: dict[str, re.Pattern[str]] = {
    "access_denied": _ADMIN_PATH_RE,
    "admin_view": _ADMIN_PATH_RE,
    "user_created": re.compile(r"[0-9a-f]{32}"),  # access_id of the new account
}


@dataclass(frozen=True)
class AdminData:
    """@30 CA13 what the Admin routes read: the logs folder and the loaded wiki."""

    logs_dir: Path
    wiki: WikiReader


def _admin_data(request: Request) -> AdminData:
    """@30 CA13 the app's AdminData, or 503 admin_unavailable."""
    data = request.app.state.admin
    if data is None:
        raise ApiError(503, _ADMIN_UNAVAILABLE)
    return data


def parse_limit(request: Request) -> int:
    """@30 CA8 CA9 by hand: FastAPI's own validation would answer `{"detail": ...}`."""
    values = request.query_params.getlist("limit")
    if not values:
        return DEFAULT_LIMIT
    if len(values) == 1 and _LIMIT_RE.fullmatch(values[0]):
        limit = int(values[0])
        if limit <= MAX_LIMIT:
            return limit
    raise ApiError(422, {"error": "invalid_limit"})


def _audited(request: Request, user: CurrentUser, body: dict[str, Any]) -> Response:
    """@30 CA12 CA16 D4 record `admin_view`, then answer 200; no record, no data.

    The response is encoded first: a body that fails to encode leaves no record.
    """
    response = JSONResponse(body)
    try:
        request.app.state.auth.record_event(
            "admin_view",
            actor_id=user.user_id,
            target=request.scope["route"].path,  # the declared path, not client text
            ip=client_ip(request),
        )
    except AuthUnavailable:
        raise ApiError(503, {"error": "auth_unavailable"}) from None
    return response


def traces(
    request: Request, user: Annotated[CurrentUser, Depends(REQUIRE_ADMIN)]
) -> Response:
    """@30 CA7 CA8 CA11 CA18 GET /v1/admin/traces: last traces, metadata only."""
    logs_dir = _admin_data(request).logs_dir
    limit = parse_limit(request)
    try:
        rows, invalid = read_recent(
            logs_dir / TRACES_FILENAME, TRACE_FIELDS, limit, TRACE_COVERAGES
        )
    except LogUnreadable:
        raise ApiError(503, _ADMIN_UNAVAILABLE) from None
    return _audited(request, user, {"traces": rows, "invalid_lines": invalid})


def retrieval_coverage(
    request: Request, user: Annotated[CurrentUser, Depends(REQUIRE_ADMIN)]
) -> Response:
    """@30 CA9 CA11 CA18 GET /v1/admin/retrieval/coverage: totals and last gaps."""
    logs_dir = _admin_data(request).logs_dir
    limit = parse_limit(request)
    try:
        totals, bad_traces = coverage_totals(logs_dir / TRACES_FILENAME)
        gaps, bad_gaps = read_recent(
            logs_dir / GAPS_FILENAME, GAP_FIELDS, limit, GAP_COVERAGE
        )
    except LogUnreadable:
        raise ApiError(503, _ADMIN_UNAVAILABLE) from None
    return _audited(
        request,
        user,
        {"totals": totals, "gaps": gaps, "invalid_lines": bad_traces + bad_gaps},
    )


def _safe_text(value: str) -> str:
    """@30 CA10 file names that are not UTF-8 get `?` instead of breaking the JSON."""
    return value.encode("utf-8", "replace").decode("utf-8")


def wiki_status(
    request: Request, user: Annotated[CurrentUser, Depends(REQUIRE_ADMIN)]
) -> Response:
    """@30 CA10 CA11 D3 GET /v1/admin/wiki: ids and relative paths, no titles or text."""
    reader = _admin_data(request).wiki
    try:
        reader.read_index()
        index_present = True
    except WikiIndexMissing:
        index_present = False
    pages = [
        {"id": page.id, "path": _safe_text(page.path)} for page in reader.list_pages()
    ]
    skipped = [
        {"path": _safe_text(item.path), "reason": item.reason}
        for item in reader.skipped
    ]
    return _audited(
        request,
        user,
        {
            "index_present": index_present,
            "page_count": len(pages),
            "pages": pages,
            "skipped": skipped,
        },
    )


def _audit_item(entry: AuditEntry) -> dict[str, str | None]:
    """@34 CA2 CA4 CA5 public fields of one event; unexpected values become null."""
    rule = _TARGET_RULES.get(entry.event)
    target = entry.target
    if rule is None or target is None or not rule.fullmatch(target):
        target = None
    return {
        "ts": entry.at.astimezone(UTC).isoformat(timespec="milliseconds"),
        "event": entry.event if entry.event in AUDIT_EVENTS else None,
        "access_id": entry.access_id,
        "target": target,
    }


def audit_events(
    request: Request, user: Annotated[CurrentUser, Depends(REQUIRE_ADMIN)]
) -> Response:
    """@34 CA2 CA3 CA6 CA7 CA8 GET /v1/admin/audit: last audit events, newest first."""
    _admin_data(request)  # D4: same 503 as the other Admin routes
    limit = parse_limit(request)
    try:
        entries = request.app.state.auth.recent_events(limit)
    except AuthUnavailable:
        raise ApiError(503, {"error": "auth_unavailable"}) from None
    return _audited(request, user, {"events": [_audit_item(e) for e in entries]})


def register_admin_routes(application: FastAPI) -> None:
    """@30 CA2 CA3 every Admin route is GET and carries REQUIRE_ADMIN."""
    for path, endpoint, name in (
        ("/v1/admin/traces", traces, "admin.traces"),
        ("/v1/admin/retrieval/coverage", retrieval_coverage, "admin.coverage"),
        ("/v1/admin/wiki", wiki_status, "admin.wiki"),
        ("/v1/admin/audit", audit_events, "admin.audit"),  # @34 CA1
    ):
        application.add_api_route(
            path,
            endpoint,
            methods=["GET"],
            name=name,
            dependencies=[Depends(REQUIRE_ADMIN)],
            response_model=None,
        )
