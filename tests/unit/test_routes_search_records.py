"""
Unit tests for curator.web.routes.search_records

Scope: the early-exit guard (a link needs a search and a record), the payload
the save routes forward to api.save_search_record, how the proc's success and
rejection envelopes come back out, and the list and delete routes.

Same mock pattern as test_routes_record_documents.py (SimpleNamespace,
AsyncMock). These are unit tests: the database connection is mocked.
"""

import json
from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from curator.web.routes import search_records


def make_mock_request(body: dict, user_id: int = 1) -> SimpleNamespace:
    """Fake Request with just what the save routes read."""
    return SimpleNamespace(
        json=AsyncMock(return_value=body),
        state=SimpleNamespace(user={"user_id": user_id}),
    )


def make_mock_db(envelope: dict) -> SimpleNamespace:
    """Fake db whose single fetch_one returns the proc envelope."""
    return SimpleNamespace(
        fetch_one=AsyncMock(return_value={"save_search_record": envelope})
    )


LINK = {
    "id": 7, "search_id": 3, "record_pk": 12, "record_id": "PR-012",
    "type_code": "PR", "record_type": "Property Records", "status": "active",
    "year": "1834", "subject": "Deed", "county": "Washington",
    "notes": "best match",
}


# =============================================================================
# Guard — a link needs a search and a record
# =============================================================================

class TestRequireSearchAndRecord:
    """A link with no search or no record is rejected before the database
    is touched."""

    @pytest.mark.asyncio
    @pytest.mark.parametrize("body", [
        {},
        {"search_id": 3},
        {"record_id": 12},
        {"search_id": 3, "record_id": None},
        {"search_id": None, "record_id": 12},
        {"search_id": 3, "record_id": ""},
    ])
    async def test_insert_without_both_ids_is_rejected(self, body):
        db = make_mock_db({})

        response = await search_records.save_new_search_record(
            make_mock_request(body), db
        )

        result = json.loads(response.body)
        assert result["success"] is False
        assert "record" in result["message"]
        db.fetch_one.assert_not_awaited()


# =============================================================================
# Save — payload and envelope handling
# =============================================================================

class TestSaveNewSearchRecord:

    @pytest.mark.asyncio
    async def test_forwards_ids_and_note_and_returns_the_link(self):
        db = make_mock_db({"success": True, "data": LINK, "message": "OK"})
        body = {"search_id": 3, "record_id": 12, "notes": "best match"}

        response = await search_records.save_new_search_record(
            make_mock_request(body, user_id=9), db
        )

        assert json.loads(response.body) == LINK
        sql, params = db.fetch_one.await_args.args
        assert "api.save_search_record" in sql
        payload = json.loads(params[0])
        assert payload == {"search_id": 3, "record_id": 12, "notes": "best match"}
        assert params[1] == 9

    @pytest.mark.asyncio
    async def test_note_is_not_invented_when_not_sent(self):
        db = make_mock_db({"success": True, "data": LINK, "message": "OK"})

        await search_records.save_new_search_record(
            make_mock_request({"search_id": 3, "record_id": 12}), db
        )

        payload = json.loads(db.fetch_one.await_args.args[1][0])
        assert set(payload) == {"search_id", "record_id"}

    @pytest.mark.asyncio
    async def test_duplicate_link_rejection_is_forwarded(self):
        db = make_mock_db({
            "success": False,
            "message": "That record is already linked to this search",
            "data": {},
        })

        response = await search_records.save_new_search_record(
            make_mock_request({"search_id": 3, "record_id": 12}), db
        )

        assert json.loads(response.body) == {
            "success": False,
            "message": "That record is already linked to this search",
            "data": {},
        }


class TestSaveSearchRecord:

    @pytest.mark.asyncio
    async def test_edit_sends_the_link_id_and_note_only(self):
        db = make_mock_db({"success": True, "data": LINK, "message": "OK"})

        response = await search_records.save_search_record(
            link_id=7,
            request=make_mock_request({"notes": "second look",
                                       "search_id": 99, "record_id": 99}),
            db=db,
        )

        assert json.loads(response.body) == LINK
        payload = json.loads(db.fetch_one.await_args.args[1][0])
        # A link is never re-pointed: stray ids in the body are ignored.
        assert payload == {"id": 7, "notes": "second look"}

    @pytest.mark.asyncio
    async def test_blank_note_is_forwarded_so_the_proc_can_clear_it(self):
        db = make_mock_db({"success": True, "data": LINK, "message": "OK"})

        await search_records.save_search_record(
            link_id=7, request=make_mock_request({"notes": ""}), db=db
        )

        payload = json.loads(db.fetch_one.await_args.args[1][0])
        assert payload == {"id": 7, "notes": ""}

    @pytest.mark.asyncio
    async def test_absent_note_is_not_forwarded_so_the_proc_keeps_it(self):
        db = make_mock_db({"success": True, "data": LINK, "message": "OK"})

        await search_records.save_search_record(
            link_id=7, request=make_mock_request({}), db=db
        )

        payload = json.loads(db.fetch_one.await_args.args[1][0])
        assert payload == {"id": 7}

    @pytest.mark.asyncio
    async def test_missing_link_rejection_is_forwarded(self):
        db = make_mock_db({
            "success": False, "message": "Search record link not found",
            "data": {},
        })

        response = await search_records.save_search_record(
            link_id=99, request=make_mock_request({"notes": "x"}), db=db
        )

        assert json.loads(response.body)["success"] is False


# =============================================================================
# List and delete
# =============================================================================

class TestListAndDelete:

    @pytest.mark.asyncio
    async def test_list_for_a_search_returns_the_proc_list(self):
        db = SimpleNamespace(
            fetch_one=AsyncMock(return_value={"list_search_records": [LINK]})
        )

        response = await search_records.list_search_records(search_id=3, db=db)

        assert json.loads(response.body) == [LINK]
        assert "api.list_search_records" in db.fetch_one.await_args.args[0]

    @pytest.mark.asyncio
    async def test_list_of_nothing_is_an_empty_list(self):
        db = SimpleNamespace(
            fetch_one=AsyncMock(return_value={"list_search_records": None})
        )

        response = await search_records.list_search_records(search_id=3, db=db)

        assert json.loads(response.body) == []

    @pytest.mark.asyncio
    async def test_list_for_a_record_uses_the_reverse_proc(self):
        found_by = {"id": 7, "search_id": "SRCH-003", "search_pk": 3}
        db = SimpleNamespace(
            fetch_one=AsyncMock(return_value={"list_record_searches": [found_by]})
        )

        response = await search_records.list_record_searches(record_id=12, db=db)

        assert json.loads(response.body) == [found_by]
        sql, params = db.fetch_one.await_args.args
        assert "api.list_record_searches" in sql
        assert params == (12,)

    @pytest.mark.asyncio
    async def test_delete_success_is_204(self):
        db = SimpleNamespace(fetch_one=AsyncMock(
            return_value={"delete_search_record": {"success": True}}
        ))

        response = await search_records.delete_search_record(link_id=7, db=db)

        assert response.status_code == 204

    @pytest.mark.asyncio
    async def test_delete_failure_returns_the_message(self):
        db = SimpleNamespace(fetch_one=AsyncMock(return_value={
            "delete_search_record": {
                "success": False, "message": "Search record link not found",
            }
        }))

        response = await search_records.delete_search_record(link_id=99, db=db)

        assert json.loads(response.body) == {
            "success": False, "message": "Search record link not found",
        }
