"""
curator.web.static_files - static files that browsers check before reusing.

Without a Cache-Control header a browser may reuse a cached CSS or JavaScript
file for a while without asking, so a deploy could leave old and new scripts
running together. With "no-cache" the browser keeps its copy but asks the
server first: unchanged files are answered with a short 304, changed files
are sent again.
"""

from fastapi.staticfiles import StaticFiles


class CachePolicyStaticFiles(StaticFiles):
    """StaticFiles that sends a Cache-Control header with every file."""

    def __init__(self, *args, cache_control: str, **kwargs):
        """Initialize the static file app.

        Args:
            cache_control: Cache-Control header value, from curator.yaml
                           (static_files: cache_control).
        """
        super().__init__(*args, **kwargs)
        self._cache_control = cache_control

    def file_response(self, *args, **kwargs):
        """Add the header to full (200) and not-modified (304) responses."""
        response = super().file_response(*args, **kwargs)
        response.headers["Cache-Control"] = self._cache_control
        return response
