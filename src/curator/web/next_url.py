"""
curator.web.next_url - Remember the page a visitor asked for across login.

safe_next() accepts only paths within this site, so a crafted login link
cannot send someone elsewhere. login_url() builds the login address that
carries the requested page.
"""

from urllib.parse import urlencode

LOGIN_PATH = "/auth/login"


def safe_next(target: str | None) -> str:
    """Return target if it is a local page worth returning to, else ''."""
    if not target or target == "/":
        return ""
    if not target.startswith("/") or target.startswith("//"):
        return ""
    # Browsers read a backslash as a slash and drop some control characters.
    if "\\" in target or any(ord(char) < 32 for char in target):
        return ""
    if target.startswith("/auth/"):
        return ""
    return target


def login_url(method: str, accept: str, path: str, query: str = "") -> str:
    """Login address, carrying the requested page for page navigations only."""
    if method != "GET" or "text/html" not in accept:
        return LOGIN_PATH
    target = safe_next(f"{path}?{query}" if query else path)
    if not target:
        return LOGIN_PATH
    return f"{LOGIN_PATH}?{urlencode({'next': target})}"
