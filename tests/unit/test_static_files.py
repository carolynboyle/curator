"""Tests for the Cache-Control header on static files."""

from fastapi import FastAPI
from fastapi.testclient import TestClient

from curator.config import ConfigManager
from curator.web.static_files import CachePolicyStaticFiles


def _client(directory):
    app = FastAPI()
    app.mount("/static",
              CachePolicyStaticFiles(directory=directory, cache_control="no-cache"))
    return TestClient(app)


def test_file_is_sent_with_cache_control(tmp_path):
    (tmp_path / "a.js").write_text("one", encoding="utf-8")

    response = _client(tmp_path).get("/static/a.js")

    assert response.status_code == 200
    assert response.headers["cache-control"] == "no-cache"


def test_unchanged_file_is_not_sent_again(tmp_path):
    (tmp_path / "a.js").write_text("one", encoding="utf-8")
    client = _client(tmp_path)
    etag = client.get("/static/a.js").headers["etag"]

    response = client.get("/static/a.js", headers={"If-None-Match": etag})

    assert response.status_code == 304
    assert response.headers["cache-control"] == "no-cache"


def test_shipped_config_makes_browsers_revalidate():
    assert ConfigManager().get("static_files", "cache_control") == "no-cache"
