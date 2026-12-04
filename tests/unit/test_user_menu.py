"""Tests for the navbar user menu and the logout route."""

from pathlib import Path
from types import SimpleNamespace

import pytest
from jinja2 import Environment, FileSystemLoader

from curator.web.deps import get_username
from curator.web.routes import auth

TEMPLATES_DIR = Path(__file__).parents[2] / "src" / "curator" / "templates"
# Same environment shape as the routes: no autoescape.
env = Environment(loader=FileSystemLoader(TEMPLATES_DIR))


def _render(**context):
    return env.get_template("partials/_user_menu.html").render(**context)


def test_shows_username_and_post_form():
    html = _render(username="carolyn")

    assert "carolyn" in html
    assert 'method="post" action="/auth/logout"' in html


def test_nothing_without_a_username():
    assert _render().strip() == ""


def test_username_is_escaped():
    assert "<script>" not in _render(username="<script>")


@pytest.mark.parametrize("user, expected", [
    ({"username": "carolyn"}, "carolyn"), (None, None),
])
def test_get_username(user, expected):
    request = SimpleNamespace(state=SimpleNamespace(user=user))

    assert get_username(request) == expected


def test_logout_only_accepts_post():
    methods = [r.methods for r in auth.router.routes if r.path == "/auth/logout"]

    assert methods == [{"POST"}]


@pytest.mark.asyncio
async def test_logout_clears_cookie_and_redirects():
    response = await auth.logout(SimpleNamespace(cookies={}))

    assert response.status_code == 303
    assert response.headers["location"] == "/auth/login"
    assert f'{auth.COOKIE_NAME}=""' in response.headers["set-cookie"]
