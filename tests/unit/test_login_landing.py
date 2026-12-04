"""Tests for where login goes and which landing cards a user sees."""

from types import SimpleNamespace
from unittest.mock import AsyncMock

import pytest

from curator.web.routes import auth, landing

ROLES = [
    {"name": name, "title": name.title(), "description": ""}
    for name in ("captain", "mechanic", "seanchai")
]


@pytest.mark.asyncio
@pytest.mark.parametrize("next_path, expected", [
    ("", "/"),
    ("/crew?role=seanchai", "/crew?role=seanchai"),
])
async def test_login_redirect(monkeypatch, next_path, expected):
    envelope = {
        "success": True,
        "data": {"session_token": "t", "crew_role": "captain"},
    }
    db = SimpleNamespace(
        fetch_one=AsyncMock(return_value={"login": envelope}),
        __aexit__=AsyncMock(),
    )
    monkeypatch.setattr(auth, "get_db_direct", AsyncMock(return_value=db))
    request = SimpleNamespace(client=None, headers={})

    response = await auth.login_submit(
        request, username="u", password="p",
        remember_me=False, next_path=next_path,
    )

    assert response.status_code == 303
    assert response.headers["location"] == expected


@pytest.mark.asyncio
@pytest.mark.parametrize("crew_role, shown", [
    ("captain", ["captain", "mechanic", "seanchai"]),
    ("seanchai", ["seanchai"]),
    (None, []),
])
async def test_landing_cards(crew_role, shown):
    config = SimpleNamespace(
        get=lambda section, key: ROLES if key == "roles" else ""
    )
    user = {"username": "u", "crew_role": crew_role}
    request = SimpleNamespace(state=SimpleNamespace(user=user))

    html = await landing.landing(request, config=config)

    for role in ROLES:
        link = f'href="/crew?role={role["name"]}"'
        assert (link in html) == (role["name"] in shown)
