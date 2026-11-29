"""Search-record routes — which ledger records a seanchaí search turned up.

A search can turn up several records, and a record can be found by several
searches. The links live in seanchai.search_records (steward
10n_seanchai_search_records.sql); each link carries only a note.

GET    /seanchai/searches/{search_id}/records → JSON list, newest link first
GET    /seanchai/records/{record_id}/searches → JSON list (the reverse view)
POST   /seanchai/search_records/save          → link a record to a search
POST   /seanchai/search_records/{link_id}/save → change a link's note
DELETE /seanchai/search_records/{link_id}     → remove the link (not the record)

{search_id} and {record_id} are internal ids (the ones the detail panels
use), not the visible SRCH-001 / PR-033 ledger IDs. {link_id} is the id of
the link row itself.

Reads and writes go through api.* functions only. The save proc returns the
link in its envelope, so there is no separate re-fetch step.

Route-ordering note: /save is declared before /{link_id}/save so FastAPI
matches the literal first.
"""

import json

from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse

from dbkit.connection import AsyncDBConnection
from curator.web.deps import (
    _fetch_json_scalar,
    call_proc,
    delete_via_proc,
    get_db,
    get_user_id,
)

router = APIRouter()


def _require_search_and_record(body: dict):
    """Return a rejection response if search_id or record_id is missing.

    Early exit saves a round trip; the proc stays the real authority (it
    also rejects ids that do not exist).
    """
    if not body.get("search_id") or not body.get("record_id"):
        return JSONResponse({
            "success": False,
            "message": "Choose a record to link to this search.",
            "data": None,
        })
    return None


async def _save(db: AsyncDBConnection, request: Request, payload: dict) -> JSONResponse:
    """Call api.save_search_record and return the link, or the rejection."""
    envelope = await call_proc(
        db,
        "SELECT api.save_search_record(%s::jsonb, %s)",
        (json.dumps(payload), get_user_id(request)),
    )
    if not envelope.get("success"):
        return JSONResponse({
            "success": False,
            "message": envelope.get("message"),
            "data": envelope.get("data"),
        })
    return JSONResponse(dict(envelope["data"]))


@router.get("/seanchai/searches/{search_id}/records")
async def list_search_records(
    search_id: int,
    db: AsyncDBConnection = Depends(get_db),
):
    """Return the records a search turned up as a JSON list, newest link first."""
    links = await _fetch_json_scalar(
        db, "SELECT api.list_search_records(%s)", (search_id,)
    )
    return JSONResponse(links or [])


@router.get("/seanchai/records/{record_id}/searches")
async def list_record_searches(
    record_id: int,
    db: AsyncDBConnection = Depends(get_db),
):
    """Return the searches that found a record as a JSON list."""
    links = await _fetch_json_scalar(
        db, "SELECT api.list_record_searches(%s)", (record_id,)
    )
    return JSONResponse(links or [])


@router.post("/seanchai/search_records/save")
async def save_new_search_record(
    request: Request,
    db: AsyncDBConnection = Depends(get_db),
):
    """Link a record to a search.

    Accepts JSON body: {search_id, record_id, notes}. Both ids are internal
    ids. notes is optional.

    Returns the new link as JSON on success (200), or
    {"success": false, "message": "...", "data": ...} on failure (for
    example when the record is already linked to this search).
    """
    body = await request.json()

    rejection = _require_search_and_record(body)
    if rejection:
        return rejection

    payload = {"search_id": body["search_id"], "record_id": body["record_id"]}
    if "notes" in body:
        payload["notes"] = body["notes"]
    return await _save(db, request, payload)


@router.post("/seanchai/search_records/{link_id}/save")
async def save_search_record(
    link_id: int,
    request: Request,
    db: AsyncDBConnection = Depends(get_db),
):
    """Change a link's note. A link is never re-pointed at another search
    or record; remove it and add a new one.

    Accepts JSON body: {notes}. A blank note clears it; an absent one
    keeps it.

    Returns the updated link as JSON on success (200), or
    {"success": false, "message": "...", "data": ...} on failure.
    """
    body = await request.json()

    payload = {"id": link_id}
    if "notes" in body:
        payload["notes"] = body["notes"]
    return await _save(db, request, payload)


@router.delete("/seanchai/search_records/{link_id}")
async def delete_search_record(
    link_id: int,
    db: AsyncDBConnection = Depends(get_db),
):
    """Remove one link between a search and a record. The record itself is
    untouched (the audit log keeps a copy of the link).

    Returns 204 No Content on success, or
    {"success": false, "message": "..."} on failure.
    """
    return await delete_via_proc(
        db, "SELECT api.delete_search_record(%s)", (link_id,)
    )
