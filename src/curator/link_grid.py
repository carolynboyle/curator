"""
curator.link_grid - Link-grid tab definitions from curator.yaml.

A detail panel can carry a tab that shows a sortable grid of the items linked
to the record (a search's Records). Each tab is described under
``link_grid_tabs`` in curator.yaml, keyed by the entity whose panel shows it
(see the comment block there for what every key means)::

    link_grid_tabs:
      searches:
        - id: "records"
          label: "Records"
          noun: "record"
          parent_key: "search_id"
          link_key: "record_id"
          list_url: "/seanchai/searches/{parent_id}/records"
          ...
          columns:
            - {field: "record_id", title: "Record", width: 100}

This module only reads and checks the config; the grid itself lives in
static/js/link-grid.js and the markup in templates/partials/_link_grid.html.
Anything wrong with one tab (missing key, bad column, repeated id) skips that
tab with a warning, so one bad entry never takes a panel down.
"""

import logging
from typing import Any, Optional

REQUIRED_TAB_KEYS = ("id", "label", "noun", "list_url", "save_url", "columns")
# Also required unless the tab sets can_link: false (no adding or removing)
LINKING_TAB_KEYS = (
    "parent_key", "link_key", "save_new_url", "delete_url", "picker_url",
    "picker_id_field", "picker_fields", "linked_id_field",
)
REQUIRED_COLUMN_KEYS = ("field", "title")

_log = logging.getLogger(__name__)


def _structure_problem(tab: dict) -> Optional[str]:
    """Why a tab's required keys or columns are unusable, or None when fine."""
    required = REQUIRED_TAB_KEYS
    if tab.get("can_link", True):
        required += LINKING_TAB_KEYS
    missing = [key for key in required if not tab.get(key)]
    if missing:
        return f"missing {', '.join(missing)}"

    columns = tab["columns"]
    if not isinstance(columns, list) or not all(
        isinstance(c, dict) and all(c.get(k) for k in REQUIRED_COLUMN_KEYS)
        for c in columns
    ):
        return "columns need a field and a title"
    fields = [c["field"] for c in columns]
    if len(set(fields)) != len(fields):
        return "duplicate column fields"
    return None


def _reference_problem(tab: dict) -> Optional[str]:
    """Why a tab's references to its columns and picker are unusable, or None."""
    fields = [c["field"] for c in tab["columns"]]
    if tab.get("note_field") and tab["note_field"] not in fields:
        return "note_field is not a column"
    if tab.get("can_link", True) and not isinstance(tab["picker_fields"], list):
        return "picker_fields must be a list"
    if tab.get("open_entity") and not tab.get("open_id_field"):
        return "open_entity needs open_id_field"
    return None


def _resolve_tab(tab: Any) -> Optional[dict]:
    """Return a checked copy of one tab definition, or None to reject it."""
    if not isinstance(tab, dict):
        _log.warning("Ignoring link-grid tab that is not a mapping: %r", tab)
        return None
    problem = _structure_problem(tab) or _reference_problem(tab)
    if problem:
        _log.warning("Ignoring link-grid tab %r: %s", tab.get("id"), problem)
        return None
    return dict(tab)


def link_grid_tabs_for(entity: str, tabs_config: Optional[dict]) -> list[dict]:
    """Return the valid link-grid tab definitions for one entity.

    Args:
        entity:       The entity whose panel is being drawn (searches).
        tabs_config:  The ``link_grid_tabs`` section of curator.yaml.

    Returns:
        Checked tab dicts in config order; empty when the entity has none.
        Tabs that are invalid, or repeat an earlier ``id``, are skipped with
        a warning.
    """
    raw = (tabs_config or {}).get(entity) or []
    tabs: list[dict] = []
    seen: set[str] = set()
    for item in raw:
        tab = _resolve_tab(item)
        if tab is None:
            continue
        if tab["id"] in seen:
            _log.warning("Ignoring link-grid tab: duplicate id %r", tab["id"])
            continue
        seen.add(tab["id"])
        tabs.append(tab)
    return tabs
