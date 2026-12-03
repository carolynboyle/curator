"""Tests for curator.web.next_url."""

from urllib.parse import parse_qs, urlsplit

import pytest

from curator.web.next_url import LOGIN_PATH, login_url, safe_next


def test_local_page_is_kept():
    target = "/crew?role=seanchai&tab=records"
    assert safe_next(target) == target


@pytest.mark.parametrize("target", [
    None, "", "/", "crew", "https://example.com/", "//example.com",
    "/\\example.com", "/\t/example.com", "/crew\r\nX: y",
    "/auth/login", "/auth/logout",
])
def test_unwanted_targets_are_dropped(target):
    assert safe_next(target) == ""


def test_login_url_round_trips_the_whole_query():
    url = login_url("GET", "text/html", "/crew", "role=seanchai&tab=records")
    assert urlsplit(url).path == LOGIN_PATH
    assert parse_qs(urlsplit(url).query)["next"] == [
        "/crew?role=seanchai&tab=records"
    ]


@pytest.mark.parametrize("method, accept", [
    ("POST", "text/html"), ("GET", "application/json"), ("GET", "*/*"),
])
def test_only_page_navigations_carry_next(method, accept):
    assert login_url(method, accept, "/crew") == LOGIN_PATH
